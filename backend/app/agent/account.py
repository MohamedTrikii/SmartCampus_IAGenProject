"""Connexion progressive (SA-84) : le visiteur discute sans compte ; la connexion n'est demandée que lorsqu'il veut
commencer une démarche qui en exige un (préinscription, rendez-vous, entretien ou QCM, suivi du dossier).

La détection est déterministe (motifs en français, en tunisien et en Arabizi) plutôt que confiée au LLM : un modèle de
3B ne le signale pas de façon fiable. Une simple question d'information (« frais d'inscription », « quand ouvrent les
inscriptions ? ») ne déclenche rien. La réponse du chat porte alors `login_required` (le frontend affiche les boutons
Se connecter / Créer un compte, avec retour à la même conversation) et le prompt demande au modèle de l'expliquer
sans collecter de donnée personnelle.
"""
import re
import unicodedata

from app.db.models import User

# démarches qui demandent un compte candidat (valeurs renvoyées dans ChatOut.login_required)
DEMARCHES = ("preinscription", "rendez_vous", "entretien", "suivi")

_WANT = r"(?:je|j)\s*(?:veux|voudrais|souhaite|souhaiterais|aimerais|vais|compte|peux|dois)"
_ARABIZI_WANT = r"(?:n(?:h|7)(?:e|i)?b+|bech|bch|n(?:o|e)?7eb)"

PATTERNS: dict[str, list[str]] = {
    "preinscription": [
        rf"{_WANT}\s+(?:me\s+|m\s*)?(?:pre)?inscrire",
        # pas « faire » seul : « je veux faire une licence » est une question d'orientation
        rf"{_WANT}\s+(?:postuler|candidater|deposer\s+(?:mon|ma|un|une)|remplir\s+(?:mon|ma|le|la)|soumettre)\b",
        r"\b(?:comment|ou)\s+(?:est-ce\s+que\s+)?(?:je\s+peux\s+)?(?:me\s+|m\s*|s\s*)?(?:pre)?inscrire",
        r"\b(?:faire|deposer|commencer|remplir|soumettre|envoyer)\s+(?:ma|une|mon|la)\s+"
        r"(?:pre-?inscription|inscription|candidature|dossier)",
        r"\bme\s+preinscrire\b",
        rf"\b{_ARABIZI_WANT}\s+(?:n(?:t)?saj+(?:e|a)?l|n9ay+(?:e|a)?d|nkay+(?:e|a)?d|npostuli|na3mel\s+(?:el\s+|l\s*)?"
        r"(?:pre-?)?inscri)",
        r"\bna3mel\s+(?:el\s+|l\s*)?(?:pre-?)?inscri",
        r"\bn(?:t)?saj+(?:e|a)?l\b",
        r"\bn9ay+(?:e|a)?d\b",
        r"نسجل|نتسجل|نقيد|نعمل\s*(?:ال)?تسجيل|نعمل\s*(?:ال)?(?:pre)?inscription",
    ],
    "rendez_vous": [
        r"\b(?:prendre|reserver|fixer|avoir|demander|planifier|obtenir|booker)\s+(?:un\s+|le\s+|mon\s+)?"
        r"(?:rendez-?\s?vous|rdv)",
        rf"{_WANT}\s+(?:un\s+)?(?:rendez-?\s?vous|rdv)",
        rf"\b{_ARABIZI_WANT}\s+(?:na5ou|nekhou|nhez|n7ez|na3mel|nreservi|nakhou)\s+(?:(?:un|el|l)\s+)?(?:rendez|rdv|maw3ed)",
        r"\b(?:na5ou|nekhou|nhez|n7ez|na3mel|nreservi|nakhou)\s+(?:(?:un|el|l)\s+)?(?:rendez|rdv|maw3ed)",
        r"(?:نحجز|ناخو|نعمل|نحب)\s*(?:\S+\s+)?(?:موعد|rdv|rendez)",
    ],
    "entretien": [
        r"\b(?:passer|commencer|faire|demarrer|lancer|reprendre)\s+(?:le\s+|l\s*|un\s+|mon\s+|ma\s+)?"
        r"(?:qcm|entretien|test\s+d\s*admission|test\s+de\s+niveau)",
        rf"\b{_ARABIZI_WANT}\s+(?:n3adi|nfout|na3mel)\s+(?:el\s+|l\s*)?(?:qcm|entretien|test)",
        r"\b(?:n3adi|nfout)\s+(?:el\s+|l\s*)?(?:qcm|entretien|test)",
        r"(?:نعدي|نعمل)\s*(?:ال)?(?:qcm|اختبار|entretien)",
    ],
    "suivi": [
        r"\b(?:suivre|voir|consulter|verifier)\s+(?:l\s*etat\s+de\s+)?(?:mon|ma)\s+"
        r"(?:dossier|candidature|pre-?inscription|inscription)",
        r"\bou\s+en\s+est\s+(?:mon|ma)\s+(?:dossier|candidature|pre-?inscription|inscription)",
        r"\b(?:mon|ma)\s+(?:dossier|candidature)\s+(?:est|a\s+ete)\s+(?:accepte|refuse|valide|traite)",
        r"\b(?:win|wen|fin)\s+wsel\s+(?:el\s+|l\s*)?(?:dossier|candidature|inscription)",
        r"\b(?:dossier|candidature)\s+mte3i\b",
        r"ملفي|(?:وين|فين)\s+وصل\s*(?:ال)?ملف",
    ],
}

_COMPILED = {key: [re.compile(p) for p in patterns] for key, patterns in PATTERNS.items()}

LABELS = {
    "preinscription": "a pre-registration (préinscription)",
    "rendez_vous": "an appointment",
    "entretien": "an admission test or interview",
    "suivi": "following their application",
}


def normalize(text: str) -> str:
    """Minuscules, sans accents latins, apostrophes et espaces simplifiés (les lettres arabes sont gardées)."""
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[’'`´]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def required_demarche(message: str) -> str | None:
    """Démarche demandant un compte que le message veut commencer, ou None (simple question d'information)."""
    text = normalize(message)
    for key in DEMARCHES:
        if any(p.search(text) for p in _COMPILED[key]):
            return key
    return None


def login_required(message: str, user: User | None) -> str | None:
    """Démarche à signaler seulement pour un visiteur sans compte : un candidat connecté a déjà accès aux outils."""
    if user is not None:
        return None
    return required_demarche(message)


def login_note(demarche: str | None) -> str:
    """Consigne ajoutée au prompt système quand le visiteur veut commencer une démarche."""
    if demarche is None:
        return ""
    return (
        f"ACCOUNT NEEDED: the person is not signed in and wants to start {LABELS[demarche]}. This step requires a "
        "candidate account. Say so in one or two sentences, in the person's language: they can sign in or create an "
        "account with the buttons shown under your answer, and this conversation will be kept and continue right here. "
        "Do NOT ask for any personal data (name, email, phone, ID number) in the chat. You may still answer their "
        "information questions."
    )
