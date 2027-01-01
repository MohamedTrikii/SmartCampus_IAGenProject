"""Règles métier (SA-83) : les responsables les gèrent, le chatbot et le candidat les consultent.

- /rules (lecture et écriture) : admin, direction, responsables académiques (périmètre de leur établissement) ;
- /rules/proposals : règles tirées des conditions lues sur les sites officiels, à valider par un responsable ;
- /orientation/evaluate (public) : pré-orientation indicative à partir d'un profil, sans décision officielle.
"""
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DbDep, require_roles
from app.core.errors import ApiError
from app.db.models import Institution, Program, ProgramLevel, User, UserRole
from app.db.models_rules import BusinessRule, RuleKind
from app.domain.rule_proposals import RuleProposals, propose_rules
from app.domain.rules import Evaluation, evaluate, validate_condition

router = APIRouter(tags=["règles métier"])
MANAGERS = (UserRole.admin, UserRole.direction, UserRole.academic_iit, UserRole.academic_isb)
ManagerDep = Annotated[User, Depends(require_roles(*MANAGERS))]
SCOPES = {UserRole.academic_iit: "IIT", UserRole.academic_isb: "ISB"}
EVALUATION = TypeAdapter(Evaluation)  # montants en chaînes, comme l'API catalogue (pas d'arrondi flottant)


class RuleIn(BaseModel):
    kind: RuleKind
    name: str = Field(min_length=3, max_length=150)
    institution_code: str | None = None
    program_level: ProgramLevel | None = None
    program_code: str | None = None
    field: str
    operator: str | None = None
    value: Any = None
    discount_percent: Decimal | None = Field(default=None, gt=0, le=100)
    fee_type: str | None = Field(default=None, max_length=50)
    question: str | None = Field(default=None, max_length=300)
    message: str | None = None
    priority: int = Field(default=100, ge=0, le=1000)
    is_active: bool = True


class RuleOut(BaseModel):
    id: int
    kind: RuleKind
    name: str
    institution_code: str | None
    program_level: ProgramLevel | None
    program_code: str | None
    field: str
    operator: str | None
    value: Any
    discount_percent: Decimal | None
    fee_type: str | None
    question: str | None
    message: str | None
    priority: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProfileIn(BaseModel):
    """Ce que le candidat a déjà dit : tout est facultatif, ce qui manque est demandé."""

    bac_section: str | None = Field(default=None, max_length=100,
                                    description="Section du bac, ex. Mathématiques, Sciences expérimentales")
    bac_average: float | None = Field(default=None, ge=0, le=20, description="Moyenne générale du bac sur 20")
    math_grade: float | None = Field(default=None, ge=0, le=20, description="Note de mathématiques au bac sur 20")
    bac_year: int | None = Field(default=None, ge=1990, le=2100, description="Année du bac")
    current_level: str | None = Field(default=None, max_length=50,
                                      description="Niveau actuel, ex. terminale, bac obtenu, licence en cours")
    interests: list[str] = Field(default_factory=list, description="Domaines qui intéressent le candidat")
    city: str | None = Field(default=None, max_length=100, description="Ville du candidat")
    payment_mode: str | None = Field(default=None, pattern="^(full|installments)$",
                                     description="full = payer tout en une fois, installments = par tranches")


class EvaluateIn(BaseModel):
    profile: ProfileIn = Field(default_factory=ProfileIn)
    program_codes: list[str] | None = None  # vide = toutes les formations actives (filtrées ci-dessous)
    institution_code: str | None = None
    program_level: ProgramLevel | None = None


def to_out(rule: BusinessRule) -> RuleOut:
    return RuleOut(
        id=rule.id, kind=rule.kind, name=rule.name,
        institution_code=rule.institution.code if rule.institution else None,
        program_level=rule.program_level, program_code=rule.program.code if rule.program else None,
        field=rule.field, operator=rule.operator, value=rule.value, discount_percent=rule.discount_percent,
        fee_type=rule.fee_type, question=rule.question, message=rule.message, priority=rule.priority,
        is_active=rule.is_active, created_at=rule.created_at, updated_at=rule.updated_at,
    )


def _invalid(message: str) -> ApiError:
    return ApiError(status.HTTP_422_UNPROCESSABLE_ENTITY, message, "INVALID_RULE")


def _check_scope(user: User, institution: Institution | None) -> None:
    """Un responsable IIT ne gère que les règles de l'IIT (pas de règle générale), idem pour l'ISB."""
    scope = SCOPES.get(user.role)
    if scope and (institution is None or institution.code != scope):
        raise ApiError(status.HTTP_403_FORBIDDEN, f"Vous ne pouvez gérer que les règles {scope}", "OUT_OF_SCOPE")


