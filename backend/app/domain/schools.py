"""Établissements nommés dans une question : les frais de 2I2S ne doivent pas répondre à une question sur l'IIT."""
import re

# L'ISA est la section architecture de l'IIT : leurs deux sites se complètent.
SCHOOL_NAMES = {
    "IIT": r"\biit\b|institut international de technologie",
    "ISA": r"\bisa\b|school of architecture",
    "ISB": r"\bisb\b|school of business",
    "2I2S": r"\b2i2s\b|institut international des sciences de la sant[ée]",
}
SCHOOL_SITES = {"IIT": "iit.tn", "ISA": "isa.tn", "ISB": "isb.tn", "2I2S": "2i2s.tn"}
SAME_SCHOOL = {"IIT": "ISA", "ISA": "IIT"}

MAIN_SCHOOL = "IIT"  # le chatbot oriente d'abord vers l'IIT


def named_schools(text: str) -> list[str]:
    return [code for code, pattern in SCHOOL_NAMES.items() if re.search(pattern, text, re.I)]


def sites_to_ignore(question: str) -> list[str]:
    """Sites des écoles dont la question ne parle pas ; aucun si elle n'en nomme aucune (on cherche partout)."""
    named = named_schools(question)
    if not named:
        return []
    kept = set(named) | {SAME_SCHOOL[code] for code in named if code in SAME_SCHOOL}
    return [site for code, site in SCHOOL_SITES.items() if code not in kept]


def from_another_school(url: str | None) -> bool:
    """La page vient-elle du site d'une autre école que l'IIT ? (un PDF déposé, sans adresse : non)"""
    return any(f"://{site}/" in (url or "") for code, site in SCHOOL_SITES.items() if code != MAIN_SCHOOL)
