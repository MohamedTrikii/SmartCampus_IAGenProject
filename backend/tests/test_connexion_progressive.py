"""SA-84 : connexion progressive (demandée seulement pour une démarche) et reprise de la conversation après connexion."""
import pytest

from app.agent.account import login_note, login_required, required_demarche
from app.llm.client import LLMResult, get_llm
from app.main import app
from tests.conftest import login, register
from tests.test_agent_graph import ScriptedLLM

API = "/api/v1"


@pytest.fixture()
def llm():
    scripted = ScriptedLLM(*[LLMResult("Réponse de test.", "qwen", 10) for _ in range(6)])
    app.dependency_overrides[get_llm] = lambda: scripted
    yield scripted
    app.dependency_overrides.pop(get_llm, None)


def send(client, headers, message, conversation_id=None):
    r = client.post(f"{API}/chat/messages", json={"message": message, "conversation_id": conversation_id},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- détection
@pytest.mark.parametrize("message, demarche", [
    ("Je veux m'inscrire en prépa", "preinscription"),
    ("j'aimerais me préinscrire à la licence informatique", "preinscription"),
    ("Comment je peux m'inscrire ?", "preinscription"),
    ("Je voudrais déposer mon dossier", "preinscription"),
    ("je souhaite postuler au cycle ingénieur", "preinscription"),
    ("nheb nsajel fi licence info", "preinscription"),
    ("n7eb na3mel preinscription", "preinscription"),
    ("نحب نسجل في البريبا", "preinscription"),
    ("Je veux prendre un rendez-vous", "rendez_vous"),
    ("réserver un rdv avec l'administration", "rendez_vous"),
    ("nheb na5ou rdv", "rendez_vous"),
    ("نحب نحجز موعد", "rendez_vous"),
    ("Je veux passer le QCM", "entretien"),
    ("commencer l'entretien pour la prépa", "entretien"),
    ("nheb n3adi el qcm", "entretien"),
    ("Où en est mon dossier ?", "suivi"),
    ("je veux suivre ma candidature", "suivi"),
    ("win wsel el dossier mte3i ?", "suivi"),
])
def test_demarches_are_detected_in_three_languages(message, demarche):
    assert required_demarche(message) == demarche


@pytest.mark.parametrize("message", [
    "Quels sont les frais d'inscription ?",
    "Quand ouvrent les inscriptions en licence ?",
    "je veux faire informatique",
    "Je veux faire une licence en génie civil",
    "Quelle est la différence entre la Prépa et la Licence ?",
    "chnowa el far9 bin prepa w licence ?",
    "نحب نقرا informatique، شنوة تنصحني؟",
    "Quels documents faut-il pour le dossier ?",
    "Comment se passe l'entretien ?",
    "salut",
])
def test_information_questions_do_not_ask_for_an_account(message):
    assert required_demarche(message) is None


def test_signed_in_person_is_never_asked_to_sign_in():
    assert login_required("je veux m'inscrire", user=object()) is None
    assert login_required("je veux m'inscrire", user=None) == "preinscription"


def test_login_note_forbids_collecting_personal_data():
    assert login_note(None) == ""
    note = login_note("rendez_vous")
    assert "an appointment" in note and "Do NOT ask for any personal data" in note


# ---------------------------------------------------------------- API
def test_visitor_starting_a_demarche_is_asked_to_sign_in(client, session_id, llm):
    visitor = {"X-Session-Id": session_id}
    info = send(client, visitor, "Quels sont les frais d'inscription ?")
    assert "login_required" not in info  # simple question : contrat inchangé, aucune consigne ajoutée
    assert "ACCOUNT NEEDED" not in llm.calls[0][0][0]["content"]

    reply = send(client, visitor, "Je veux m'inscrire en prépa", info["conversation_id"])
    assert reply["login_required"] == "preinscription"
    assert "ACCOUNT NEEDED" in llm.calls[1][0][0]["content"]  # le modèle l'explique sans demander de données


def test_conversation_resumes_at_the_same_place_after_sign_up(client, session_id, llm):
    visitor = {"X-Session-Id": session_id}
    conversation = send(client, visitor, "Je veux m'inscrire en prépa")["conversation_id"]

    # bouton « Créer un compte » : la session (et la conversation) est rattachée au nouveau compte
    register(client, "progressif@test.tn", headers=visitor)
    auth = login(client, "progressif@test.tn", "motdepasse1")
    signed_in = {**visitor, **auth}

    # retour sur /?c=<id> : la conversation est retrouvée et listée dans Mon espace
    assert conversation in [c["id"] for c in client.get(f"{API}/chat/conversations", headers=signed_in).json()]
    messages = client.get(f"{API}/chat/conversations/{conversation}/messages", headers=signed_in).json()
    assert messages[0]["content"] == "Je veux m'inscrire en prépa"

    # elle continue au même endroit, sans nouvelle demande de connexion
    again = send(client, signed_in, "Je veux m'inscrire en prépa", conversation)
    assert again["conversation_id"] == conversation
    assert "login_required" not in again
    # sans la session de l'appareil, le jeton seul suffit (autre appareil)
    assert conversation in [c["id"] for c in client.get(f"{API}/chat/conversations", headers=auth).json()]


def test_conversation_resumes_after_login_to_an_existing_account(client, llm):
    register(client, "existant@test.tn")
    visitor = {"X-Session-Id": client.post(f"{API}/sessions").json()["session_id"]}
    conversation = send(client, visitor, "nheb na5ou rdv")["conversation_id"]

    auth = login(client, "existant@test.tn", "motdepasse1")  # bouton « Se connecter »
    signed_in = {**visitor, **auth}
    messages = client.get(f"{API}/chat/conversations/{conversation}/messages", headers=signed_in).json()
    assert [m["content"] for m in messages][0] == "nheb na5ou rdv"
    # la session est maintenant celle du compte : sans jeton, elle n'est plus lisible
    assert client.get(f"{API}/chat/conversations", headers=visitor).json()["code"] == "LOGIN_REQUIRED"