def _apply(db, rule: BusinessRule, payload: RuleIn, user: User) -> None:
    error = validate_condition(payload.kind, payload.field, payload.operator, payload.value)
    if error:
        raise _invalid(error)
    if (payload.kind == RuleKind.discount) != (payload.discount_percent is not None):
        raise _invalid("discount_percent est obligatoire pour une remise, et interdit pour les autres règles")
    if payload.fee_type and payload.kind != RuleKind.discount:
        raise _invalid("fee_type ne concerne que les remises")

    program = None
    if payload.program_code:
        program = db.scalar(select(Program).where(Program.code == payload.program_code))
        if program is None:
            raise ApiError(status.HTTP_404_NOT_FOUND, "Formation introuvable", "PROGRAM_NOT_FOUND")
    institution = None
    if payload.institution_code:
        institution = db.scalar(select(Institution).where(Institution.code == payload.institution_code.upper()))
        if institution is None:
            raise ApiError(status.HTTP_400_BAD_REQUEST, "Établissement inconnu", "UNKNOWN_INSTITUTION")
    if program is not None:
        if institution is not None and institution.id != program.institution_id:
            raise _invalid("La formation n'appartient pas à cet établissement")
        institution = db.get(Institution, program.institution_id)
    _check_scope(user, institution)

    data = payload.model_dump(exclude={"institution_code", "program_code"})
    for key, value in data.items():
        setattr(rule, key, value)
    rule.institution_id = institution.id if institution else None
    rule.program_id = program.id if program else None


def _load(db, rule_id: int) -> BusinessRule:
    rule = db.scalar(
        select(BusinessRule).where(BusinessRule.id == rule_id)
        .options(selectinload(BusinessRule.institution), selectinload(BusinessRule.program))
    )
    if rule is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Règle introuvable", "RULE_NOT_FOUND")
    return rule


@router.get("/rules", response_model=list[RuleOut])
def list_rules(
    db: DbDep, user: ManagerDep,
    kind: RuleKind | None = None,
    institution: Annotated[str | None, Query(description="IIT, ISB")] = None,
    active_only: bool = False,
):
    query = select(BusinessRule).options(selectinload(BusinessRule.institution), selectinload(BusinessRule.program))
    if kind:
        query = query.where(BusinessRule.kind == kind)
    if institution:
        query = query.join(Institution, BusinessRule.institution_id == Institution.id).where(
            Institution.code == institution.upper())
    if active_only:
        query = query.where(BusinessRule.is_active.is_(True))
    rules = db.scalars(query.order_by(BusinessRule.kind, BusinessRule.priority, BusinessRule.id)).all()
    return [to_out(r) for r in rules]


@router.get("/rules/proposals", response_model=RuleProposals)
def list_rule_proposals(db: DbDep, user: ManagerDep):
    """Lecture seule : une proposition ne s'applique qu'une fois enregistrée par un responsable (POST /rules)."""
    query = (
        select(Program).join(Institution).where(Program.is_active.is_(True))
        .options(selectinload(Program.institution), selectinload(Program.requirements))
        .order_by(Institution.code, Program.name)
    )
    if scope := SCOPES.get(user.role):
        query = query.where(Institution.code == scope)
    rules = db.scalars(select(BusinessRule).where(BusinessRule.kind == RuleKind.eligibility)).all()
    return propose_rules(db.scalars(query).all(), rules)


@router.post("/rules", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
def create_rule(payload: RuleIn, db: DbDep, user: ManagerDep):
    rule = BusinessRule(created_by_id=user.id)
    _apply(db, rule, payload, user)
    db.add(rule)
    db.commit()
    return to_out(_load(db, rule.id))


@router.put("/rules/{rule_id}", response_model=RuleOut)
def update_rule(rule_id: int, payload: RuleIn, db: DbDep, user: ManagerDep):
    rule = _load(db, rule_id)
    _check_scope(user, rule.institution)  # on ne modifie pas la règle d'un autre établissement
    _apply(db, rule, payload, user)
    db.commit()
    return to_out(_load(db, rule.id))


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: int, db: DbDep, user: ManagerDep):
    rule = _load(db, rule_id)
    _check_scope(user, rule.institution)
    db.delete(rule)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def active_rules(db) -> list[BusinessRule]:
    return list(db.scalars(
        select(BusinessRule).where(BusinessRule.is_active.is_(True))
        .options(selectinload(BusinessRule.institution), selectinload(BusinessRule.program))
        .order_by(BusinessRule.priority, BusinessRule.id)
    ).all())


@router.post("/orientation/evaluate")
def evaluate_orientation(payload: EvaluateIn, db: DbDep):
    """Pré-orientation indicative : questions encore à poser, éligibilité par formation, frais et remises."""
    programs, missing = programs_to_evaluate(db, payload.program_codes, payload.institution_code,
                                             payload.program_level)
    if missing:
        raise ApiError(status.HTTP_404_NOT_FOUND, f"Formations introuvables : {', '.join(missing)}",
                       "PROGRAM_NOT_FOUND")
    return EVALUATION.dump_python(evaluate(active_rules(db), payload.profile.model_dump(), programs), mode="json")


def programs_to_evaluate(db, program_codes: list[str] | None = None, institution_code: str | None = None,
                         program_level: ProgramLevel | None = None) -> tuple[list[Program], list[str]]:
    """Formations actives filtrées, et codes demandés introuvables (partagé avec l'outil de l'agent, SA-66)."""
    codes = [c.strip().upper() for c in program_codes or []]
    query = (
        select(Program).where(Program.is_active.is_(True))
        .options(selectinload(Program.institution), selectinload(Program.fees))
        .order_by(Program.code)
    )
    if codes:
        query = query.where(Program.code.in_(codes))
    if institution_code:
        query = query.join(Institution, Program.institution_id == Institution.id).where(
            Institution.code == institution_code.strip().upper())
    if program_level:
        query = query.where(Program.level == program_level)
    programs = list(db.scalars(query).all())
    found = {p.code for p in programs}
    return programs, [c for c in dict.fromkeys(codes) if c not in found]
