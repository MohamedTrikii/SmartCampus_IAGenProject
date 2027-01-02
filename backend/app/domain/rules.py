"""Moteur des règles métier (SA-83) : éligibilité, remises, informations à demander.

Fonctions pures (aucun accès à la base) : elles reçoivent les règles actives, le profil du candidat et les
formations, et renvoient une PRÉ-ORIENTATION indicative. La décision d'admission reste humaine.

Choix documentés (docs/regles-metier.md) :
- une règle dont le champ est inconnu du profil ne refuse rien : la formation passe « à compléter » et la
  question correspondante est posée au candidat ;
- les remises ne se cumulent pas : seule la plus forte s'applique (TODO : à confirmer par la direction).
"""
import unicodedata
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable

from app.db.models import Program
from app.db.models_rules import BusinessRule, RuleKind

# Champs du profil que les règles peuvent utiliser, avec leur type et la question posée par défaut.
PROFILE_FIELDS: dict[str, tuple[str, str]] = {
    "bac_section": ("text", "Quelle est votre section du bac (Mathématiques, Sciences expérimentales, Technique, "
                            "Informatique, Économie et gestion, Lettres…) ?"),
    "bac_average": ("number", "Quelle est votre moyenne générale au bac (ou votre moyenne attendue) ?"),
    "math_grade": ("number", "Quelle est votre note de mathématiques au bac ?"),
    "bac_year": ("number", "En quelle année avez-vous obtenu (ou allez-vous passer) le bac ?"),
    "current_level": ("text", "Quel est votre niveau actuel (terminale, bac obtenu, licence en cours…) ?"),
    "interests": ("list", "Quels domaines vous intéressent (informatique, génie civil, gestion…) ?"),
    "city": ("text", "Dans quelle ville habitez-vous ?"),
    "payment_mode": ("text", "Comptez-vous payer les frais en une seule fois (full) ou en plusieurs tranches "
                             "(installments) ?"),
}

OPERATORS = {"eq", "neq", "in", "not_in", "gte", "gt", "lte", "lt"}
LIST_OPERATORS = {"in", "not_in"}
NUMBER_OPERATORS = {"gte", "gt", "lte", "lt"}

DISCLAIMER = ("Pré-orientation indicative calculée à partir des règles publiées par les responsables : "
              "la décision d'admission appartient à l'établissement.")


def normalize(value: Any) -> Any:
    """Comparaison insensible à la casse, aux accents et aux espaces (« mathematiques » = « Mathématiques »)."""
    if isinstance(value, str):
        text = unicodedata.normalize("NFKD", value.strip().casefold())
        return "".join(c for c in text if not unicodedata.combining(c))
    if isinstance(value, (list, tuple, set)):
        return [normalize(v) for v in value]
    return value


# Une même section a plusieurs noms : « Sciences techniques » (candidat) = « Technique » (pages officielles).
BAC_SYNONYMS = (
    ("math", "mathematiques"), ("sciences exp", "sciences experimentales"), ("sciences tech", "technique"),
    ("techni", "technique"), ("sciences de l'info", "informatique"), ("sciences info", "informatique"),
    ("info", "informatique"), ("eco", "economie et gestion"), ("lettre", "lettres"), ("sport", "sport"),
)


def canonical_bac(value: Any) -> Any:
    """Nom unique d'une section du bac déjà normalisée ; un nom inconnu est laissé tel quel."""
    if isinstance(value, list):
        return [canonical_bac(v) for v in value]
    if not isinstance(value, str):
        return value
    text = value.replace("\u2019", "'").removeprefix("bac ").removeprefix("section ")
    return next((name for prefix, name in BAC_SYNONYMS if text.startswith(prefix)), text)


def validate_condition(kind: RuleKind, field_name: str, operator: str | None, value: Any) -> str | None:
    """Renvoie un message d'erreur si la règle est mal formée, sinon None (utilisé par l'API)."""
    if field_name not in PROFILE_FIELDS:
        return f"Champ inconnu : {field_name} (champs possibles : {', '.join(PROFILE_FIELDS)})"
    if kind == RuleKind.required_info:
        return None if operator is None else "Une règle required_info n'a pas d'opérateur"
    if operator not in OPERATORS:
        return f"Opérateur inconnu : {operator} (possibles : {', '.join(sorted(OPERATORS))})"
    if operator in LIST_OPERATORS and not (isinstance(value, list) and value):
        return f"L'opérateur {operator} attend une liste non vide"
    if operator in NUMBER_OPERATORS and (isinstance(value, bool) or not isinstance(value, (int, float))):
        return f"L'opérateur {operator} attend un nombre"
    if operator in {"eq", "neq"} and value is None:
        return f"L'opérateur {operator} attend une valeur"
    return None


def condition_holds(rule: BusinessRule, profile: dict[str, Any]) -> bool | None:
    """True / False, ou None si l'information manque dans le profil."""
    actual = profile.get(rule.field)
    if actual is None or actual == "" or actual == []:
        return None
    actual, expected = normalize(actual), normalize(rule.value)
    if rule.field == "bac_section":
        actual, expected = canonical_bac(actual), canonical_bac(expected)
    op = rule.operator
    if isinstance(actual, list):  # champ liste (centres d'intérêt) : vrai si un élément correspond
        if op in {"in", "eq"}:
            return any(a in (expected if op == "in" else [expected]) for a in actual)
        if op in {"not_in", "neq"}:
            return all(a not in (expected if op == "not_in" else [expected]) for a in actual)
        return None
    if op == "eq":
        return actual == expected
    if op == "neq":
        return actual != expected
    if op == "in":
        return actual in expected
    if op == "not_in":
        return actual not in expected
    try:
        a, e = float(actual), float(expected)
    except (TypeError, ValueError):
        return None
    return {"gte": a >= e, "gt": a > e, "lte": a <= e, "lt": a < e}[op]


