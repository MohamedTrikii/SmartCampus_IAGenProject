"""Parcours d'orientation personnalisée (SA-66) : profil retenu au fil de la conversation + règles des responsables.

L'outil `evaluate_orientation` :
  1. fusionne ce que le candidat vient de dire avec le profil déjà retenu dans `conversations.memory["profile"]`
     (le candidat n'a pas à tout répéter) ;
  2. applique les règles publiées par les responsables (SA-83, app/domain/rules.py) ;
  3. renvoie les questions encore à poser (une à la fois), l'éligibilité par formation, les frais officiels après
     remise et l'avertissement « pré-orientation ».
Aucune décision d'admission : le résultat est indicatif, la décision reste humaine.
Le profil ne contient que des informations scolaires (section, moyenne, intérêts…), aucune donnée d'identité.
"""
from pydantic import Field

from app.agent.registry import REGISTRY, ToolContext
from app.api.routes_rules import ProfileIn, active_rules, programs_to_evaluate
from app.db.models import ProgramLevel
from app.domain.rules import evaluate

PROFILE_KEY = "profile"


class OrientationParams(ProfileIn):
    program_codes: list[str] | None = Field(default=None, max_length=10,
                                            description="Formations précises à évaluer (codes de search_programs)")
    institution: str | None = Field(default=None, description="Limiter à un établissement : IIT, ISB…")
    level: ProgramLevel | None = Field(default=None, description="Limiter à un niveau : licence, prepa, ingenieur…")


def remembered_profile(context: ToolContext) -> dict:
    memory = context.conversation.memory if context.conversation is not None else None
    return dict((memory or {}).get(PROFILE_KEY) or {})


def remember(context: ToolContext, given: dict) -> dict:
    """Profil fusionné (le nouveau l'emporte) ; enregistré dans la conversation si elle existe."""
    profile = {**remembered_profile(context), **given}
    if context.conversation is not None and given:
        # nouvel objet : SQLAlchemy ne détecte pas la modification d'un dict JSON en place
        context.conversation.memory = {**(context.conversation.memory or {}), PROFILE_KEY: profile}
    return profile


@REGISTRY.tool(
    "evaluate_orientation",
    "Évalue l'orientation du candidat selon les règles officielles des responsables. Passe ce que le candidat a dit "
    "(section du bac, moyenne, note de maths, intérêts, mode de paiement…) : le profil déjà connu est complété "
    "automatiquement. Renvoie les questions à poser s'il manque des informations, puis les formations éligibles ou "
    "non (avec la raison) et les frais après remise. À utiliser avant de proposer une formation.",
    params=OrientationParams,
)
def evaluate_orientation(context: ToolContext, params: OrientationParams) -> dict:
    given = params.model_dump(include=set(ProfileIn.model_fields), exclude_none=True)
    if not given.get("interests"):
        given.pop("interests", None)  # liste vide = rien de nouveau
    profile = remember(context, given)

    programs, missing = programs_to_evaluate(context.db, params.program_codes, params.institution, params.level)
    result = evaluate(active_rules(context.db), {**ProfileIn().model_dump(), **profile}, programs)

    formations = []
    unknown = False  # au moins une formation sans condition d'accès saisie par un responsable
    for p in result.programs:
        statut = p.status if p.has_conditions else "conditions_non_renseignees"
        unknown = unknown or not p.has_conditions
        line = {"code": p.code, "nom": p.name, "etablissement": p.institution, "statut": statut}
        if p.conditions and not p.reasons:
            line["conditions_publiees"] = p.conditions
        if p.reasons:
            line["raisons"] = p.reasons
        if p.missing_fields:
            line["infos_manquantes"] = p.missing_fields
        fees = [{"type": f.fee_type, "montant": f"{f.amount.normalize():f}",
                 **({"remise_pourcent": f"{f.discount_percent.normalize():f}",
                     "montant_apres_remise": f"{f.final_amount.normalize():f}"} if f.discount_percent else {}),
                 "devise": f.currency} for f in p.fees]
        if fees:
            line["frais_officiels_indicatifs"] = fees
        if p.possible_discounts:
            line["remises_possibles"] = p.possible_discounts
        formations.append(line)

    response = {
        "profil_connu": profile,
        "questions_a_poser": [q.question for q in result.questions],
        "formations": formations,
        "avertissement": result.disclaimer,
    }
    if result.questions:
        response["consigne"] = ("Il manque des informations : pose d'abord la première question au candidat, "
                                "sans proposer de formation.")
    elif unknown:
        response["consigne"] = ("Statut conditions_non_renseignees : les conditions d'accès ne sont pas connues. Ne dis "
                                "jamais au candidat qu'il est accepté ou éligible : il doit les vérifier auprès de "
                                "l'établissement.")
    if missing:
        response["codes_introuvables"] = missing
    return response
