"""API des entretiens interactifs et des rapports de compétences (SA-79, SA-80)."""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbDep, require_roles
from app.core.errors import ApiError
from app.db.models import Program, User, UserRole
from app.db.models_workflow import (
    Application,
    CompetencyReport,
    InterviewSession,
    InterviewSessionStatus,
)
from app.domain.interview_engine import DEFAULT_NUM_QUESTIONS, MAX_NUM_QUESTIONS, public_question_view
from app.llm.client import LLMClient, get_llm
from app.services.interview_service import ProgramMismatch, start_or_resume_session, submit_answer_and_maybe_evaluate

router = APIRouter(prefix="/interviews", tags=["entretiens interactifs"])

CandidateDep = Annotated[User, Depends(require_roles(UserRole.candidate))]
TEACHER_ROLES = (
    UserRole.admin,
    UserRole.direction,
    UserRole.academic_iit,
    UserRole.academic_isb,
    UserRole.interviewer,
)
SCOPE_BY_ROLE = {UserRole.academic_iit: "IIT", UserRole.academic_isb: "ISB"}


class InterviewStartIn(BaseModel):
    program_code: str = Field(min_length=2, max_length=40)
    application_reference: str | None = Field(default=None, max_length=20)
    num_questions: int = Field(default=DEFAULT_NUM_QUESTIONS, ge=1, le=MAX_NUM_QUESTIONS)


class InterviewAnswerIn(BaseModel):
    answer_text: str = Field(min_length=1, max_length=5000)
    allow_follow_up: bool = True


class InterviewQuestionPublicOut(BaseModel):
    index: int
    dimension: str
    question_type: str
    difficulty: str
    prompt: str
    options: list[str]
    max_score: str
    follow_up_count: int
    follow_up_prompt: str | None


class InterviewSessionOut(BaseModel):
    id: uuid.UUID
    candidate_id: uuid.UUID
    program_id: int
    program_code: str
    program_name: str
    application_id: uuid.UUID | None
    conversation_id: uuid.UUID | None
    status: InterviewSessionStatus
    current_index: int
    total_questions: int
    current_question: InterviewQuestionPublicOut | None
    answers: list[dict]
    started_at: datetime
    completed_at: datetime | None
    created_at: datetime


class CompetencyReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    interview_session_id: uuid.UUID
    candidate_id: uuid.UUID
    program_id: int
    program_code: str
    program_name: str
    application_id: uuid.UUID | None
    total_score: Decimal
    max_score: Decimal
    percentage: Decimal
    level_assessment: str
    question_evaluations: list[dict]
    unreliable_count: int
    strengths: list[str]
    difficulties: list[str]
    summary_for_teacher: str
    evaluation_source: str
    generated_by_model: str | None
    disclaimer: str
    created_at: datetime


class InterviewStepOut(BaseModel):
    action: str
    session: InterviewSessionOut
    follow_up_prompt: str | None = None
    report: CompetencyReportOut | None = None


def _session_out(session: InterviewSession) -> InterviewSessionOut:
    current_q = (
        InterviewQuestionPublicOut(**public_question_view(session.questions[session.current_index]))
        if session.status == InterviewSessionStatus.en_cours and session.current_index < len(session.questions)
        else None
    )
    return InterviewSessionOut(
        id=session.id,
        candidate_id=session.candidate_id,
        program_id=session.program_id,
        program_code=session.program.code,
        program_name=session.program.name,
        application_id=session.application_id,
        conversation_id=session.conversation_id,
        status=session.status,
        current_index=session.current_index,
        total_questions=len(session.questions),
        current_question=current_q,
        answers=session.answers,
        started_at=session.started_at,
        completed_at=session.completed_at,
        created_at=session.created_at,
    )


