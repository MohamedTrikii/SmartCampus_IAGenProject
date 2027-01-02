"""Outils d'entretien interactif dans le chat (SA-79, SA-80).

Permet au candidat connecté de démarrer ou reprendre un entretien pour une formation (action : le backend
demande d'abord confirmation au candidat, SA-63), de répondre question par question (avec relance si la réponse est trop brève) et de clôturer l'entretien
avec génération du rapport de compétences pour l'enseignant (aucune décision prise par l'IA).
"""
import difflib
import uuid

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.registry import REGISTRY, SIGNED_IN, ToolContext, ToolKind
from app.db.models import Program
from app.db.models_workflow import Application, InterviewSession, InterviewSessionStatus
from app.domain.interview_engine import DEFAULT_NUM_QUESTIONS, MAX_NUM_QUESTIONS, public_question_view
from app.llm.client import get_llm
from app.services.interview_service import ProgramMismatch, start_or_resume_session, submit_answer_and_maybe_evaluate

INTERVIEW_SESSION_KEY = "interview_session_id"


class StartInterviewParams(BaseModel):
    program_code: str = Field(min_length=2, max_length=40, description="Code de la formation visée, ex. IIT-ING-GI")
    num_questions: int = Field(
        default=DEFAULT_NUM_QUESTIONS, ge=1, le=MAX_NUM_QUESTIONS, description="Nombre de questions (1 à 10)"
    )
    application_reference: str | None = Field(
        default=None, max_length=20, description="Référence de préinscription facultative (PRE-...)"
    )


class SubmitAnswerParams(BaseModel):
    answer_text: str = Field(min_length=1, max_length=5000, description="Réponse du candidat à la question en cours")
    session_id: str | None = Field(
        default=None, description="Identifiant UUID de la session d'entretien (facultatif si déjà en mémoire)"
    )


class GetInterviewStatusParams(BaseModel):
    session_id: str | None = Field(
        default=None, description="Identifiant UUID de la session d'entretien (facultatif)"
    )


def _remember_session(context: ToolContext, session_id: uuid.UUID | None) -> None:
    if context.conversation is None:
        return
    memory = dict(context.conversation.memory or {})
    if session_id is None:
        memory.pop(INTERVIEW_SESSION_KEY, None)
    else:
        memory[INTERVIEW_SESSION_KEY] = str(session_id)
    context.conversation.memory = memory


def _resolve_session(
    context: ToolContext, session_id: str | None, *, active_only: bool = False
) -> InterviewSession | None:
    if context.user is None:
        return None
    candidate_sid = session_id
    if not candidate_sid and context.conversation is not None:
        candidate_sid = (context.conversation.memory or {}).get(INTERVIEW_SESSION_KEY)
    if candidate_sid:
        try:
            uid = uuid.UUID(str(candidate_sid))
        except ValueError:
            return None
        session = context.db.get(InterviewSession, uid)
        if session is not None and session.candidate_id == context.user.id:
            if not active_only or session.status == InterviewSessionStatus.en_cours:
                return session
    query = select(InterviewSession).where(InterviewSession.candidate_id == context.user.id)
    if active_only:
        query = query.where(InterviewSession.status == InterviewSessionStatus.en_cours)
    return context.db.scalar(query.order_by(InterviewSession.created_at.desc()))


