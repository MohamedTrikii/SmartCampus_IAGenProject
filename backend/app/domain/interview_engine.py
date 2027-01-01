"""Moteur d'entretien interactif et d'évaluation par compétences (SA-79, SA-80).

- Sélectionne les questions de la banque officielle (SA-78) ou génère des questions complémentaires ;
- Gère le déroulé question par question, les relances sur réponses courtes et la progression ;
- Évalue les réponses selon la grille de critères et signale les réponses impossibles à évaluer de façon fiable ;
- Produit un rapport pour l'enseignant sans jamais prendre de décision officielle.
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.db.models import Program
from app.db.models_workflow import (
    InterviewSession,
    InterviewSessionStatus,
    QuestionBankQuestion,
    QuestionDifficulty,
    QuestionDimension,
    QuestionType,
)
from app.domain.equivalence_analysis import _text_similarity
from app.domain.rules import normalize
from app.llm.client import LLMClient, LLMUnavailable

DEFAULT_NUM_QUESTIONS = 5
MAX_NUM_QUESTIONS = 10
FOLLOW_UP_MIN_CHARS = 25
FOLLOW_UP_MIN_WORDS = 5

NON_ANSWER_PHRASES = {
    "je ne sais pas",
    "ne sais pas",
    "jsp",
    "aucune idee",
    "pas d idee",
    "rien",
    "passer",
    "skip",
}
TRIVIAL_OPEN_WORDS = {"oui", "non", "ok", "okay", "daccord", "merci", "rien", "bof", "peut etre"}
DIFFICULTY_ORDER = {
    QuestionDifficulty.facile: 0,
    QuestionDifficulty.moyenne: 1,
    QuestionDifficulty.difficile: 2,
}
DIMENSION_ORDER = [
    QuestionDimension.connaissances,
    QuestionDimension.motivation,
    QuestionDimension.accompagnement,
]

DISCLAIMER = (
    "Rapport indicatif généré pour l'enseignant : l'IA ne prend aucune décision "
    "d'admission, d'acceptation ou de refus."
)


@dataclass
class GeneratedReportData:
    total_score: Decimal
    max_score: Decimal
    percentage: Decimal
    level_assessment: str
    question_evaluations: list[dict[str, Any]]
    unreliable_count: int
    strengths: list[str]
    difficulties: list[str]
    summary_for_teacher: str
    evaluation_source: str  # "llm_et_grille" | "grille"
    generated_by_model: str | None
    disclaimer: str = DISCLAIMER


def _dec(value: Decimal | int | float | str) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _dec_str(value: Decimal | int | float | str) -> str:
    return f"{_dec(value)}"


def _serialize_bank_question(index: int, q: QuestionBankQuestion) -> dict[str, Any]:
    refs = sorted(q.reference_answers, key=lambda r: r.position)
    crits = sorted(q.criteria, key=lambda c: c.position)
    return {
        "index": index,
        "source": "bank",
        "question_bank_id": q.id,
        "dimension": q.dimension.value,
        "question_type": q.question_type.value,
        "difficulty": q.difficulty.value,
        "prompt": q.prompt,
        "options": list(q.options or []),
        "max_score": _dec_str(q.max_score),
        "reference_answers": [{"answer_text": r.answer_text, "is_correct": r.is_correct} for r in refs],
        "criteria": [
            {
                "name": c.name,
                "description": c.description,
                "max_points": _dec_str(c.max_points),
                "position": c.position,
            }
            for c in crits
        ],
        "follow_up_count": 0,
        "follow_up_prompt": None,
    }


def _fallback_generated_question(index: int, program: Program, dimension: QuestionDimension) -> dict[str, Any]:
    templates = {
        QuestionDimension.connaissances: (
            f"Quels concepts ou compétences clés associez-vous à la formation « {program.name} » ?",
            "Maîtrise des notions fondamentales liées au domaine de la formation.",
            "Concepts fondamentaux",
            "Identifie des notions ou compétences pertinentes pour la filière.",
        ),
        QuestionDimension.motivation: (
            f"Pourquoi souhaitez-vous intégrer « {program.name} » et quel est votre projet professionnel ?",
            "Projet cohérent avec les débouchés de la formation et motivation argumentée.",
            "Cohérence du projet",
            "Relie son parcours et ses objectifs professionnels à la formation.",
        ),
        QuestionDimension.accompagnement: (
            f"Quelles difficultés anticipez-vous dans « {program.name} » et quel accompagnement vous serait utile ?",
            "Lucidité sur les points à renforcer et identification de besoins d'accompagnement.",
            "Analyse des besoins",
            "Identifie ses points à améliorer et formule des besoins réalistes.",
        ),
    }
    prompt, ref_text, crit_name, crit_desc = templates[dimension]
    return {
        "index": index,
        "source": "generated",
        "question_bank_id": None,
        "dimension": dimension.value,
        "question_type": QuestionType.ouverte.value,
        "difficulty": QuestionDifficulty.moyenne.value,
        "prompt": prompt,
        "options": [],
        "max_score": "10.00",
        "reference_answers": [{"answer_text": ref_text, "is_correct": True}],
        "criteria": [
            {"name": crit_name, "description": crit_desc, "max_points": "6.00", "position": 0},
            {
                "name": "Clarté et argumentation",
                "description": "Structure sa réponse avec des exemples précis.",
                "max_points": "4.00",
                "position": 1,
            },
        ],
        "follow_up_count": 0,
        "follow_up_prompt": None,
    }


def _parse_json_object(raw: str) -> dict[str, Any] | None:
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
    return parsed if isinstance(parsed, dict) else None


def _generate_questions_with_llm(
    program: Program,
    missing_dimensions: list[QuestionDimension],
    llm: LLMClient | None,
) -> tuple[list[dict[str, Any]], str | None]:
    if llm is None or not missing_dimensions:
        return [], None
    system = (
        "You are an academic interview designer for university admissions.\n"
        "Generate concise open-ended interview questions in French tailored to the target program and requested dimensions.\n"
        "Output ONLY a valid JSON object matching:\n"
        '{"questions": [{"dimension": "connaissances|motivation|accompagnement", '
        '"difficulty": "facile|moyenne|difficile", "prompt": "...", "reference_answer": "...", '
        '"criteria": [{"name": "...", "description": "...", "max_points": 5.0}]}]}\n'
        "For each question, `criteria` must have 1 to 3 items whose `max_points` sum to 10.0."
    )
    user_payload = {
        "program": {
            "code": program.code,
            "name": program.name,
            "level": program.level.value,
            "specialization": program.specialization,
            "description": (program.description or "")[:1000],
        },
        "dimensions_needed": [d.value for d in missing_dimensions],
        "count": len(missing_dimensions),
    }
    try:
        result = llm.chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ]
        )
    except LLMUnavailable:
        return [], None

    data = _parse_json_object(result.content)
    if not data or not isinstance(data.get("questions"), list):
        return [], None

    valid: list[dict[str, Any]] = []
    allowed_dims = {d.value for d in QuestionDimension}
    allowed_diffs = {d.value for d in QuestionDifficulty}
    for raw_q in data["questions"]:
        if not isinstance(raw_q, dict):
            continue
        prompt = str(raw_q.get("prompt") or "").strip()
        if len(prompt) < 10:
            continue
        dim = str(raw_q.get("dimension") or "").strip()
        if dim not in allowed_dims:
            dim = missing_dimensions[min(len(valid), len(missing_dimensions) - 1)].value
        diff = str(raw_q.get("difficulty") or "moyenne").strip()
        if diff not in allowed_diffs:
            diff = QuestionDifficulty.moyenne.value

        raw_crits = raw_q.get("criteria")
        crits: list[dict[str, Any]] = []
        total_pts = Decimal("0.00")
        if isinstance(raw_crits, list):
            for pos, c in enumerate(raw_crits[:4]):
                if not isinstance(c, dict):
                    continue
                cname = str(c.get("name") or "").strip()
                cdesc = str(c.get("description") or "").strip()
                try:
                    pts = _dec(c.get("max_points"))
                except Exception:
                    continue
                if cname and cdesc and pts > 0:
                    crits.append(
                        {"name": cname[:150], "description": cdesc[:500], "max_points": _dec_str(pts), "position": pos}
                    )
                    total_pts += pts
        if not crits or total_pts <= 0:
            crits = [
                {
                    "name": "Pertinence et précision",
                    "description": "Réponse structurée et adaptée au programme visé.",
                    "max_points": "10.00",
                    "position": 0,
                }
            ]
            total_pts = Decimal("10.00")

        ref = str(raw_q.get("reference_answer") or "").strip()
        valid.append(
            {
                "index": 0,
                "source": "generated",
                "question_bank_id": None,
                "dimension": dim,
                "question_type": QuestionType.ouverte.value,
                "difficulty": diff,
                "prompt": prompt[:2000],
                "options": [],
                "max_score": _dec_str(total_pts),
                "reference_answers": [{"answer_text": ref, "is_correct": True}] if ref else [],
                "criteria": crits,
                "follow_up_count": 0,
                "follow_up_prompt": None,
            }
        )
        if len(valid) >= len(missing_dimensions):
            break
    return valid, (result.model if valid else None)


def build_interview_questions(
    program: Program,
    bank_questions: list[QuestionBankQuestion],
    num_questions: int = DEFAULT_NUM_QUESTIONS,
    llm: LLMClient | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """Sélectionne les questions de la banque et génère des compléments si besoin."""
    target_count = max(1, min(num_questions, MAX_NUM_QUESTIONS))
    active = [q for q in bank_questions if q.is_active]
    buckets: dict[QuestionDimension, list[QuestionBankQuestion]] = {d: [] for d in DIMENSION_ORDER}
    for q in sorted(active, key=lambda item: (DIFFICULTY_ORDER[item.difficulty], item.id)):
        buckets[q.dimension].append(q)

    chosen: list[QuestionBankQuestion] = []
    while len(chosen) < target_count and any(buckets.values()):
        for dim in DIMENSION_ORDER:
            if len(chosen) >= target_count:
                break
            if buckets[dim]:
                chosen.append(buckets[dim].pop(0))

    questions = [_serialize_bank_question(idx, q) for idx, q in enumerate(chosen)]
    model_used: str | None = None

    if len(questions) < target_count:
        present_dims = {q["dimension"] for q in questions}
        needed_dims: list[QuestionDimension] = [
            d for d in DIMENSION_ORDER if d.value not in present_dims
        ]
        while len(needed_dims) < (target_count - len(questions)):
            needed_dims.append(DIMENSION_ORDER[len(needed_dims) % len(DIMENSION_ORDER)])
        needed_dims = needed_dims[: target_count - len(questions)]

        generated, model_used = _generate_questions_with_llm(program, needed_dims, llm)
        for offset, dim in enumerate(needed_dims):
            idx = len(questions)
            if offset < len(generated):
                item = {**generated[offset], "index": idx}
            else:
                item = _fallback_generated_question(idx, program, dim)
            questions.append(item)

    return questions, model_used


def public_question_view(question: dict[str, Any]) -> dict[str, Any]:
    """Vue envoyée au candidat / à l'agent (jamais les réponses de référence)."""
    return {
        "index": question["index"],
        "dimension": question["dimension"],
        "question_type": question["question_type"],
        "difficulty": question["difficulty"],
        "prompt": question["prompt"],
        "options": question.get("options") or [],
        "max_score": question["max_score"],
        "follow_up_count": question.get("follow_up_count", 0),
        "follow_up_prompt": question.get("follow_up_prompt"),
    }


