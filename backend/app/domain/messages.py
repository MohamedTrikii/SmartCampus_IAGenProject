"""Textes envoyés au candidat (email et « Mon espace ») : étapes du dossier, relances, rappel de rendez-vous.

Ce sont des modèles fixes, pas des textes du LLM : un message officiel ne doit contenir aucune information inventée.
La décision elle-même n'est jamais écrite dans l'email : le candidat la lit dans son espace, après connexion.
"""
from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.db.models_workflow import ApplicationStatus as A, NotificationType as N

TUNIS = timezone(timedelta(hours=1))  # pas d'heure d'été en Tunisie (Windows n'a pas la base des fuseaux)

# statut → (type, objet, phrase, page à ouvrir) ; {formation}, {rdv} et {commentaire} sont remplacés
STATUS_MESSAGES: dict[A, tuple[N, str, str, str]] = {
    A.soumise: (N.confirmation, "dossier bien reçu",
                "Votre préinscription{formation} est bien arrivée. Un responsable va l'examiner. "
                "Vous n'avez rien à faire pour le moment.", "mon-espace"),
    A.complement_demande: (N.complement, "un complément est demandé",
                           "Le responsable a besoin d'un complément pour votre dossier{formation}.{commentaire}",
                           "preinscription"),
    A.en_attente_qcm: (N.confirmation, "votre QCM est ouvert",
                       "Votre dossier{formation} a été examiné. Vous pouvez maintenant passer le QCM.", "qcm"),
    A.prete_entretien: (N.confirmation, "choisissez votre rendez-vous",
                        "Vous pouvez maintenant choisir la date de votre entretien{formation}.", "rendez-vous"),
    A.entretien_planifie: (N.confirmation, "rendez-vous demandé",
                           "Votre demande de rendez-vous{formation} est enregistrée{rdv}.", "rendez-vous"),
    A.acceptee: (N.decision, "une décision a été prise",
                 "Une décision a été prise sur votre dossier{formation}. Connectez-vous pour la lire.", "mon-espace"),
    A.refusee: (N.decision, "une décision a été prise",
                "Une décision a été prise sur votre dossier{formation}. Connectez-vous pour la lire.", "mon-espace"),
    A.inscrit: (N.confirmation, "inscription enregistrée",
                "Votre inscription{formation} est enregistrée.", "mon-espace"),
    A.abandonnee: (N.confirmation, "dossier fermé",
                   "Votre dossier{formation} est maintenant fermé. Vous pouvez en ouvrir un nouveau quand vous voulez.",
                   "preinscription"),
}

# étapes où l'on attend le candidat (P6) → ce qu'il lui reste à faire, page
WAITING_FOR_CANDIDATE: dict[A, tuple[str, str]] = {
    A.brouillon: ("terminer et envoyer votre préinscription", "preinscription"),
    A.complement_demande: ("envoyer le complément demandé", "preinscription"),
    A.en_attente_qcm: ("passer votre QCM", "qcm"),
    A.prete_entretien: ("choisir la date de votre entretien", "rendez-vous"),
}


def format_appointment(start: datetime, location: str | None) -> str:
    start = (start if start.tzinfo else start.replace(tzinfo=timezone.utc)).astimezone(TUNIS)
    return f" le {start:%d/%m/%Y} à {start:%H:%M} (heure de Tunis)" + (f", {location}" if location else "")


def _letter(name: str, text: str, page: str) -> str:
    return (f"Bonjour {name},\n\n{text}\n\n{settings.frontend_url.rstrip('/')}/{page}\n\n"
            "L'équipe SmartCampus\nMessage automatique : merci de ne pas y répondre.")


def _about(program: str | None) -> str:
    return f" pour la formation « {program} »" if program else ""


