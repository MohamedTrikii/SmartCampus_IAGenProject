"""Pré-analyse des équivalences académiques (SA-71, SA-72).

Compare les matières suivies par le candidat au programme officiel de la formation visée
(contenus, compétences, crédits et volumes horaires disponibles), calcule un score par
matière et un taux indicatif global, et identifie les matières manquantes.

L'analyse est assistée par le LLM lorsqu'il répond au format JSON attendu, avec repli
déterministe et vérification systématique des identifiants et bornes (anti-hallucination).
Le résultat reste strictement indicatif : la décision appartient au responsable académique.
"""
import difflib
import json
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.db.models import Program, ProgramCourse
from app.db.models_workflow import EquivalenceCourse, EquivalenceRequest
from app.domain.rules import normalize
from app.llm.client import LLMClient, LLMUnavailable

EQUIVALENT_THRESHOLD = 70
PARTIAL_THRESHOLD = 40
MAX_ATTACHMENT_CONTEXT_CHARS = 3000

DISCLAIMER = (
    "Pré-analyse indicative générée à titre d'aide à la décision : "
    "la décision finale d'équivalence appartient exclusivement au responsable académique."
)

STOP_WORDS = {
    "de", "du", "des", "la", "le", "les", "un", "une", "et", "ou", "en", "au", "aux",
    "pour", "avec", "sur", "dans", "par", "the", "and", "of", "in", "to", "for",
}


class CurriculumMissingError(Exception):
    """La formation visée ne dispose d'aucune matière officielle permettant la comparaison."""


@dataclass
class TargetCourse:
    id: int | None
    code: str | None
    name: str
    semester: str | None
    description: str | None
    competencies: list[str]
    credits: Decimal | None
    hours: Decimal | None
    is_required: bool


@dataclass
class EquivalenceAnalysisResult:
    indicative_rate: Decimal
    course_matches: list[dict[str, Any]]
    missing_courses: list[dict[str, Any]]
    summary: str
    analysis_source: str  # "llm" | "regles"
    generated_by_model: str | None


def extract_target_courses(program: Program) -> list[TargetCourse]:
    """Récupère les matières officielles d'un programme (table `program_courses` ou repli description)."""
    if program.courses:
        return [
            TargetCourse(
                id=c.id,
                code=c.code,
                name=c.name,
                semester=c.semester,
                description=c.description,
                competencies=list(c.competencies or []),
                credits=c.credits,
                hours=c.hours,
                is_required=c.is_required,
            )
            for c in program.courses
        ]

    if program.description:
        match = re.search(r"Modules principaux\s*:\s*(.+)", program.description, re.IGNORECASE | re.DOTALL)
        if match:
            raw_modules = match.group(1).splitlines()[0]
            names = [part.strip(" .;") for part in raw_modules.split(";") if part.strip(" .;")]
            if names:
                return [
                    TargetCourse(
                        id=None,
                        code=None,
                        name=name[:200],
                        semester=None,
                        description=None,
                        competencies=[],
                        credits=None,
                        hours=None,
                        is_required=True,
                    )
                    for name in names
                ]

    raise CurriculumMissingError(
        "Le programme officiel de la formation visée ne contient aucune matière référencée."
    )


def _tokens(text: str) -> set[str]:
    cleaned = re.sub(r"[^a-z0-9]+", " ", normalize(text))
    return {tok for tok in cleaned.split() if len(tok) >= 2 and tok not in STOP_WORDS}


def _token_match_score(a: str, b: str) -> float:
    if a == b:
        return 1.0
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if len(shorter) >= 4 and longer.startswith(shorter):
        return 0.85
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    return ratio if ratio >= 0.80 else 0.0


def _text_similarity(a: str, b: str) -> float:
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return difflib.SequenceMatcher(None, na, nb).ratio()

    matched = sum(max((_token_match_score(tok_a, tok_b) for tok_b in tb), default=0.0) for tok_a in ta)
    matched = min(matched, float(len(ta)), float(len(tb)))
    if matched == 0.0:
        return 0.0
    precision = matched / len(ta)
    recall = matched / len(tb)
    return (2.0 * precision * recall) / (precision + recall)


def _ratio(candidate_val: Decimal | None, target_val: Decimal | None) -> float | None:
    if candidate_val is None or target_val is None or target_val <= 0:
        return None
    return round(float(candidate_val / target_val), 3)