def _needs_follow_up(question: dict[str, Any], answer: str) -> bool:
    if question.get("question_type") != QuestionType.ouverte.value:
        return False
    if question.get("follow_up_count", 0) > 0:
        return False
    norm = normalize(answer)
    if not norm or norm in NON_ANSWER_PHRASES:
        return False
    words = [w for w in re.split(r"\W+", norm) if w]
    if not any(any(c.isalpha() for c in w) and len(w) >= 2 for w in words):
        return False
    return len(answer.strip()) < FOLLOW_UP_MIN_CHARS or len(words) < FOLLOW_UP_MIN_WORDS


def _build_follow_up_prompt(question: dict[str, Any], answer: str, llm: LLMClient | None) -> str:
    criteria_names = [c["name"] for c in question.get("criteria") or [] if c.get("name")]
    if llm is not None:
        system = (
            "You are conducting a brief academic admission interview in French. "
            "The candidate gave a short answer. Ask ONE concise, polite follow-up question in French "
            "to clarify or expand on their answer without revealing any reference answer."
        )
        try:
            res = llm.chat(
                [
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": json.dumps(
                            {"question": question["prompt"], "answer": answer, "criteria": criteria_names},
                            ensure_ascii=False,
                        ),
                    },
                ]
            )
            content = res.content.strip()
            if content and not content.startswith("[fake-llm]"):
                return content[:500]
        except LLMUnavailable:
            pass
    if criteria_names:
        return f"Pouvez-vous développer votre réponse en précisant notamment : {', '.join(criteria_names[:3])} ?"
    return "Pouvez-vous préciser et développer votre réponse avec un exemple concret ?"


