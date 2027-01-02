"""Réponses inutilisables d'un petit modèle : boucles, lettres au hasard, autre écriture (essai Kaggle du 01/01/2027)."""
import re

# idéogrammes, kana, hangul, cyrillique : qwen y passe quand il perd le fil
FOREIGN = re.compile(r"[぀-ヿ㐀-鿿가-힯Ѐ-ӿ]")
MIN_WORDS = 30


def is_broken(text: str) -> bool:
    """Vrai si le texte ne doit pas être montré au candidat."""
    if not re.search(r"\w{2,}", re.sub(r"\[\d+\]", "", text)):  # vide, ponctuation ou « [2] » seul
        return True
    if FOREIGN.search(text):
        return True
    words = re.findall(r"\w+", text.casefold())
    if len(words) < MIN_WORDS:
        return False
    triples = [tuple(words[i:i + 3]) for i in range(len(words) - 2)]
    return len(set(triples)) / len(triples) < 0.5  # plus de la moitié du texte se répète


def end_cleanly(text: str) -> str:
    """Réponse coupée par la limite de longueur : on garde les phrases entières."""
    cut = max(text.rfind(mark) for mark in (". ", ".\n", "! ", "? ", "؟ ", "\n"))
    return text[:cut + 1].rstrip() if cut > len(text) // 3 else text.rstrip() + " …"