def _report_out(report: CompetencyReport) -> CompetencyReportOut:
    return CompetencyReportOut(
        id=report.id,
        interview_session_id=report.interview_session_id,
        candidate_id=report.candidate_id,
        program_id=report.program_id,
        program_code=report.program.code,
        program_name=report.program.name,
        application_id=report.application_id,
        total_score=report.total_score,
        max_score=report.max_score,
        percentage=report.percentage,
        level_assessment=report.level_assessment,
        question_evaluations=report.question_evaluations,
        unreliable_count=report.unreliable_count,
        strengths=report.strengths,
        difficulties=report.difficulties,
        summary_for_teacher=report.summary_for_teacher,
        evaluation_source=report.evaluation_source,
        generated_by_model=report.generated_by_model,
        disclaimer=report.disclaimer,
        created_at=report.created_at,
    )


def _check_scope(program: Program, user: User) -> None:
    scope = SCOPE_BY_ROLE.get(user.role)
    if scope and program.institution.code != scope:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Session hors périmètre", "OUT_OF_SCOPE")


def _load_session(db, session_id: uuid.UUID) -> InterviewSession:
    session = db.scalar(
        select(InterviewSession)
        .where(InterviewSession.id == session_id)
        .options(
            selectinload(InterviewSession.program).selectinload(Program.institution),
            selectinload(InterviewSession.report).selectinload(CompetencyReport.program),
        )
    )
    if session is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Session d'entretien introuvable", "INTERVIEW_SESSION_NOT_FOUND")
    return session


def _check_session_access(session: InterviewSession, user: User) -> None:
    if user.role == UserRole.candidate:
        if session.candidate_id != user.id:
            raise ApiError(
                status.HTTP_404_NOT_FOUND, "Session d'entretien introuvable", "INTERVIEW_SESSION_NOT_FOUND"
            )
        return
    if user.role not in TEACHER_ROLES:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Droits insuffisants", "FORBIDDEN")
    _check_scope(session.program, user)


@router.post("/sessions", response_model=InterviewSessionOut, status_code=status.HTTP_201_CREATED)
def create_interview_session(
    payload: InterviewStartIn,
    db: DbDep,
    user: CandidateDep,
    llm: Annotated[LLMClient, Depends(get_llm)],
):
    code = payload.program_code.strip().upper()
    program = db.scalar(
        select(Program)
        .where(Program.code == code, Program.is_active.is_(True))
        .options(selectinload(Program.institution))
    )
    if program is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Formation introuvable", "PROGRAM_NOT_FOUND")

    application = None
    if payload.application_reference:
        application = db.scalar(
            select(Application).where(
                Application.reference == payload.application_reference.strip().upper(),
                Application.candidate_id == user.id,
            )
        )
        if application is None:
            raise ApiError(status.HTTP_404_NOT_FOUND, "Dossier de candidature introuvable", "APPLICATION_NOT_FOUND")

    try:
        session, _ = start_or_resume_session(
            db,
            user,
            program,
            application=application,
            num_questions=payload.num_questions,
            llm=llm,
        )
    except ProgramMismatch as exc:
        raise ApiError(status.HTTP_409_CONFLICT, str(exc), "APPLICATION_PROGRAM_MISMATCH") from exc
    db.commit()
    return _session_out(_load_session(db, session.id))


