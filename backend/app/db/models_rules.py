"""Règles métier définies par les responsables (SA-83).

Une règle est une ligne de la table `business_rules` : un responsable la crée, la modifie ou la désactive
depuis l'API, sans toucher au code. Trois sortes de règles :
  - eligibility   : condition d'accès à une formation (ex. section du bac = Mathématiques pour la Prépa) ;
  - discount      : remise sur les frais (ex. paiement de la totalité en une fois → 10 %) ;
  - required_info : information à obtenir du candidat avant de proposer une orientation (ex. section du bac).

Portée : une formation précise (program_id), un niveau (program_level, ex. toutes les prépas),
un établissement (institution_id), ou tout le catalogue si rien n'est précisé.
Les règles sont évaluées par app/domain/rules.py : le résultat est une PRÉ-ORIENTATION indicative,
jamais une décision d'admission (humain uniquement).
"""
import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models import Base, Institution, Program, ProgramLevel, User, utcnow


class RuleKind(str, enum.Enum):
    eligibility = "eligibility"
    discount = "discount"
    required_info = "required_info"


class BusinessRule(Base):
    __tablename__ = "business_rules"
    __table_args__ = (
        CheckConstraint("discount_percent IS NULL OR (discount_percent > 0 AND discount_percent <= 100)",
                        name="discount_percent_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[RuleKind] = mapped_column(Enum(RuleKind, name="rule_kind"), index=True)
    name: Mapped[str] = mapped_column(String(150))

    # portée (toutes facultatives : rien = tout le catalogue)
    institution_id: Mapped[int | None] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), index=True)
    program_level: Mapped[ProgramLevel | None] = mapped_column(Enum(ProgramLevel, name="program_level"))
    program_id: Mapped[int | None] = mapped_column(ForeignKey("programs.id", ondelete="CASCADE"), index=True)

    # condition : <champ du profil> <opérateur> <valeur>, ex. bac_section in ["Mathématiques"]
    field: Mapped[str] = mapped_column(String(50))
    operator: Mapped[str | None] = mapped_column(String(10))  # vide pour required_info
    value: Mapped[object | None] = mapped_column(JSON)

    # effet
    discount_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))  # discount uniquement
    fee_type: Mapped[str | None] = mapped_column(String(50))  # discount : vide = tous les frais
    question: Mapped[str | None] = mapped_column(String(300))  # required_info : question à poser
    message: Mapped[str | None] = mapped_column(Text)  # explication donnée au candidat

    priority: Mapped[int] = mapped_column(Integer, default=100)  # plus petit = demandé / appliqué en premier
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    institution: Mapped[Institution | None] = relationship()
    program: Mapped[Program | None] = relationship()
    created_by: Mapped[User | None] = relationship()