def applies_to(rule: BusinessRule, program: Program | None) -> bool:
    """La règle concerne-t-elle cette formation ? (program=None : règles générales seulement)"""
    if program is None:
        return rule.program_id is None and rule.program_level is None and rule.institution_id is None
    if rule.program_id is not None and rule.program_id != program.id:
        return False
    if rule.program_level is not None and rule.program_level != program.level:
        return False
    if rule.institution_id is not None and rule.institution_id != program.institution_id:
        return False
    return True


@dataclass
class Question:
    field: str
    question: str
    priority: int


@dataclass
class FeeResult:
    fee_type: str
    academic_year: str
    amount: Decimal
    currency: str
    discount_percent: Decimal | None = None
    discount_rule: str | None = None
    final_amount: Decimal | None = None


@dataclass
class ProgramResult:
    code: str
    name: str
    institution: str
    status: str  # eligible | non_eligible | a_completer
    reasons: list[str] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    fees: list[FeeResult] = field(default_factory=list)
    possible_discounts: list[str] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)  # conditions publiées, même remplies (réserves à lire)
    has_conditions: bool = False  # False : aucune condition d'accès saisie, « eligible » ne prouve rien


@dataclass
class Evaluation:
    questions: list[Question]
    programs: list[ProgramResult]
    disclaimer: str = DISCLAIMER


def _question_for(rule: BusinessRule | None, field_name: str) -> str:
    return (rule.question if rule and rule.question else None) or PROFILE_FIELDS[field_name][1]


def _discount_label(rule: BusinessRule) -> str:
    return rule.message or f"{rule.name} : -{rule.discount_percent.normalize():f} %"


def evaluate(rules: Iterable[BusinessRule], profile: dict[str, Any], programs: Iterable[Program]) -> Evaluation:
    active = sorted((r for r in rules if r.is_active), key=lambda r: (r.priority, r.id or 0))
    programs = list(programs)
    questions: dict[str, Question] = {}

    def ask(field_name: str, rule: BusinessRule | None, priority: int) -> None:
        if field_name not in questions or priority < questions[field_name].priority:
            questions[field_name] = Question(field_name, _question_for(rule, field_name), priority)

    # 1. informations à demander avant toute orientation (règles générales et règles des formations)
    for rule in active:
        if rule.kind == RuleKind.required_info and profile.get(rule.field) in (None, "", []):
            if applies_to(rule, None) or any(applies_to(rule, p) for p in programs):
                ask(rule.field, rule, rule.priority)

    results = []
    for program in programs:
        mine = [r for r in active if applies_to(r, program)]
        result = ProgramResult(program.code, program.name, program.institution.code, "eligible")

        # 2. éligibilité
        for rule in (r for r in mine if r.kind == RuleKind.eligibility):
            result.has_conditions = True
            if rule.message:
                result.conditions.append(rule.message)
            holds = condition_holds(rule, profile)
            if holds is None:
                result.missing_fields.append(rule.field)
                ask(rule.field, rule, rule.priority)
            elif not holds:
                result.reasons.append(rule.message or rule.name)
        if result.reasons:
            result.status = "non_eligible"
        elif result.missing_fields:
            result.status = "a_completer"

        # 3. frais officiels et remises (la plus forte, non cumulable)
        discounts = [r for r in mine if r.kind == RuleKind.discount]
        for fee in (f for f in program.fees if f.is_official):
            line = FeeResult(fee.fee_type, fee.academic_year, fee.amount, fee.currency)
            best: BusinessRule | None = None
            for rule in discounts:
                if rule.fee_type and rule.fee_type != fee.fee_type:
                    continue
                holds = condition_holds(rule, profile)
                if holds and (best is None or rule.discount_percent > best.discount_percent):
                    best = rule
            if best is not None:
                line.discount_percent = best.discount_percent
                line.discount_rule = best.name
                line.final_amount = (fee.amount * (Decimal(100) - best.discount_percent) / Decimal(100)).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP)
            else:
                line.final_amount = fee.amount
            result.fees.append(line)
        for rule in discounts:  # remises que le candidat pourrait obtenir
            if not condition_holds(rule, profile):
                label = _discount_label(rule)
                if label not in result.possible_discounts:
                    result.possible_discounts.append(label)
        results.append(result)

    ordered = sorted(questions.values(), key=lambda q: (q.priority, list(PROFILE_FIELDS).index(q.field)))
    return Evaluation(ordered, results)


def describe_rule(rule: BusinessRule) -> str:
    """Phrase lisible pour le prompt du LLM."""
    scope = []
    if rule.program is not None:
        scope.append(rule.program.name)
    if rule.program_level is not None:
        scope.append(f"niveau {rule.program_level.value}")
    if rule.institution is not None:
        scope.append(rule.institution.code)
    where = f" [{', '.join(scope)}]" if scope else ""
    if rule.kind == RuleKind.required_info:
        return f"- à demander{where} : {_question_for(rule, rule.field)}"
    condition = f"{rule.field} {rule.operator} {rule.value}"
    if rule.kind == RuleKind.discount:
        target = f" sur les frais « {rule.fee_type} »" if rule.fee_type else ""
        return f"- remise{where} de {rule.discount_percent.normalize():f} %{target} si {condition}" + (
            f" ({rule.message})" if rule.message else "")
    return f"- condition d'accès{where} : {condition}" + (f" ({rule.message})" if rule.message else "")
