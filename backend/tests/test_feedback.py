"""Avis 👍 / 👎 sur les réponses du chat (SA-58)."""
import uuid

import pytest

from app.api.routes_feedback import without_contact
from app.db.models import Message
from conftest import user_with_role

API = "/api/v1"


def ask(client, session_id, message="Combien coûte la licence ?"):
    return client.post(f"{API}/chat/messages", json={"message": message}, headers={"X-Session-Id": session_id}).json()


def vote(client, session_id, message_id, value):
    return client.put(f"{API}/chat/messages/{message_id}/feedback", json={"value": value},
                      headers={"X-Session-Id": session_id})


def test_candidate_gives_changes_and_removes_an_opinion(client, session_id, db):
    answer = ask(client, session_id)
    for value in ("up", "down"):
        r = vote(client, session_id, answer["message_id"], value)
        assert r.status_code == 200 and r.json() == {"message_id": answer["message_id"], "feedback": value}
    url = f"{API}/chat/conversations/{answer['conversation_id']}/messages"
    shown = client.get(url, headers={"X-Session-Id": session_id}).json()
    assert [(m["role"], m["feedback"]) for m in shown] == [("user", None), ("assistant", "down")]
    assert vote(client, session_id, answer["message_id"], None).json()["feedback"] is None
    db.expire_all()
    assert db.get(Message, uuid.UUID(answer["message_id"])).feedback_at is None


def test_only_own_answers_can_be_judged(client, session_id):
    answer = ask(client, session_id)
    other = client.post(f"{API}/sessions").json()["session_id"]
    assert vote(client, other, answer["message_id"], "up").status_code == 404
    url = f"{API}/chat/conversations/{answer['conversation_id']}/messages"
    question = client.get(url, headers={"X-Session-Id": session_id}).json()[0]
    assert vote(client, session_id, question["id"], "up").json()["code"] == "MESSAGE_NOT_FOUND"
    assert vote(client, session_id, answer["message_id"], "bof").status_code == 422
    assert client.put(f"{API}/chat/messages/{answer['message_id']}/feedback", json={"value": "up"}).status_code == 400


def test_admin_reads_the_question_without_contact_details(client, session_id):
    admin = user_with_role(client, "avis.admin@test.tn", "admin")
    before = client.get(f"{API}/admin/chat-feedback", headers=admin).json()
    ask(client, session_id, "Question sans avis")
    answer = ask(client, session_id, "Mon email est a.b@exemple.tn et 98 123 456, quels frais ?")
    vote(client, session_id, answer["message_id"], "down")
    report = client.get(f"{API}/admin/chat-feedback", headers=admin).json()
    assert report["down"] == before["down"] + 1 and report["up"] == before["up"]
    item = report["items"][0]
    assert item["question"] == "Mon email est [email masqué] et [numéro masqué], quels frais ?"
    assert item["reply"] == answer["reply"] and "session" not in str(item)
    liked = client.get(f"{API}/admin/chat-feedback?value=up", headers=admin).json()["items"]
    assert answer["message_id"] not in [i["message_id"] for i in liked]


@pytest.mark.parametrize("role", ["candidate", "academic_iit", "direction"])
def test_opinions_are_reserved_to_the_admin(client, role):
    headers = user_with_role(client, f"avis.{role}@test.tn", role)
    assert client.get(f"{API}/admin/chat-feedback", headers=headers).status_code == 403
    assert client.get(f"{API}/admin/chat-feedback").status_code == 401


def test_short_numbers_stay_readable():
    assert without_contact("J'ai 14,5 de moyenne en 2027, 5670 TND ?") == "J'ai 14,5 de moyenne en 2027, 5670 TND ?"
    assert without_contact(None) is None