def _adequacy_factor(credits_ratio: float | None, hours_ratio: float | None) -> float:
    factors = [min(r, 1.0) for r in (credits_ratio, hours_ratio) if r is not None]
    return sum(factors) / len(factors) if factors else 1.0


def _status_for_score(score: int, candidate_course_id: int | None) -> str:
    if candidate_course_id is None or score < PARTIAL_THRESHOLD:
        return "manquante"
    if score >= EQUIVALENT_THRESHOLD:
        return "equivalente"
    return "partielle"


def _format_decimal(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}"


def _deterministic_pair(candidate: EquivalenceCourse, target: TargetCourse) -> dict[str, Any]:
    name_sim = _text_similarity(candidate.name, target.name)
    cand_detail = " ".join(filter(None, [candidate.description, *(candidate.competencies or [])]))
    targ_detail = " ".join(filter(None, [target.description, *target.competencies]))
    if cand_detail and targ_detail:
        detail_sim = _text_similarity(cand_detail, targ_detail)
        semantic_sim = 0.55 * name_sim + 0.45 * detail_sim
    else:
        semantic_sim = name_sim

    content_score = max(0, min(100, round(semantic_sim * 100)))
    credits_ratio = _ratio(candidate.credits, target.credits)
    hours_ratio = _ratio(candidate.hours, target.hours)
    adequacy = _adequacy_factor(credits_ratio, hours_ratio)
    score = max(0, min(100, round(content_score * (0.7 + 0.3 * adequacy))))

    details = [f"similarité de contenu/intitulé {content_score} %"]
    if credits_ratio is not None:
        details.append(f"crédits {candidate.credits}/{target.credits}")
    if hours_ratio is not None:
        details.append(f"volume horaire {candidate.hours}h/{target.hours}h")

    missing_topics: list[str] = []
    if target.competencies:
        cand_tokens = _tokens(f"{candidate.name} {cand_detail}")
        for comp in target.competencies:
            comp_tokens = _tokens(comp)
            if comp_tokens and not (comp_tokens & cand_tokens):
                missing_topics.append(comp)

    return {
        "candidate_course_id": candidate.id,
        "score": score,
        "content_score": content_score,
        "credits_ratio": credits_ratio,
        "hours_ratio": hours_ratio,
        "justification": f"Correspondance avec « {candidate.name} » ({', '.join(details)}).",
        "missing_topics": missing_topics[:10],
    }


def _build_match_record(
    target: TargetCourse,
    candidate: EquivalenceCourse | None,
    score: int,
    content_score: int,
    justification: str,
    missing_topics: list[str],
) -> dict[str, Any]:
    credits_ratio = _ratio(candidate.credits, target.credits) if candidate else None
    hours_ratio = _ratio(candidate.hours, target.hours) if candidate else None
    status = _status_for_score(score, candidate.id if candidate else None)
    return {
        "target_course_id": target.id,
        "target_course_code": target.code,
        "target_course_name": target.name,
        "target_semester": target.semester,
        "target_credits": _format_decimal(target.credits),
        "target_hours": _format_decimal(target.hours),
        "target_is_required": target.is_required,
        "candidate_course_id": candidate.id if candidate else None,
        "candidate_course_name": candidate.name if candidate else None,
        "candidate_credits": _format_decimal(candidate.credits) if candidate else None,
        "candidate_hours": _format_decimal(candidate.hours) if candidate else None,
        "candidate_grade": _format_decimal(candidate.grade) if candidate else None,
        "candidate_max_grade": _format_decimal(candidate.max_grade) if candidate else None,
        "score": score,
        "content_score": content_score,
        "credits_ratio": credits_ratio,
        "hours_ratio": hours_ratio,
        "status": status,
        "justification": justification,
        "missing_topics": missing_topics,
    }


def _deterministic_match_for_target(
    target: TargetCourse, candidates: list[EquivalenceCourse]
) -> dict[str, Any]:
    if not candidates:
        return _build_match_record(
            target, None, 0, 0, "Aucune matière du candidat fournie.", list(target.competencies)
        )
    best_candidate: EquivalenceCourse | None = None
    best_pair: dict[str, Any] | None = None
    for candidate in candidates:
        pair = _deterministic_pair(candidate, target)
        if best_pair is None or pair["score"] > best_pair["score"]:
            best_pair = pair
            best_candidate = candidate

    assert best_pair is not None and best_candidate is not None
    if best_pair["score"] < PARTIAL_THRESHOLD:
        return _build_match_record(
            target,
            None,
            best_pair["score"],
            best_pair["content_score"],
            "Aucune matière suivie ne couvre suffisamment ce module.",
            list(target.competencies) or [target.name],
        )
    return _build_match_record(
        target,
        best_candidate,
        best_pair["score"],
        best_pair["content_score"],
        best_pair["justification"],
        best_pair["missing_topics"],
    )


