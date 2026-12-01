"""Administration de la banque de questions, réponses de référence et barèmes par formation."""
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DbDep, require_roles
from app.core.errors import ApiError
from app.db.models import Program, ProgramLevel, User, UserRole
from app.db.models_workflow import (
    QuestionBankQuestion,
    QuestionDifficulty,
    QuestionDimension,
    QuestionEvaluationCriterion,
    QuestionReferenceAnswer,
    QuestionType,
)

router = APIRouter(tags=["banque de questions"])
MANAGER_ROLES = (UserRole.admin, UserRole.academic_iit, UserRole.academic_isb)
ManagerDep = Annotated[User, Depends(require_roles(*MANAGER_ROLES))]
SCOPES = {UserRole.academic_iit: "IIT", UserRole.academic_isb: "ISB"}


class ReferenceAnswerIn(BaseModel):
    answer_text: str = Field(min_length=1, max_length=10000)
    is_correct: bool = False


class EvaluationCriterionIn(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(min_length=1, max_length=5000)
    max_points: Decimal = Field(gt=0, le=1000)
    position: int = Field(ge=0)


class QuestionIn(BaseModel):
    dimension: QuestionDimension
    question_type: QuestionType
    difficulty: QuestionDifficulty
    prompt: str = Field(min_length=5, max_length=10000)
    options: list[str] = Field(default_factory=list, max_length=20)
    max_score: Decimal = Field(gt=0, le=1000)
    is_active: bool = True
    reference_answers: list[ReferenceAnswerIn] = Field(max_length=20)
    criteria: list[EvaluationCriterionIn] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_scoring(self):
        if not self.reference_answers:
            raise ValueError("Il faut au moins une réponse de référence")
        answer_texts = [answer.answer_text.strip() for answer in self.reference_answers]
        if any(not answer for answer in answer_texts) or len({a.casefold() for a in answer_texts}) != len(answer_texts):
            raise ValueError("Les réponses de référence doivent être non vides et uniques")

        if self.question_type == QuestionType.ouverte:
            if self.options:
                raise ValueError("Une question ouverte ne doit pas proposer d'options")
            if not self.criteria:
                raise ValueError("Une question ouverte doit avoir des critères de notation")
        else:
            options = [option.strip() for option in self.options]
            if len(options) < 2:
                raise ValueError("Une question à choix doit proposer au moins deux options")
            if any(not option for option in options) or len({o.casefold() for o in options}) != len(options):
                raise ValueError("Les options doivent être non vides et uniques")
            if any(answer not in options for answer in answer_texts):
                raise ValueError("Chaque réponse de référence doit correspondre à une option")
            correct_count = sum(answer.is_correct for answer in self.reference_answers)
            if self.question_type == QuestionType.choix_unique and correct_count != 1:
                raise ValueError("Une question à choix unique doit avoir exactement une réponse correcte")
            if self.question_type == QuestionType.choix_multiple and correct_count < 1:
                raise ValueError("Une question à choix multiple doit avoir au moins une réponse correcte")

        if self.criteria:
            points = sum((criterion.max_points for criterion in self.criteria), Decimal("0"))
            if points != self.max_score:
                raise ValueError("La somme des critères doit être égale au barème maximal de la question")
            positions = [criterion.position for criterion in self.criteria]
            if len(set(positions)) != len(positions):
                raise ValueError("La position des critères doit être unique")
        return self


class ReferenceAnswerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    answer_text: str
    is_correct: bool
    position: int


class EvaluationCriterionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    max_points: Decimal
    position: int


class QuestionOut(BaseModel):
    id: int
    program_code: str
    program_name: str
    dimension: QuestionDimension
    question_type: QuestionType
    difficulty: QuestionDifficulty
    prompt: str
    options: list[str]
    max_score: Decimal
    is_active: bool
    reference_answers: list[ReferenceAnswerOut]
    criteria: list[EvaluationCriterionOut]
    created_by_id: str | None
    created_at: datetime
    updated_at: datetime


def _program(db, program_code: str, user: User) -> Program:
    program = db.scalar(
        select(Program).where(Program.code == program_code).options(selectinload(Program.institution))
    )
    if program is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Formation introuvable", "PROGRAM_NOT_FOUND")
    if not program.is_active:
        raise ApiError(status.HTTP_409_CONFLICT, "La formation est inactive", "PROGRAM_INACTIVE")
    scope = SCOPES.get(user.role)
    if scope and program.institution.code != scope:
        raise ApiError(status.HTTP_403_FORBIDDEN, f"Vous ne pouvez gérer que les formations {scope}",
                       "OUT_OF_SCOPE")
    return program


def _load_question(db, question_id: int) -> QuestionBankQuestion:
    question = db.scalar(
        select(QuestionBankQuestion)
        .where(QuestionBankQuestion.id == question_id)
        .options(
            selectinload(QuestionBankQuestion.program).selectinload(Program.institution),
            selectinload(QuestionBankQuestion.reference_answers),
            selectinload(QuestionBankQuestion.criteria),
        )
    )
    if question is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Question introuvable", "QUESTION_NOT_FOUND")
    return question


def _check_question_scope(db, question: QuestionBankQuestion, user: User) -> None:
    scope = SCOPES.get(user.role)
    if scope and question.program.institution.code != scope:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Question introuvable", "QUESTION_NOT_FOUND")


def _to_out(question: QuestionBankQuestion) -> QuestionOut:
    return QuestionOut(
        id=question.id,
        program_code=question.program.code,
        program_name=question.program.name,
        dimension=question.dimension,
        question_type=question.question_type,
        difficulty=question.difficulty,
        prompt=question.prompt,
        options=question.options,
        max_score=question.max_score,
        is_active=question.is_active,
        reference_answers=[
            ReferenceAnswerOut.model_validate(answer)
            for answer in sorted(question.reference_answers, key=lambda answer: answer.position)
        ],
        criteria=[
            EvaluationCriterionOut.model_validate(criterion)
            for criterion in sorted(question.criteria, key=lambda criterion: criterion.position)
        ],
        created_by_id=str(question.created_by_id) if question.created_by_id else None,
        created_at=question.created_at,
        updated_at=question.updated_at,
    )


def _apply(question: QuestionBankQuestion, payload: QuestionIn, program: Program, user: User) -> None:
    question.program = program
    question.dimension = payload.dimension
    question.question_type = payload.question_type
    question.difficulty = payload.difficulty
    question.prompt = payload.prompt.strip()
    question.options = [option.strip() for option in payload.options]
    question.max_score = payload.max_score
    question.is_active = payload.is_active
    question.created_by_id = question.created_by_id or user.id
    question.reference_answers = [
        QuestionReferenceAnswer(
            answer_text=answer.answer_text.strip(),
            is_correct=answer.is_correct,
            position=position,
        )
        for position, answer in enumerate(payload.reference_answers)
    ]
    question.criteria = [
        QuestionEvaluationCriterion(
            name=criterion.name.strip(),
            description=criterion.description.strip(),
            max_points=criterion.max_points,
            position=criterion.position,
        )
        for criterion in payload.criteria
    ]


def _from_question(db, question: QuestionBankQuestion, user: User) -> QuestionOut:
    _check_question_scope(db, question, user)
    return _to_out(question)


@router.get("/question-bank", response_model=list[QuestionOut])
def list_questions(
    db: DbDep,
    user: ManagerDep,
    program_code: str | None = None,
    dimension: QuestionDimension | None = None,
    difficulty: QuestionDifficulty | None = None,
    active_only: bool = True,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    query = select(QuestionBankQuestion).options(
        selectinload(QuestionBankQuestion.program).selectinload(Program.institution),
        selectinload(QuestionBankQuestion.reference_answers),
        selectinload(QuestionBankQuestion.criteria),
    )
    if program_code:
        program = _program(db, program_code, user)
        query = query.where(QuestionBankQuestion.program_id == program.id)
    else:
        scope = SCOPES.get(user.role)
        if scope:
            query = query.join(Program).where(Program.institution.has(code=scope))
    if dimension:
        query = query.where(QuestionBankQuestion.dimension == dimension)
    if difficulty:
        query = query.where(QuestionBankQuestion.difficulty == difficulty)
    if active_only:
        query = query.where(QuestionBankQuestion.is_active.is_(True))
    questions = db.scalars(
        query.order_by(QuestionBankQuestion.program_id, QuestionBankQuestion.id).offset(offset).limit(limit)
    ).all()
    return [_to_out(question) for question in questions]


@router.post(
    "/programs/{program_code}/question-bank",
    response_model=QuestionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_question(program_code: str, payload: QuestionIn, db: DbDep, user: ManagerDep):
    program = _program(db, program_code, user)
    question = QuestionBankQuestion()
    _apply(question, payload, program, user)
    db.add(question)
    db.commit()
    return _to_out(_load_question(db, question.id))


@router.get("/question-bank/{question_id}", response_model=QuestionOut)
def read_question(question_id: int, db: DbDep, user: ManagerDep):
    return _from_question(db, _load_question(db, question_id), user)


@router.put("/question-bank/{question_id}", response_model=QuestionOut)
def update_question(question_id: int, payload: QuestionIn, db: DbDep, user: ManagerDep):
    question = _load_question(db, question_id)
    _check_question_scope(db, question, user)
    program = _program(db, question.program.code, user)
    _apply(question, payload, program, user)
    db.commit()
    return _to_out(_load_question(db, question.id))


@router.delete("/question-bank/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_question(question_id: int, db: DbDep, user: ManagerDep):
    question = _load_question(db, question_id)
    _check_question_scope(db, question, user)
    db.delete(question)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
