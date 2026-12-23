"""Confirmation des actions de l'agent (SA-63).

Une action (préinscription, rendez-vous…) n'est jamais exécutée sur la seule décision du LLM :
  1. le LLM la demande → le backend pose la question de confirmation et garde l'action dans
     `conversations.memory["pending_action"]` ;
  2. au message suivant, c'est le BACKEND (pas le LLM) qui décide si le candidat a dit oui :
     réponse courte composée uniquement de mots d'accord, en français, tunisien, Arabizi ou arabe ;
  3. oui → l'action est exécutée après avoir refait tous les contrôles (rôle, outil activé, paramètres) ;
     non, autre sujet, ou plus de PENDING_MINUTES minutes → l'action est abandonnée.
Tout est journalisé dans `agent_tool_calls`.
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.agent.registry import RegistryExecutor
from app.domain.rules import normalize
from app.llm.client import ToolCall

PENDING_KEY = "pending_action"
PENDING_MINUTES = 10

YES = {
    "oui", "ouais", "ok", "okay", "okey", "d'accord", "daccord", "dac", "confirme", "confirmer", "je", "vas-y", "vasy",
    "yes", "yep", "valide", "go", "bien", "sur", "c'est", "bon",
    "ey", "eyh", "eyy", "ih", "iyh", "aya", "behi", "bahi", "mrigel", "mriguel", "sahit", "ya3tik", "sa7a",
    "نعم", "اي", "اه", "باهي", "مريقل", "اوكي", "موافق", "ايه",
}
NO = {
    "non", "nn", "no", "nope", "annule", "annuler", "stop", "pas", "maintenant", "laisse", "tomber",
    "la", "le", "lé", "laa", "le2", "la2", "mouch", "manich", "barra",
    "لا", "لالا", "موش", "مانيش", "بلاش",
}
NEUTRAL = {"merci", "stp", "svp", "please", "3aychek", "يعيشك", "شكرا"}
MAX_WORDS = 5


def classify_reply(message: str) -> str | None:
    """'yes', 'no' ou None (autre chose). Volontairement strict : dans le doute, on n'exécute pas."""
    words = [w for w in re.split(r"[\s!?.،,;:]+", normalize(message)) if w]
    if not words or len(words) > MAX_WORDS:
        return None
    yes, no = {normalize(w) for w in YES}, {normalize(w) for w in NO}
    meaningful = [w for w in words if w not in {normalize(n) for n in NEUTRAL}]
    if not meaningful:
        return None
    if all(w in yes for w in meaningful):
        return "yes"
    if all(w in no for w in meaningful):
        return "no"
    return None


def new_pending(name: str, arguments: dict) -> dict:
    return {"name": name, "arguments": arguments, "created_at": datetime.now(timezone.utc).isoformat()}


@dataclass
class PendingResolution:
    status: str  # confirmed | cancelled | expired | ignored
    note: str  # consigne ajoutée au prompt pour que le LLM annonce le résultat au candidat


def resolve_pending(executor: RegistryExecutor, pending: dict, message: str) -> PendingResolution:
    """Décide du sort d'une action en attente à partir de la réponse du candidat."""
    call = ToolCall("pending", str(pending.get("name", "")), dict(pending.get("arguments") or {}))
    created = _parse_time(pending.get("created_at"))
    if created is None or datetime.now(timezone.utc) - created > timedelta(minutes=PENDING_MINUTES):
        executor.journal(call, executor.registry.tools.get(call.name), "expired", "confirmation trop tardive")
        return PendingResolution("expired", f"L'action « {call.name} » proposée plus tôt a expiré et n'a PAS été "
                                            "exécutée. Si le candidat la veut toujours, propose-la de nouveau.")
    answer = classify_reply(message)
    if answer == "yes":
        outcome = executor.execute_confirmed(call)
        return PendingResolution("confirmed", f"Le candidat a confirmé. Résultat de l'action « {call.name} » : "
                                              f"{outcome.content}. Annonce ce résultat simplement, sans rien inventer.")
    status = "cancelled" if answer == "no" else "ignored"
    executor.journal(call, executor.registry.tools.get(call.name), "cancelled",
                     "refus du candidat" if answer == "no" else "le candidat a changé de sujet")
    if answer == "no":
        return PendingResolution(status, f"Le candidat a refusé : l'action « {call.name} » n'a PAS été exécutée. "
                                         "Prends-en acte et propose ton aide pour autre chose.")
    return PendingResolution(status, f"L'action « {call.name} » proposée n'a PAS été exécutée (pas de confirmation "
                                     "claire). Réponds au nouveau message du candidat.")


def _parse_time(value) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