def status_message(status: A, *, reference: str, name: str, program: str | None, comment: str | None = None,
                   appointment: str = "") -> tuple[N, str, str] | None:
    """(type, objet, texte), ou None si cette étape ne demande pas de prévenir le candidat."""
    if status not in STATUS_MESSAGES:
        return None
    kind, title, text, page = STATUS_MESSAGES[status]
    comment = f"\n\nMessage du responsable : {comment.strip()}" if comment and comment.strip() else ""
    text = (text.replace("{formation}", _about(program)).replace("{rdv}", appointment)
            .replace("{commentaire}", comment))
    return kind, f"Dossier {reference} : {title}", _letter(name, text, page)


def reminder_message(status: A, number: int, *, reference: str, name: str, program: str | None) -> tuple[str, str]:
    todo, page = WAITING_FOR_CANDIDATE[status]
    if number == 1:
        return (f"Dossier {reference} : il vous reste une étape",
                _letter(name, f"Votre dossier{_about(program)} vous attend : il vous reste à {todo}.", page))
    return (f"Dossier {reference} : besoin d'aide ?",
            _letter(name, f"Votre dossier{_about(program)} n'a pas avancé. Il vous reste à {todo}.\n\n"
                          "Une question ou un doute sur votre choix ? Posez-la à l'assistant SmartCampus, en français, "
                          "en tunisien ou en Arabizi. Sans nouvelles de votre part, un conseiller suivra votre dossier.",
                    page))


def appointment_reminder(*, reference: str, name: str, appointment: str) -> tuple[str, str]:
    return (f"Dossier {reference} : rappel de votre rendez-vous",
            _letter(name, f"Votre rendez-vous d'entretien a lieu{appointment}.", "rendez-vous"))


def appointment_moved(*, reference: str, name: str, appointment: str) -> tuple[str, str]:
    return (f"Dossier {reference} : rendez-vous déplacé",
            _letter(name, f"Votre rendez-vous d'entretien est déplacé. Nouvelle date :{appointment}.", "rendez-vous"))


def interviewer_notice(*, reference: str, name: str, candidate: str, before: str, after: str | None,
                       reason: str | None = None) -> tuple[str, str]:
    """Le responsable d'entretien apprend qu'un candidat a annulé (after=None) ou déplacé son rendez-vous."""
    title = "rendez-vous déplacé" if after else "rendez-vous annulé"
    text = (f"{candidate} a déplacé son rendez-vous prévu{before}. Nouvelle date :{after}." if after
            else f"{candidate} a annulé son rendez-vous prévu{before}. Le créneau est de nouveau libre.")
    if reason:
        text += f"\n\nRaison donnée : {reason}"
    return f"Dossier {reference} : {title}", _letter(name, text, "gestion/dossiers")


def escalation_message(status: A, *, reference: str, name: str, candidate: str) -> tuple[str, str]:
    todo, _ = WAITING_FOR_CANDIDATE[status]
    return (f"Dossier {reference} : candidat à contacter",
            _letter(name, f"{candidate} n'a pas répondu à deux relances. Étape en attente : {todo}. "
                          f"Le dossier {reference} vous est attribué : merci de contacter cette personne.",
                    "gestion/dossiers"))


# ---------------------------------------------------------------- compte (SA-84)
def password_reset_email(name: str, link: str) -> tuple[str, str]:
    return "SmartCampus : choisir un nouveau mot de passe", (
        f"Bonjour {name},\n\nPour choisir un nouveau mot de passe, ouvrez ce lien dans les 30 minutes :\n{link}\n\n"
        "Il ne fonctionne qu'une fois. Si vous n'avez rien demandé, ignorez ce message : "
        "votre mot de passe ne change pas.\n\nSmartCampus")


def verification_email(name: str, link: str) -> tuple[str, str]:
    return "SmartCampus : confirmez votre adresse email", (
        f"Bonjour {name},\n\nPour recevoir les nouvelles de votre dossier par email, confirmez votre adresse dans les "
        f"3 jours :\n{link}\n\nSi vous n'avez pas créé de compte SmartCampus, n'ouvrez pas ce lien et ignorez ce "
        "message.\n\nSmartCampus")
