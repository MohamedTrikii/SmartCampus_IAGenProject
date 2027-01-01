"""Chiffres officiels inventés par le modèle (SA-58) : ils sont retirés de la réponse avant l'affichage.

Le score de recherche ne permet pas de savoir si les extraits répondent vraiment à la question. On contrôle donc la
réponse : un montant, une moyenne sur 20, une date ou un téléphone n'est affiché que s'il figure dans ce que le modèle a
lu (extraits officiels, catalogue, résultats d'outils, conversation). Les chiffres écrits en lettres ne sont pas contrôlés.
"""
import re
from dataclasses import dataclass

NUMBER = r"\d{1,3}(?:[   .]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
CURRENCY = r"(?:dt|tnd|dinars?|euros?|eur|usd|dollars?)\b|€|\$|د\.?\s?ت|دينار"
AMOUNT = re.compile(rf"(?<![\d.,])(?:({NUMBER})\s*(?:à|a|et|ou|-|–)\s*)?({NUMBER})\s*(?:{CURRENCY})", re.I)
GRADE = re.compile(r"(?<![\d/.,])(\d{1,2}(?:[.,]\d+)?)\s*(?:/|sur)\s*20\b(?!/)", re.I)
GRADE_IN_SOURCE = re.compile(r"(?:moyenne|note|score|معدل)[^\d\n]{0,40}(\d{1,2}(?:[.,]\d+)?)", re.I)
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
          "décembre")
_MONTH_NUMBER = {name: i for i, name in enumerate(MONTHS, 1)} | {"fevrier": 2, "aout": 8, "decembre": 12}
DATE = re.compile(rf"\b(\d{{1,2}})(?:er)?\s+({'|'.join(_MONTH_NUMBER)})\b(?:\s+(\d{{4}}))?", re.I)
NUMERIC_DATE = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/])")
ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
PHONE = re.compile(r"(?<![\d.,])(?:\(?\+?\s?(?:00)?216\)?[ .-]?)?(\d{2}[ .-]?\d{3}[ .-]?\d{3})(?![\d.,]*\d)")

PLACEHOLDERS = {"amount": "(montant à confirmer)", "grade": "(moyenne à confirmer)", "date": "(date à confirmer)",
                "phone": "(numéro à confirmer)"}
NOTES = {
    "fr": "Cette information ne figure pas dans les documents officiels : demandez-la au service des inscriptions.",
    "ar": "هذه المعلومة غير موجودة في الوثائق الرسمية: اسأل مصلحة التسجيل.",
    "tn": "المعلومة هاذي ماهيش موجودة في الوثائق الرسمية: اسأل مصلحة التسجيل.",
    "arabizi": "El ma3louma hedhi mech mawjouda fel documents officiels : es2el el service des inscriptions.",
}


@dataclass(frozen=True)
class Checked:
    text: str
    removed: tuple[str, ...] = ()


def _values(raw: str) -> set[str]:
    """Écritures équivalentes : « 1 200 », « 1.200 » et « 1200 » ; « 667,000 » (millimes) et « 667 »."""
    compact = re.sub(r"[   ]", "", raw).replace(",", ".")
    values = {compact.replace(".", "")} if re.fullmatch(r"\d{1,3}(\.\d{3})+", compact) else set()
    if compact.count(".") <= 1:
        values.add(f"{float(compact):g}" if float(compact) < 1e6 else compact)
    return values


def _numbers(text: str) -> set[str]:
    return {value for raw in re.findall(NUMBER, text) for value in _values(raw)}


def _dates(text: str) -> set[tuple[int, int, int | None]]:
    found = {(int(d), _MONTH_NUMBER[m.lower()], int(y) if y else None) for d, m, y in DATE.findall(text)}
    found |= {(int(d), int(m), int(y)) for d, m, y in NUMERIC_DATE.findall(text)}
    return found | {(int(d), int(m), int(y)) for y, m, d in ISO_DATE.findall(text)}


def _phones(text: str) -> set[str]:
    return {re.sub(r"\D", "", number) for number in PHONE.findall(text)}


def remove_invented_figures(reply: str, evidence: str, candidate_words: str, language: str) -> Checked:
    """`evidence` : tout ce que le modèle a lu ; `candidate_words` : ce que le candidat a écrit (sa moyenne, son budget)."""
    everything = evidence + "\n" + candidate_words
    numbers, phones, dates = _numbers(everything), _phones(everything), _dates(everything)
    grades = {v for pattern in (GRADE, GRADE_IN_SOURCE) for raw in pattern.findall(evidence) for v in _values(raw)}
    grades |= _numbers(candidate_words)
    removed: list[str] = []

    def replace(kind: str, known):
        def check(match: re.Match[str]) -> str:
            if known(match):
                return match.group(0)
            removed.append(match.group(0).strip())
            return PLACEHOLDERS[kind]
        return check

    def known_date(match: re.Match[str]) -> bool:
        return all(any(day == d and month == m and (year is None or y is None or year == y) for d, m, y in dates)
                   for day, month, year in _dates(match.group(0)))

    text = AMOUNT.sub(replace("amount", lambda m: all(_values(raw) & numbers for raw in m.groups() if raw)), reply)
    text = GRADE.sub(replace("grade", lambda m: bool(_values(m.group(1)) & grades)), text)
    for pattern in (DATE, NUMERIC_DATE, ISO_DATE):
        text = pattern.sub(replace("date", known_date), text)
    text = PHONE.sub(replace("phone", lambda m: re.sub(r"\D", "", m.group(1)) in phones), text)
    if not removed:
        return Checked(reply)
    return Checked(f"{text}\n\n{NOTES.get(language, NOTES['fr'])}", tuple(removed))


def check_reply(reply: str, messages: list[dict], language: str) -> Checked:
    """Contrôle la réponse finale d'après les messages envoyés au modèle (format OpenAI), résultats d'outils compris."""
    def join(wanted) -> str:
        return "\n".join(m["content"] for m in messages if isinstance(m.get("content"), str) and wanted(m["role"]))
    return remove_invented_figures(reply, join(lambda role: role != "user"), join(lambda role: role == "user"), language)
