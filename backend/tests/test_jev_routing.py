"""Routage Jev testé sans appel réseau."""
import pytest

from app.api.routes_chat import get_jev_classifier
from app.main import app
from app.services.jev import JevDecision
from tests.test_chat import RecordingLLM, recording_llm  # noqa: F401

API = "/api/v1/chat/messages"


class FakeJev:
    def __init__(self, choice="question", confidence=0.95, error=None):
        self.choice, self.confidence, self.error = choice, confidence, error
        self.calls = []

    def classify(self, message):
        self.calls.append(message)
        if self.error:
            raise self.error
        return JevDecision(self.choice, self.confidence)


@pytest.fixture
def use_jev():
    def install(fake):
        app.dependency_overrides[get_jev_classifier] = lambda: fake
    yield install
    app.dependency_overrides.pop(get_jev_classifier, None)


def send(client, session_id, message):
    return client.post(API, json={"message": message}, headers={"X-Session-Id": session_id})


def test_greeting_alone_gets_fixed_reply_without_llm(client, session_id, recording_llm, use_jev, monkeypatch):
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-key")
    fake = FakeJev("salutation")
    use_jev(fake)
    response = send(client, session_id, "Bonjour")
    assert response.status_code == 200 and response.json()["reply"] == "Bonjour ! Comment puis-je vous aider ?"
    assert recording_llm.calls == [] and fake.calls == ["Bonjour"]


def test_greeting_with_request_goes_to_llm(client, session_id, recording_llm, use_jev, monkeypatch):
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-key")
    use_jev(FakeJev("question"))
    response = send(client, session_id, "Bonjour, où est ma commande ?")
    assert response.status_code == 200 and len(recording_llm.calls) == 1


def test_human_request_uses_editable_configured_reply(client, session_id, recording_llm, use_jev, monkeypatch):
    from app.core.config import settings

    monkeypatch.setenv("TYPESAFE_API_KEY", "test-key")
    monkeypatch.setattr(settings, "jev_human_reply", "Réglage personnalisé")
    use_jev(FakeJev("humain"))
    response = send(client, session_id, "Je veux parler à un conseiller")
    assert response.status_code == 200 and response.json()["reply"] == "Réglage personnalisé"
    assert recording_llm.calls == []


def test_low_confidence_falls_back_to_llm(client, session_id, recording_llm, use_jev, monkeypatch):
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-key")
    use_jev(FakeJev("salutation", 0.59))
    assert send(client, session_id, "Salut").status_code == 200
    assert len(recording_llm.calls) == 1


def test_jev_failure_falls_back_to_llm(client, session_id, recording_llm, use_jev, monkeypatch):
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-key")
    use_jev(FakeJev(error=TimeoutError()))
    assert send(client, session_id, "Bonjour").status_code == 200
    assert len(recording_llm.calls) == 1


def test_missing_api_key_keeps_existing_llm_behavior(client, session_id, recording_llm, use_jev, monkeypatch):
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    fake = FakeJev("salutation")
    use_jev(fake)
    assert send(client, session_id, "Bonjour").status_code == 200
    assert fake.calls == [] and len(recording_llm.calls) == 1