def process_answer(
    session: InterviewSession,
    answer_text: str,
    llm: LLMClient | None = None,
    *,
    allow_follow_up: bool = True,
) -> dict[str, Any]:
    """Enregistre la réponse du candidat, déclenche une relance si utile ou avance à la question suivante."""
    if session.status != InterviewSessionStatus.en_cours:
        raise ValueError("L'entretien n'est plus en cours")
    if session.current_index >= len(session.questions):
        raise ValueError("Toutes les questions ont déjà reçu une réponse")

    cleaned = answer_text.strip()
    idx = session.current_index
    questions = [dict(q) for q in session.questions]
    answers = [dict(a) for a in session.answers]
    current_q = questions[idx]
    now_iso = datetime.now(timezone.utc).isoformat()

    existing = next((a for a in answers if a["question_index"] == idx), None)
    if allow_follow_up and existing is None and _needs_follow_up(current_q, cleaned):
        follow_up = _build_follow_up_prompt(current_q, cleaned, llm)
        current_q["follow_up_count"] = 1
        current_q["follow_up_prompt"] = follow_up
        answers.append(
            {
                "question_index": idx,
                "answer_text": cleaned,
                "follow_up_answer": None,
                "answered_at": now_iso,
            }
        )
        session.questions = questions
        session.answers = answers
        return {
            "action": "follow_up",
            "question_index": idx,
            "follow_up_prompt": follow_up,
            "answered_count": idx,
            "total_questions": len(questions),
        }

    if existing is not None:
        existing["follow_up_answer"] = cleaned
        existing["answered_at"] = now_iso
    else:
        answers.append(
            {
                "question_index": idx,
                "answer_text": cleaned,
                "follow_up_answer": None,
                "answered_at": now_iso,
            }
        )

    session.questions = questions
    session.answers = answers
    session.current_index = idx + 1

    if session.current_index < len(questions):
        return {
            "action": "next_question",
            "question_index": session.current_index,
            "next_question": public_question_view(questions[session.current_index]),
            "answered_count": session.current_index,
            "total_questions": len(questions),
        }

    session.status = InterviewSessionStatus.termine
    session.completed_at = datetime.now(timezone.utc)
    return {
        "action": "completed",
        "answered_count": len(questions),
        "total_questions": len(questions),
    }