@router.get("/sessions", response_model=list[InterviewSessionOut])
def list_interview_sessions(
    db: DbDep,
    user: CurrentUser,
    status_filter: Annotated[InterviewSessionStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    query = select(InterviewSession).options(selectinload(InterviewSession.program).selectinload(Program.institution))
    if user.role == UserRole.candidate:
        query = query.where(InterviewSession.candidate_id == user.id)
    elif user.role in TEACHER_ROLES:
        scope = SCOPE_BY_ROLE.get(user.role)
        if scope:
            query = query.join(Program).where(Program.institution.has(code=scope))
    else:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Droits insuffisants", "FORBIDDEN")
    if status_filter is not None:
        query = query.where(InterviewSession.status == status_filter)
    sessions = db.scalars(query.order_by(InterviewSession.created_at.desc()).offset(offset).limit(limit)).all()
    return [_session_out(s) for s in sessions]


@router.get("/sessions/{session_id}", response_model=InterviewSessionOut)
def read_interview_session(session_id: uuid.UUID, db: DbDep, user: CurrentUser):
    session = _load_session(db, session_id)
    _check_session_access(session, user)
    return _session_out(session)


@router.post("/sessions/{session_id}/answers", response_model=InterviewStepOut)
def submit_interview_session_answer(
    session_id: uuid.UUID,
    payload: InterviewAnswerIn,
    db: DbDep,
    user: CandidateDep,
    llm: Annotated[LLMClient, Depends(get_llm)],
):
    session = _load_session(db, session_id)
    _check_session_access(session, user)
    if session.status != InterviewSessionStatus.en_cours:
        raise ApiError(status.HTTP_409_CONFLICT, "Cet entretien est déjà terminé ou abandonné", "INTERVIEW_NOT_ACTIVE")

    step, report = submit_answer_and_maybe_evaluate(
        db, session, payload.answer_text, llm=llm, allow_follow_up=payload.allow_follow_up
    )
    db.commit()
    db.expire(session, ["report"])
    reloaded = _load_session(db, session.id)
    loaded_report = (
        db.scalar(
            select(CompetencyReport)
            .where(CompetencyReport.id == report.id)
            .options(selectinload(CompetencyReport.program))
        )
        if report is not None
        else None
    )
    return InterviewStepOut(
        action=step["action"],
        session=_session_out(reloaded),
        follow_up_prompt=step.get("follow_up_prompt"),
        report=_report_out(loaded_report) if loaded_report is not None else None,
    )


@router.post("/sessions/{session_id}/abandon", response_model=InterviewSessionOut)
def abandon_interview_session(session_id: uuid.UUID, db: DbDep, user: CandidateDep):
    session = _load_session(db, session_id)
    _check_session_access(session, user)
    if session.status != InterviewSessionStatus.en_cours:
        raise ApiError(status.HTTP_409_CONFLICT, "Cet entretien n'est plus en cours", "INTERVIEW_NOT_ACTIVE")
    session.status = InterviewSessionStatus.abandonne
    db.commit()
    return _session_out(_load_session(db, session.id))


@router.get("/sessions/{session_id}/report", response_model=CompetencyReportOut)
def read_session_competency_report(session_id: uuid.UUID, db: DbDep, user: CurrentUser):
    session = _load_session(db, session_id)
    _check_session_access(session, user)
    if session.report is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "Aucun rapport de compétences généré pour cette session", "REPORT_NOT_FOUND"
        )
    return _report_out(session.report)


@router.get("/reports", response_model=list[CompetencyReportOut])
def list_competency_reports(
    db: DbDep,
    user: CurrentUser,
    program_code: str | None = None,
    has_unreliable: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    if user.role not in TEACHER_ROLES:
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "Seuls les enseignants et responsables peuvent consulter l'ensemble des rapports",
            "FORBIDDEN",
        )
    query = select(CompetencyReport).options(selectinload(CompetencyReport.program).selectinload(Program.institution))
    scope = SCOPE_BY_ROLE.get(user.role)
    if scope:
        query = query.join(Program).where(Program.institution.has(code=scope))
    if program_code:
        query = query.where(CompetencyReport.program.has(code=program_code.strip().upper()))
    if has_unreliable is True:
        query = query.where(CompetencyReport.unreliable_count > 0)
    elif has_unreliable is False:
        query = query.where(CompetencyReport.unreliable_count == 0)
    reports = db.scalars(query.order_by(CompetencyReport.created_at.desc()).offset(offset).limit(limit)).all()
    return [_report_out(r) for r in reports]


@router.get("/reports/{report_id}", response_model=CompetencyReportOut)
def read_competency_report(report_id: uuid.UUID, db: DbDep, user: CurrentUser):
    if user.role not in TEACHER_ROLES:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Droits insuffisants", "FORBIDDEN")
    report = db.scalar(
        select(CompetencyReport)
        .where(CompetencyReport.id == report_id)
        .options(selectinload(CompetencyReport.program).selectinload(Program.institution))
    )
    if report is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Rapport de compétences introuvable", "REPORT_NOT_FOUND")
    _check_scope(report.program, user)
    return _report_out(report)
