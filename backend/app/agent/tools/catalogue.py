"""Outils de consultation du catalogue : établissements (SA-67), formations et frais (SA-65).

Les réponses sont courtes (le petit modèle a peu de contexte) et ne contiennent que ce qui est enregistré : formations
synchronisées depuis les sites officiels, frais marqués officiels. Rien n'est complété ni estimé.
"""
import difflib

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.agent.registry import REGISTRY, NoParams, ToolContext
from app.api.schemas import InstitutionOut
from app.db.models import Institution, Program, ProgramLevel
from app.domain.rules import normalize

MAX_RESULTS = 10
DESCRIPTION_CHARS = 600
FEES_NOTE = "Frais indicatifs publiés par l'établissement : à confirmer auprès du service des admissions."
NO_FEES_NOTE = ("Aucun frais officiel enregistré pour cette formation : ne donne aucun montant, oriente vers le "
                "service des admissions.")


@REGISTRY.tool(
    "list_institutions",
    "Liste les établissements couverts par SmartCampus (code, nom, ville). À utiliser quand le candidat demande "
    "quels établissements ou écoles existent.",
)
def list_institutions(context: ToolContext, _: NoParams) -> list[InstitutionOut]:
    institutions = context.db.scalars(select(Institution).order_by(Institution.code)).all()
    return [InstitutionOut.model_validate(i) for i in institutions]


class SearchProgramsParams(BaseModel):
    institution: str | None = Field(default=None, description="Code de l'établissement : IIT, ISB, ISA, 2I2S, NAU")
    level: ProgramLevel | None = Field(default=None, description="Niveau : licence, prepa, ingenieur, master, autre")
    keyword: str | None = Field(default=None, max_length=60,
                                description="Domaine ou métier recherché, ex. informatique, génie civil, gestion")


def _matches(program: Program, keyword: str) -> bool:
    text = " ".join(filter(None, [program.name, program.specialization, program.description,
                                  *program.career_outcomes]))
    return all(word in normalize(text) for word in normalize(keyword).split())


@REGISTRY.tool(
    "search_programs",
    "Cherche les formations disponibles, filtrées par établissement, niveau et/ou mot-clé (domaine, métier). "
    "Renvoie au plus 10 formations avec leur code. Utilise ensuite get_program pour les détails.",
    params=SearchProgramsParams,
)
def search_programs(context: ToolContext, params: SearchProgramsParams) -> dict:
    query = (select(Program).join(Institution).where(Program.is_active.is_(True))
             .options(selectinload(Program.institution)).order_by(Program.code))
    if params.institution:
        query = query.where(Institution.code == params.institution.strip().upper())
    if params.level:
        query = query.where(Program.level == params.level)
    programs = context.db.scalars(query).all()
    if params.keyword:
        programs = [p for p in programs if _matches(p, params.keyword)]
    results = [
        {"code": p.code, "nom": p.name, "niveau": p.level.value, "etablissement": p.institution.code,
         **({"specialite": p.specialization} if p.specialization else {}),
         **({"duree_annees": p.duration_years} if p.duration_years else {})}
        for p in programs[:MAX_RESULTS]
    ]
    response: dict = {"nombre": len(programs), "formations": results}
    if len(programs) > MAX_RESULTS:
        response["remarque"] = f"{len(programs)} formations : précise l'établissement, le niveau ou le domaine."
    if not programs:
        response["remarque"] = "Aucune formation ne correspond : propose d'élargir la recherche."
    return response


class GetProgramParams(BaseModel):
    code: str = Field(min_length=2, max_length=40, description="Code de la formation, ex. IIT-PREPA")


@REGISTRY.tool(
    "get_program",
    "Donne le détail d'une formation à partir de son code (obtenu avec search_programs) : description, durée, "
    "conditions d'accès, débouchés, passerelles, frais officiels et source.",
    params=GetProgramParams,
)
def get_program(context: ToolContext, params: GetProgramParams) -> dict:
    code = params.code.strip().upper()
    program = context.db.scalar(
        select(Program).where(Program.code == code, Program.is_active.is_(True))
        .options(selectinload(Program.institution), selectinload(Program.requirements), selectinload(Program.fees))
    )
    if program is None:
        codes = context.db.scalars(select(Program.code).where(Program.is_active.is_(True))).all()
        return {"erreur": f"Formation {code} introuvable",
                "codes_proches": difflib.get_close_matches(code, codes, n=3, cutoff=0.5)}

    description = program.description or ""
    if len(description) > DESCRIPTION_CHARS:
        description = description[:DESCRIPTION_CHARS].rsplit(" ", 1)[0] + "…"
    fees = [{"type": f.fee_type, "annee": f.academic_year, "montant": f"{f.amount.normalize():f}", "devise": f.currency}
            for f in program.fees if f.is_official]  # les valeurs de test (is_official = false) ne sortent jamais
    detail = {
        "code": program.code, "nom": program.name, "niveau": program.level.value,
        "etablissement": {"code": program.institution.code, "nom": program.institution.name},
        "specialite": program.specialization, "duree_annees": program.duration_years, "langue": program.language,
        "description": description or None, "debouches": program.career_outcomes, "passerelles": program.bridges,
        "conditions_acces": [
            {k: v for k, v in {
                "sections_bac": r.bac_sections or None,
                "moyenne_min": f"{r.min_average.normalize():f}" if r.min_average is not None else None,
                "diplome_requis": r.required_diploma, "remarque": r.notes,
            }.items() if v}
            for r in program.requirements
        ],
        "frais": fees, "frais_remarque": FEES_NOTE if fees else NO_FEES_NOTE,
        "source": program.source_url,
    }
    return {k: v for k, v in detail.items() if v not in (None, [], "")}