def _is_unreliable_open_text(answer: str) -> str | None:
    stripped = answer.strip()
    if not stripped:
        return "Réponse vide ou absente."
    norm = normalize(stripped)
    if norm in NON_ANSWER_PHRASES:
        return None  # le candidat indique explicitement ne pas savoir : évalué à 0, pas d'ambiguïté
    words = [w for w in re.split(r"\W+", norm) if w]
    alpha_words = [w for w in words if any(c.isalpha() for c in w) and len(w) >= 2]
    if not alpha_words:
        return "Réponse inexploitable (aucun mot lisible)."
    if len(alpha_words) == 1 and alpha_words[0] in TRIVIAL_OPEN_WORDS:
        return "Réponse trop vague ou laconique pour une évaluation fiable selon la grille."
    if all(len(set(w)) == 1 and len(w) >= 3 for w in alpha_words):
        return "Réponse incohérente (répétition de caractères)."
    return None


def _match_option_token(token: str, options: list[str]) -> str | None:
    norm_tok = normalize(token)
    if not norm_tok:
        return None
    for opt in options:
        if normalize(opt) == norm_tok:
            return opt
    if norm_tok.isdigit():
        idx = int(norm_tok) - 1
        if 0 <= idx < len(options):
            return options[idx]
    if len(norm_tok) == 1 and "a" <= norm_tok <= "z":
        idx = ord(norm_tok) - ord("a")
        if 0 <= idx < len(options):
            return options[idx]
    matched = [opt for opt in options if norm_tok in normalize(opt) and len(norm_tok) >= 3]
    return matched[0] if len(matched) == 1 else None


