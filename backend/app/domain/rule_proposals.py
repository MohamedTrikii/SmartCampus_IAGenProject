"""Règles d'éligibilité proposées à partir des conditions lues sur les sites officiels (SA-87).

Fonctions pures : rien n'est enregistré. Une proposition recopie ce que la page publie ; elle n'a d'effet sur
l'orientation qu'une fois validée par un responsable (POST /rules). Écarter une proposition = enregistrer la règle
inactive : elle garde la trace de la décision et n'est plus proposée tant que la page ne change pas.
"""
import re
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel

from app.db.models import Program
from app.db.models_rules import BusinessRule, RuleKind
from app.domain.rules import applies_to, normalize


class RuleProposal(BaseModel):
    program_code: str
    program_name: str
    institution_code: str
    source_url: str | None
    source_text: str | None  # phrase de la page, pour que le responsable vérifie
    name: str
    field: str
    operator: str
    value: Any
    message: str
    replaces_rule_id: int | None = None  # règle existante que la page officielle contredit maintenant
    current_value: Any = None


class ManualCondition(BaseModel):
    """Formation sans règle dont les conditions ne se traduisent pas automatiquement (ex. diplôme demandé)."""

    program_code: str
    program_name: str
    institution_code: str
    source_url: str | None
    source_text: str | None


class RuleProposals(BaseModel):
    proposals: list[RuleProposal]
    manual: list[ManualCondition]


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return sorted(map(str, normalize(a))) == sorted(map(str, normalize(b)))
    return normalize(a) == normalize(b)


def _conditions(program: Program) -> Iterable[tuple[str, str, Any, str, str]]:
    """(champ, opérateur, valeur, nom, message) pour chaque condition structurée de la formation."""
    sections = list(dict.fromkeys(s for r in program.requirements for s in (r.bac_sections or [])))
    if sections:
        notes = " ".join(r.notes for r in program.requirements if r.notes)
        reserves = re.findall(r"\bBac ((?:(?! Bac )[^()]){3,40}\(sous réserve[^)]*\))", notes, re.I)
        yield ("bac_section", "in", sections, "Bac accepté",
               f"Sections du bac indiquées par l'établissement : {', '.join(sections)}."
               + (f" Attention : {' ; '.join(dict.fromkeys(reserves))}." if reserves else ""))
    averages = [float(r.min_average) for r in program.requirements if r.min_average is not None]
    if averages:
        low = min(averages)
        yield ("bac_average", "gte", low, "Moyenne minimale",
               f"Moyenne minimale indiquée par l'établissement : {low:g}/20.")


def propose_rules(programs: Iterable[Program], rules: Iterable[BusinessRule]) -> RuleProposals:
    eligibility = [r for r in rules if r.kind == RuleKind.eligibility]
    result = RuleProposals(proposals=[], manual=[])
    for program in programs:
        source_text = " ".join(r.notes for r in program.requirements if r.notes) or None
        common = dict(program_code=program.code, program_name=program.name,
                      institution_code=program.institution.code, source_url=program.source_url,
                      source_text=source_text)
        mine = [r for r in eligibility if applies_to(r, program)]
        # sans page source (saisie manuelle non vérifiée), rien ne prouve que la condition est officielle
        conditions = list(_conditions(program)) if program.source_url else []
        if not conditions and not any(r.is_active for r in mine):
            result.manual.append(ManualCondition(**common))
        for field, operator, value, label, message in conditions:
            same_field = [r for r in mine if r.field == field]
            own = [r for r in same_field if r.program_id is not None]
            if any(r.operator == operator and _same(r.value, value) for r in own):
                continue  # déjà validée, ou écartée par un responsable
            if any(r.is_active for r in same_field if r.program_id is None):
                continue  # un responsable a déjà fixé cette condition pour le niveau ou l'établissement
            old = next((r for r in own if r.is_active), own[0] if own else None)
            result.proposals.append(RuleProposal(
                **common, name=f"{label} : {program.name}"[:150], field=field, operator=operator, value=value,
                message=message, replaces_rule_id=old.id if old else None, current_value=old.value if old else None,
            ))
    return result