@REGISTRY.tool(
    "start_interview",
    "Démarre ou reprend un entretien interactif pour une formation donnée. Sélectionne les questions de la banque "
    "ou en génère en complément, puis renvoie la question en cours à poser au candidat.",
    params=StartInterviewParams,
    kind=ToolKind.action,  # crée une session d'entretien : jamais sans l'accord du candidat (SA-63)
    roles=SIGNED_IN,
    confirmation="Je lance votre entretien pour la formation {program_code} ({num_questions} question(s)). "
    "Confirmez-vous ? (oui / non)",
)
def start_interview(context: ToolContext, params: StartInterviewParams) -> dict:
    if context.user is None:
        return {"erreur": "Authentification requise pour passer un entretien."}
    code = params.program_code.strip().upper()
    program = context.db.scalar(select(Program).where(Program.code == code, Program.is_active.is_(True)))
    if program is None:
        codes = context.db.scalars(select(Program.code).where(Program.is_active.is_(True))).all()
        return {
            "erreur": f"Formation {code} introuvable.",
            "codes_proches": difflib.get_close_matches(code, codes, n=3, cutoff=0.5),
        }

    application = None
    if params.application_reference:
        application = context.db.scalar(
            select(Application).where(
                Application.reference == params.application_reference.strip().upper(),
                Application.candidate_id == context.user.id,
            )
        )
        if application is None:
            return {"erreur": f"Dossier {params.application_reference} introuvable pour ce compte."}

    llm = context.llm or get_llm()
    try:
        session, created = start_or_resume_session(
            context.db,
            context.user,
            program,
            application=application,
            conversation_id=context.conversation.id if context.conversation else None,
            num_questions=params.num_questions,
            llm=llm,
        )
    except ProgramMismatch as exc:
        return {"erreur": str(exc)}
    _remember_session(context, session.id)
    current_q = session.questions[session.current_index]
    return {
        "session_id": str(session.id),
        "program_code": program.code,
        "program_name": program.name,
        "statut": session.status.value,
        "reprise": not created,
        "progression": f"{session.current_index + 1}/{len(session.questions)}",
        "question": public_question_view(current_q),
        "consigne": "Pose cette question au candidat (avec ses options s'il y en a) et attends sa réponse.",
    }


@REGISTRY.tool(
    "submit_interview_answer",
    "Enregistre la réponse du candidat à la question d'entretien en cours, propose une relance si la réponse est "
    "trop courte, ou passe à la question suivante. À la dernière question, génère le rapport de compétences.",
    params=SubmitAnswerParams,
    roles=SIGNED_IN,
)
def submit_interview_answer(context: ToolContext, params: SubmitAnswerParams) -> dict:
    session = _resolve_session(context, params.session_id, active_only=True)
    if session is None:
        return {"erreur": "Aucun entretien en cours trouvé. Appelle d'abord start_interview avec le code de la formation."}

    llm = context.llm or get_llm()
    step, report = submit_answer_and_maybe_evaluate(db=context.db, session=session, answer_text=params.answer_text, llm=llm)
    if step["action"] == "follow_up":
        return {
            "statut": "relance",
            "session_id": str(session.id),
            "question_index": step["question_index"],
            "relance": step["follow_up_prompt"],
            "progression": f"{step['answered_count']}/{step['total_questions']}",
            "consigne": "Pose uniquement cette question de relance au candidat pour qu'il précise sa réponse.",
        }
    if step["action"] == "next_question":
        return {
            "statut": "question_suivante",
            "session_id": str(session.id),
            "progression": f"{step['answered_count'] + 1}/{step['total_questions']}",
            "question": step["next_question"],
            "consigne": "Pose cette question suivante au candidat et attends sa réponse.",
        }

    assert report is not None
    _remember_session(context, None)
    return {
        "statut": "termine",
        "session_id": str(session.id),
        "report_id": str(report.id),
        "niveau": report.level_assessment,
        "score": f"{report.total_score}/{report.max_score}",
        "pourcentage": f"{report.percentage} %",
        "reponses_non_fiables": report.unreliable_count,
        "points_forts": report.strengths,
        "difficultes": report.difficulties,
        "avertissement": report.disclaimer,
        "consigne": (
            "Annonce au candidat que l'entretien est terminé, partage la synthèse indicative sans prendre "
            "aucune décision d'admission ou de refus."
        ),
    }


@REGISTRY.tool(
    "get_interview_status",
    "Consulte la progression de l'entretien interactif du candidat (question en cours ou rapport généré).",
    params=GetInterviewStatusParams,
    roles=SIGNED_IN,
)
def get_interview_status(context: ToolContext, params: GetInterviewStatusParams) -> dict:
    session = _resolve_session(context, params.session_id, active_only=False)
    if session is None:
        return {"erreur": "Aucune session d'entretien trouvée pour ce compte."}
    payload: dict = {
        "session_id": str(session.id),
        "statut": session.status.value,
        "current_index": session.current_index,
        "total_questions": len(session.questions),
        "answered_count": len([a for a in session.answers if a.get("follow_up_answer") is not None or session.current_index > a["question_index"]]),
    }
    if session.status == InterviewSessionStatus.en_cours and session.current_index < len(session.questions):
        payload["question"] = public_question_view(session.questions[session.current_index])
    elif session.report is not None:
        payload["report_id"] = str(session.report.id)
        payload["niveau"] = session.report.level_assessment
        payload["avertissement"] = session.report.disclaimer
    return payload