def _evaluate_choice_question(q: dict[str, Any], combined_answer: str) -> dict[str, Any]:
    max_score = _dec(q["max_score"])
    options = list(q.get("options") or [])
    refs = list(q.get("reference_answers") or [])
    correct_norm = {normalize(r["answer_text"]) for r in refs if r.get("is_correct")}
    q_type = q["question_type"]

    if not combined_answer.strip():
        return {
            "score": None,
            "criteria_scores": [],
            "unreliable": True,
            "unreliable_reason": "Réponse vide ou absente.",
            "feedback": "Aucune réponse fournie pour cette question.",
        }

    if normalize(combined_answer) in NON_ANSWER_PHRASES:
        return {
            "score": _dec(0),
            "criteria_scores": [],
            "unreliable": False,
            "unreliable_reason": None,
            "feedback": "Le candidat a indiqué ne pas connaître la réponse.",
        }

    if q_type == QuestionType.choix_unique.value:
        matched = _match_option_token(combined_answer, options)
        if matched is None:
            # Vérifie si plusieurs options sont citées ou texte ambigu
            hits = [opt for opt in options if normalize(opt) in normalize(combined_answer)]
            if len(hits) == 1:
                matched = hits[0]
            else:
                return {
                    "score": None,
                    "criteria_scores": [],
                    "unreliable": True,
                    "unreliable_reason": "Réponse ambiguë ne correspondant pas à une option unique.",
                    "feedback": "Impossible d'associer la réponse à un choix unique de façon fiable.",
                }
        is_right = normalize(matched) in correct_norm
        score = max_score if is_right else _dec(0)
        feedback = (
            f"Bonne réponse (« {matched} »)."
            if is_right
            else f"Réponse incorrecte (« {matched} »)."
        )
        return {
            "score": score,
            "criteria_scores": [],
            "unreliable": False,
            "unreliable_reason": None,
            "feedback": feedback,
        }

    # choix_multiple
    parts = [p.strip() for p in re.split(r"[,;\n]+|\s+et\s+", combined_answer) if p.strip()]
    selected: list[str] = []
    for part in parts:
        matched = _match_option_token(part, options)
        if matched and matched not in selected:
            selected.append(matched)
    if not selected:
        return {
            "score": None,
            "criteria_scores": [],
            "unreliable": True,
            "unreliable_reason": "Aucune option reconnue dans la réponse à choix multiple.",
            "feedback": "Impossible d'identifier les options choisies de façon fiable.",
        }
    selected_norm = {normalize(s) for s in selected}
    right_count = len(selected_norm & correct_norm)
    wrong_count = len(selected_norm - correct_norm)
    ratio = Decimal(max(0, right_count - wrong_count)) / Decimal(max(1, len(correct_norm)))
    score = (max_score * ratio).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "score": score,
        "criteria_scores": [],
        "unreliable": False,
        "unreliable_reason": None,
        "feedback": f"Options retenues : {', '.join(selected)} ({right_count}/{len(correct_norm)} correcte(s)).",
    }