def _serialize_target(index: int, t: TargetCourse) -> dict[str, Any]:
    return {
        "target_index": index,
        "code": t.code,
        "name": t.name,
        "semester": t.semester,
        "credits": _format_decimal(t.credits),
        "hours": _format_decimal(t.hours),
        "is_required": t.is_required,
        "description": t.description,
        "competencies": t.competencies,
    }


def _serialize_candidate(c: EquivalenceCourse) -> dict[str, Any]:
    return {
        "candidate_course_id": c.id,
        "name": c.name,
        "semester": c.semester,
        "grade": _format_decimal(c.grade),
        "max_grade": _format_decimal(c.max_grade),
        "credits": _format_decimal(c.credits),
        "hours": _format_decimal(c.hours),
        "competencies": list(c.competencies or []),
        "description": c.description,
    }


def _build_llm_messages(
    request: EquivalenceRequest, program: Program, targets: list[TargetCourse]
) -> list[dict[str, str]]:
    syllabus_excerpts = [
        f"[{a.original_name}] {a.extracted_text[:1000]}"
        for a in request.attachments
        if a.doc_type == "descriptif_matiere" and a.extracted_text
    ]
    payload = {
        "candidate_background": {
            "previous_institution": request.previous_institution,
            "previous_diploma": request.previous_diploma,
            "academic_path": request.academic_path,
        },
        "target_program": {
            "code": program.code,
            "name": program.name,
            "level": program.level.value,
            "specialization": program.specialization,
            "courses": [_serialize_target(i, t) for i, t in enumerate(targets)],
        },
        "candidate_courses": [_serialize_candidate(c) for c in request.courses],
        "syllabus_excerpts": "\n".join(syllabus_excerpts)[:MAX_ATTACHMENT_CONTEXT_CHARS] or None,
    }
    system = (
        "You are an academic equivalence pre-analysis assistant for engineering programs.\n"
        "Compare each official target program course against the candidate's completed courses based on "
        "available syllabus content/descriptions, competencies, credits, teaching hours, grades, and syllabus excerpts.\n"
        "Rules:\n"
        "- NEVER make an official acceptance or rejection decision; provide only an indicative pre-analysis for a human academic reviewer.\n"
        "- Only reference exact `target_index` and `candidate_course_id` values present in the input. "
        "Use `null` for `candidate_course_id` (with `score: 0`) when no candidate course covers the target course.\n"
        "- Score each target course from 0 to 100 (70-100: equivalent, 40-69: partial, 0-39: missing).\n"
        "- Write `justification`, `missing_topics`, and `summary` in clear French.\n"
        "- Output ONLY a valid JSON object matching this exact schema (no markdown or extra text):\n"
        '{"matches": [{"target_index": 0, "candidate_course_id": 12, "score": 85, '
        '"content_score": 88, "justification": "...", "missing_topics": ["..."]}], '
        '"summary": "Synthèse concise en français pour le responsable académique"}'
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def _parse_llm_json(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL).strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except ValueError:
        return None
    if not isinstance(parsed, dict) or not isinstance(parsed.get("matches"), list):
        return None
    return parsed


def _clamp_score(value: Any, default: int = 0) -> int:
    try:
        numeric = round(float(value))
    except (TypeError, ValueError):
        return default
    return max(0, min(100, numeric))


def _compute_indicative_rate(matches: list[dict[str, Any]], targets: list[TargetCourse]) -> Decimal:
    if not targets:
        return Decimal("0.00")
    selected = [
        (m, t) for m, t in zip(matches, targets) if t.is_required
    ] or list(zip(matches, targets))

    credits_vals = [float(t.credits) for _, t in selected if t.credits is not None and t.credits > 0]
    hours_vals = [float(t.hours) for _, t in selected if t.hours is not None and t.hours > 0]

    if credits_vals:
        default_weight = sum(credits_vals) / len(credits_vals)
        weights = [float(t.credits) if t.credits and t.credits > 0 else default_weight for _, t in selected]
    elif hours_vals:
        default_weight = sum(hours_vals) / len(hours_vals)
        weights = [float(t.hours) if t.hours and t.hours > 0 else default_weight for _, t in selected]
    else:
        weights = [1.0] * len(selected)

    total_weight = sum(weights)
    if total_weight <= 0:
        return Decimal("0.00")
    weighted = sum(m["score"] * w for (m, _), w in zip(selected, weights)) / total_weight
    return Decimal(str(weighted)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _missing_courses_from_matches(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    missing = []
    for m in matches:
        if m["status"] == "manquante":
            missing.append(
                {
                    "target_course_id": m["target_course_id"],
                    "target_course_code": m["target_course_code"],
                    "target_course_name": m["target_course_name"],
                    "target_semester": m["target_semester"],
                    "target_credits": m["target_credits"],
                    "target_hours": m["target_hours"],
                    "score": m["score"],
                    "reason": m["justification"],
                    "missing_topics": m["missing_topics"],
                }
            )
    return missing


def _build_summary(
    program: Program,
    indicative_rate: Decimal,
    matches: list[dict[str, Any]],
    missing_courses: list[dict[str, Any]],
    analysis_source: str,
) -> str:
    eq_count = sum(1 for m in matches if m["status"] == "equivalente")
    partial_count = sum(1 for m in matches if m["status"] == "partielle")
    mode = "assistée par LLM" if analysis_source == "llm" else "par correspondance de règles"
    return (
        f"Pré-analyse {mode} pour {program.code} ({program.name}) : "
        f"taux indicatif de {indicative_rate} % "
        f"({eq_count} matière(s) équivalente(s), {partial_count} partielle(s), "
        f"{len(missing_courses)} manquante(s) sur {len(matches)})."
    )


def analyze_equivalence(
    request: EquivalenceRequest,
    program: Program,
    llm: LLMClient | None = None,
) -> EquivalenceAnalysisResult:
    """Compare les matières du dossier au programme officiel de la formation visée."""
    targets = extract_target_courses(program)
    candidates_by_id = {c.id: c for c in request.courses}

    llm_data: dict[str, Any] | None = None
    model_name: str | None = None
    if llm is not None:
        try:
            result = llm.chat(_build_llm_messages(request, program, targets))
            model_name = result.model
            llm_data = _parse_llm_json(result.content)
        except LLMUnavailable:
            llm_data = None

    matches_by_index: dict[int, dict[str, Any]] = {}
    if llm_data is not None:
        for item in llm_data["matches"]:
            if not isinstance(item, dict):
                continue
            idx = item.get("target_index")
            if not isinstance(idx, int) or not (0 <= idx < len(targets)) or idx in matches_by_index:
                continue
            raw_cid = item.get("candidate_course_id")
            candidate = candidates_by_id.get(raw_cid) if isinstance(raw_cid, int) else None
            score = _clamp_score(item.get("score")) if candidate is not None else 0
            content_score = _clamp_score(item.get("content_score"), default=score) if candidate is not None else 0
            justification = str(item.get("justification") or "").strip()[:1000]
            if not justification:
                justification = (
                    f"Correspondance proposée avec « {candidate.name} »."
                    if candidate is not None
                    else "Matière non couverte dans le dossier fourni."
                )
            raw_topics = item.get("missing_topics")
            missing_topics = (
                [str(t).strip()[:200] for t in raw_topics if str(t).strip()][:10]
                if isinstance(raw_topics, list)
                else []
            )
            matches_by_index[idx] = _build_match_record(
                targets[idx], candidate, score, content_score, justification, missing_topics
            )

    analysis_source = "llm" if llm_data is not None and matches_by_index else "regles"
    matches = [
        matches_by_index[i] if i in matches_by_index else _deterministic_match_for_target(t, list(request.courses))
        for i, t in enumerate(targets)
    ]

    indicative_rate = _compute_indicative_rate(matches, targets)
    missing_courses = _missing_courses_from_matches(matches)
    llm_summary = str(llm_data.get("summary") or "").strip()[:2000] if llm_data else ""
    summary = llm_summary or _build_summary(program, indicative_rate, matches, missing_courses, analysis_source)

    return EquivalenceAnalysisResult(
        indicative_rate=indicative_rate,
        course_matches=matches,
        missing_courses=missing_courses,
        summary=summary,
        analysis_source=analysis_source,
        generated_by_model=model_name if analysis_source == "llm" else None,
    )
