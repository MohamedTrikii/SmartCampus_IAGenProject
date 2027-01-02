"""Orchestration des sessions d'entretien interactif et des rapports de compétences (SA-79, SA-80)."""
import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Program, User
from app.db.models_workflow import (
    Application,
    ApplicationStatus,
    CompetencyReport,
    InterviewSession,
    InterviewSessionStatus,
    QuestionBankQuestion,
)
from app.domain.interview_engine import (
    DEFAULT_NUM_QUESTIONS,
    build_interview_questions,
    evaluate_interview_session,
    process_answer,
)
from app.domain.workflow import AGENT_IA, CANDIDAT, change_status, record_candidate_activity
from app.llm.client import LLMClient


# Un QCM rattaché à un dossier fait avancer ce dossier : le candidat ne peut pas le raccourcir en dessous.
MIN_DOSSIER_QUESTIONS = DEFAULT_NUM_QUESTIONS


class ProgramMismatch(ValueError):
    """Le QCM demandé ne porte pas sur la formation du dossier."""


def _counts_for(session: InterviewSession, application: Application) -> bool:
    """Ce QCM peut-il faire avancer ce dossier ? Même formation et assez de questions."""
    return session.program_id == application.program_id and len(session.questions) >= MIN_DOSSIER_QUESTIONS


def start_or_resume_session(
    db: Session,
    candidate: User,
    program: Program,
    *,
    application: Application | None = None,
    conversation_id: uuid.UUID | None = None,
    num_questions: int = DEFAULT_NUM_QUESTIONS,
    llm: LLMClient | None = None,
) -> tuple[InterviewSession, bool]:
    """Reprend une session en cours pour ce candidat et cette formation, ou en crée une nouvelle.

    Avec un dossier : ProgramMismatch si la formation n'est pas celle du dossier, et au moins MIN_DOSSIER_QUESTIONS.
    """
    if application is not None:
        if application.program_id != program.id:
            raise ProgramMismatch("Le QCM doit porter sur la formation choisie dans votre dossier.")
        num_questions = max(num_questions, MIN_DOSSIER_QUESTIONS)
        record_candidate_activity(application)
    query = select(InterviewSession).where(
        InterviewSession.candidate_id == candidate.id,
        InterviewSession.program_id == program.id,
        InterviewSession.status == InterviewSessionStatus.en_cours,
    )
    if application is not None:
        # jamais la session d'un autre dossier ; celle de ce dossier passe avant une session sans dossier
        query = query.where(
            or_(InterviewSession.application_id == application.id, InterviewSession.application_id.is_(None))
        ).order_by(InterviewSession.application_id.is_(None))
    candidates = db.scalars(query.order_by(InterviewSession.created_at.desc()))
    existing = next((s for s in candidates if application is None or _counts_for(s, application)), None)
    if existing is not None:
        if application is not None and existing.application_id is None:
            # commencée dans le chat sans dossier : sans ce lien, le dossier resterait en attente de QCM à la fin
            existing.application_id = application.id
        if conversation_id is not None and existing.conversation_id is None:
            existing.conversation_id = conversation_id
        return existing, False

    bank_questions = db.scalars(
        select(QuestionBankQuestion)
        .where(QuestionBankQuestion.program_id == program.id, QuestionBankQuestion.is_active.is_(True))
        .options(
            selectinload(QuestionBankQuestion.reference_answers),
            selectinload(QuestionBankQuestion.criteria),
        )
        .order_by(QuestionBankQuestion.id)
    ).all()

    questions, model_used = build_interview_questions(program, bank_questions, num_questions, llm)
    session = InterviewSession(
        candidate_id=candidate.id,
        program_id=program.id,
        application_id=application.id if application else None,
        conversation_id=conversation_id,
        status=InterviewSessionStatus.en_cours,
        current_index=0,
        questions=questions,
        answers=[],
        generated_by_model=model_used,
    )
    db.add(session)
    db.flush()
    return session, True


def submit_answer_and_maybe_evaluate(
    db: Session,
    session: InterviewSession,
    answer_text: str,
    *,
    llm: LLMClient | None = None,
    allow_follow_up: bool = True,
) -> tuple[dict, CompetencyReport | None]:
    """Enregistre la réponse ; lorsque l'entretien se termine, génère le rapport de compétences."""
    step = process_answer(session, answer_text, llm=llm, allow_follow_up=allow_follow_up)
    if session.application_id is not None and (dossier := db.get(Application, session.application_id)) is not None:
        record_candidate_activity(dossier)
    if step["action"] != "completed":
        return step, None

    generated = evaluate_interview_session(session, llm=llm)
    report = CompetencyReport(
        interview_session_id=session.id,
        candidate_id=session.candidate_id,
        program_id=session.program_id,
        application_id=session.application_id,
        total_score=generated.total_score,
        max_score=generated.max_score,
        percentage=generated.percentage,
        level_assessment=generated.level_assessment,
        question_evaluations=generated.question_evaluations,
        unreliable_count=generated.unreliable_count,
        strengths=generated.strengths,
        difficulties=generated.difficulties,
        summary_for_teacher=generated.summary_for_teacher,
        evaluation_source=generated.evaluation_source,
        generated_by_model=generated.generated_by_model,
        disclaimer=generated.disclaimer,
    )
    db.add(report)
    db.flush()

    if session.application_id is not None:
        application = db.get(Application, session.application_id)
        # revérifié à la fin : la formation du brouillon a pu changer depuis le début du QCM
        if application is not None and _counts_for(session, application):
            if application.status == ApplicationStatus.en_attente_qcm:
                change_status(
                    db,
                    application,
                    ApplicationStatus.qcm_termine,
                    CANDIDAT,
                    user_id=session.candidate_id,
                    comment="Entretien interactif terminé",
                )
            if application.status == ApplicationStatus.qcm_termine:
                change_status(
                    db,
                    application,
                    ApplicationStatus.prete_entretien,
                    AGENT_IA,
                    comment="Rapport de compétences généré pour l'enseignant",
                )

    return step, report