def _evaluate_open_with_llm(
    q: dict[str, Any], combined_answer: str, llm: LLMClient | None
) -> dict[str, Any] | None:
    if llm is None:
        return None
    criteria = list(q.get("criteria") or [])
    system = (
        "You are grading a candidate's open-ended admission interview answer strictly against the provided criteria.\n"
        "Rules:\n"
        "- NEVER make an admission or rejection decision.\n"
        "- If the answer is off-topic, incoherent, contradictory, or impossible to evaluate reliably against the criteria, "
        'set `"unreliable": true`, provide `"unreliable_reason"` in French, and set `awarded_points` to 0.\n'
        "- Otherwise set `\"unreliable\": false` and award points for each criterion strictly between 0 and `max_points`.\n"
        "- Write `comment` and `feedback` in concise French.\n"
        "- Output ONLY valid JSON:\n"
        '{"unreliable": false, "unreliable_reason": null, '
        '"criteria_scores": [{"name": "...", "awarded_points": 3.5, "comment": "..."}], '
        '"feedback": "..."}'
    )
    payload = {
        "question": q["prompt"],
        "dimension": q["dimension"],
        "reference_answers": [r["answer_text"] for r in q.get("reference_answers") or []],
        "criteria": criteria,
        "candidate_answer": combined_answer,
    }
    try:
        res = llm.chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ]
        )
    except LLMUnavailable:
        return None

    parsed = _parse_json_object(res.content)
    if not parsed:
        return None

    if parsed.get("unreliable") is True:
        reason = str(parsed.get("unreliable_reason") or "").strip() or (
            "Réponse signalée comme impossible à évaluer de façon fiable."
        )
        return {
            "score": None,
            "criteria_scores": [],
            "unreliable": True,
            "unreliable_reason": reason[:500],
            "feedback": str(parsed.get("feedback") or reason)[:500],
            "model": res.model,
        }

    raw_scores = parsed.get("criteria_scores")
    if not isinstance(raw_scores, list) or not criteria:
        return None

    by_name = {normalize(str(item.get("name") or "")): item for item in raw_scores if isinstance(item, dict)}
    criteria_scores: list[dict[str, Any]] = []
    total = Decimal("0.00")
    for idx, crit in enumerate(criteria):
        max_pts = _dec(crit["max_points"])
        item = by_name.get(normalize(crit["name"]))
        if item is None and idx < len(raw_scores) and isinstance(raw_scores[idx], dict):
            item = raw_scores[idx]
        try:
            awarded = _dec(item.get("awarded_points", 0)) if item else Decimal("0.00")
        except Exception:
            awarded = Decimal("0.00")
        awarded = max(Decimal("0.00"), min(max_pts, awarded))
        total += awarded
        criteria_scores.append(
            {
                "name": crit["name"],
                "max_points": _dec_str(max_pts),
                "awarded_points": _dec_str(awarded),
                "comment": str((item or {}).get("comment") or "").strip()[:300],
            }
        )

    return {
        "score": total,
        "criteria_scores": criteria_scores,
        "unreliable": False,
        "unreliable_reason": None,
        "feedback": str(parsed.get("feedback") or "Évaluation effectuée selon les critères.").strip()[:500],
        "model": res.model,
    }


def _evaluate_open_deterministic(q: dict[str, Any], combined_answer: str) -> dict[str, Any]:
    if normalize(combined_answer) in NON_ANSWER_PHRASES:
        criteria_scores = [
            {
                "name": c["name"],
                "max_points": _dec_str(c["max_points"]),
                "awarded_points": "0.00",
                "comment": "Réponse absente sur ce critère.",
            }
            for c in q.get("criteria") or []
        ]
        return {
            "score": _dec(0),
            "criteria_scores": criteria_scores,
            "unreliable": False,
            "unreliable_reason": None,
            "feedback": "Le candidat a indiqué ne pas savoir répondre.",
        }

    ref_text = " ".join(r["answer_text"] for r in q.get("reference_answers") or [] if r.get("answer_text"))
    criteria = list(q.get("criteria") or [])
    if not criteria:
        sim = _text_similarity(combined_answer, ref_text or q["prompt"])
        score = (_dec(q["max_score"]) * Decimal(str(sim))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return {
            "score": score,
            "criteria_scores": [],
            "unreliable": False,
            "unreliable_reason": None,
            "feedback": "Évaluation par correspondance lexicale.",
        }

    criteria_scores = []
    total = Decimal("0.00")
    for c in criteria:
        max_pts = _dec(c["max_points"])
        target = " ".join(filter(None, [c.get("name"), c.get("description"), ref_text]))
        sim = _text_similarity(combined_answer, target)
        # Bonus modéré si la réponse est structurée (>= 8 mots) même avec vocabulaire différent
        word_count = len(combined_answer.split())
        floor = 0.45 if word_count >= 10 else (0.25 if word_count >= 5 else 0.0)
        ratio = min(1.0, max(sim, floor))
        awarded = (max_pts * Decimal(str(ratio))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total += awarded
        criteria_scores.append(
            {
                "name": c["name"],
                "max_points": _dec_str(max_pts),
                "awarded_points": _dec_str(awarded),
                "comment": f"Couverture estimée : {round(ratio * 100)} %.",
            }
        )
    return {
        "score": total,
        "criteria_scores": criteria_scores,
        "unreliable": False,
        "unreliable_reason": None,
        "feedback": "Évaluation calculée selon la grille de critères.",
    }


def _level_from_percentage(percentage: Decimal, unreliable_count: int, total_questions: int) -> str:
    if total_questions == 0 or unreliable_count == total_questions:
        return "non_evaluable"
    if percentage >= Decimal("80"):
        return "avance"
    if percentage >= Decimal("60"):
        return "satisfaisant"
    if percentage >= Decimal("40"):
        return "en_acquisition"
    return "insuffisant"


def evaluate_interview_session(
    session: InterviewSession, llm: LLMClient | None = None
) -> GeneratedReportData:
    """Évalue toutes les réponses d'une session selon la grille et génère le rapport pour l'enseignant."""
    answers_by_idx = {a["question_index"]: a for a in session.answers}
    evaluations: list[dict[str, Any]] = []
    total_score = Decimal("0.00")
    max_score = Decimal("0.00")
    unreliable_count = 0
    strengths: list[str] = []
    difficulties: list[str] = []
    used_llm = False
    model_used: str | None = None

    for q in session.questions:
        idx = q["index"]
        ans_entry = answers_by_idx.get(idx) or {}
        base_ans = str(ans_entry.get("answer_text") or "").strip()
        follow_ans = str(ans_entry.get("follow_up_answer") or "").strip()
        combined = f"{base_ans} — Précision : {follow_ans}".strip() if follow_ans else base_ans
        q_max = _dec(q["max_score"])
        max_score += q_max

        if q["question_type"] in (QuestionType.choix_unique.value, QuestionType.choix_multiple.value):
            outcome = _evaluate_choice_question(q, combined)
        else:
            unreliable_reason = _is_unreliable_open_text(combined)
            if unreliable_reason is not None:
                outcome = {
                    "score": None,
                    "criteria_scores": [],
                    "unreliable": True,
                    "unreliable_reason": unreliable_reason,
                    "feedback": unreliable_reason,
                }
            else:
                llm_outcome = _evaluate_open_with_llm(q, combined, llm)
                if llm_outcome is not None:
                    used_llm = True
                    model_used = llm_outcome.pop("model", None) or model_used
                    outcome = llm_outcome
                else:
                    outcome = _evaluate_open_deterministic(q, combined)

        score_val: Decimal | None = outcome["score"]
        if outcome["unreliable"]:
            unreliable_count += 1
            difficulties.append(
                f"Question {idx + 1} ({q['dimension']}) non évaluable de façon fiable : {outcome['unreliable_reason']}"
            )
        elif score_val is not None:
            total_score += score_val
            ratio = score_val / q_max if q_max > 0 else Decimal("0")
            if ratio >= Decimal("0.70"):
                strengths.append(f"{q['dimension']} (Q{idx + 1}) : {_dec_str(score_val)}/{_dec_str(q_max)}")
            elif ratio < Decimal("0.50"):
                difficulties.append(f"{q['dimension']} (Q{idx + 1}) : {_dec_str(score_val)}/{_dec_str(q_max)}")

        evaluations.append(
            {
                "question_index": idx,
                "question_bank_id": q.get("question_bank_id"),
                "dimension": q["dimension"],
                "question_type": q["question_type"],
                "difficulty": q["difficulty"],
                "prompt": q["prompt"],
                "candidate_answer": combined,
                "score": _dec_str(score_val) if score_val is not None else None,
                "max_score": _dec_str(q_max),
                "criteria_scores": outcome["criteria_scores"],
                "unreliable": outcome["unreliable"],
                "unreliable_reason": outcome["unreliable_reason"],
                "feedback": outcome["feedback"],
            }
        )

    percentage = (
        (total_score / max_score * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if max_score > 0
        else Decimal("0.00")
    )
    level = _level_from_percentage(percentage, unreliable_count, len(session.questions))

    summary_parts = [
        f"Niveau estimé : {level} ({_dec_str(total_score)}/{_dec_str(max_score)}, soit {percentage} %).",
        f"Points forts : {', '.join(strengths) if strengths else 'aucun point fort marqué identifié'}.",
        f"Difficultés / alertes : {', '.join(difficulties) if difficulties else 'aucune difficulté majeure relevée'}.",
    ]
    if unreliable_count:
        summary_parts.append(
            f"Attention : {unreliable_count} réponse(s) impossible(s) à évaluer de façon fiable — "
            "relecture manuelle recommandée par l'enseignant."
        )
    summary_parts.append(DISCLAIMER)

    return GeneratedReportData(
        total_score=total_score,
        max_score=max_score,
        percentage=percentage,
        level_assessment=level,
        question_evaluations=evaluations,
        unreliable_count=unreliable_count,
        strengths=strengths,
        difficulties=difficulties,
        summary_for_teacher=" ".join(summary_parts),
        evaluation_source="llm_et_grille" if used_llm else "grille",
        generated_by_model=model_used if used_llm else None,
    )
