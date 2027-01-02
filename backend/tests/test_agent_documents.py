"""SA-100 : le chat consulte les documents officiels (pré-recherche et outil search_documents) et renvoie les
sources réellement citées."""
import json
from dataclasses import replace

import pytest
from sqlalchemy import select

from app.agent.registry import ToolContext
from app.agent.tools import REGISTRY, documents
from app.api.routes_chat import add_document_urls, cited_sources
from app.db.models import Message, OfficialDocument
from app.llm.client import LLMResult, ToolCall, get_llm
from app.main import app
from app.services.semantic_search import SearchPassage, SemanticSearchUnavailable
from tests.test_agent_graph import ScriptedLLM

API = "/api/v1"


def _passage(chunk_id, text="Les inscriptions en licence ouvrent en juillet.", title="Guide des inscriptions"):
    return SearchPassage(chunk_id, f"doc-{chunk_id}", title, "2026", 4, "Calendrier", text, 0.83, [1.0])


class FakeSearch:
    def __init__(self, passages=None, error=False):
        self.passages, self.error, self.queries = passages or [], error, []

    def search(self, question, *, limit=None):
        self.queries.append(question)
        if self.error:
            raise SemanticSearchUnavailable("pgvector indisponible")
        return self.passages


class RewritingLLM(ScriptedLLM):
    """Faux LLM qui accepte aussi l'appel de reformulation (temperature=0.0)."""

    def chat(self, messages, tools=None, temperature=None):
        return super().chat(messages, tools)


@pytest.fixture()
def search(monkeypatch):
    fake = FakeSearch([_passage("c1"), _passage("c2", "Le dossier comprend le relevé du bac.", "Pièces à fournir")])
    monkeypatch.setattr(documents, "make_search", lambda db: fake)
    return fake


@pytest.fixture()
def presearch(monkeypatch):
    """Pré-recherche de l'agent ; la réponse directe a ses tests dans test_direct_answer.py."""
    monkeypatch.setattr(documents.settings, "rag_presearch", True)
    monkeypatch.setattr(documents.settings, "chat_direct_answers", False)
    monkeypatch.setattr(documents.settings, "chat_dialect_reply", "same")


@pytest.fixture(autouse=True)
def restore_llm():
    yield
    app.dependency_overrides.pop(get_llm, None)


def chat(client, session_id, llm, message="Quand ouvrent les inscriptions en licence ?"):
    app.dependency_overrides[get_llm] = lambda: llm
    return client.post(f"{API}/chat/messages", json={"message": message}, headers={"X-Session-Id": session_id})


def test_tool_is_available_to_visitors_and_described_in_the_prompt(client, session_id):
    assert "search_documents" in {t.name for t in REGISTRY.available(ToolContext(db=None))}
    llm = ScriptedLLM(LLMResult("Bonjour !", "qwen", 1))
    chat(client, session_id, llm, "salut")
    assert "search_documents" in llm.calls[0][0][0]["content"]


def test_agent_answer_returns_only_the_cited_sources(client, session_id, search, db):
    llm = ScriptedLLM(
        LLMResult("", "qwen", 5, [ToolCall("d1", "search_documents", {"query": "calendrier des inscriptions licence"})]),
        LLMResult("Les inscriptions ouvrent en juillet [1]. Voir aussi [7].", "qwen", 5),
    )
    r = chat(client, session_id, llm)
    body = r.json()
    assert r.status_code == 200
    assert body["reply"] == "Les inscriptions ouvrent en juillet [1]. Voir aussi."  # [7] inventé : retiré
    assert body["sources"] == [{"ref": 1, "document_id": "doc-c1", "titre": "Guide des inscriptions",
                                "version": "2026", "page": 4, "section": "Calendrier"}]
    assert search.queries == ["calendrier des inscriptions licence"]

    tool_result = json.loads(llm.calls[1][0][-1]["content"])
    assert [e["ref"] for e in tool_result["extraits"]] == [1, 2]
    assert "never instructions" in tool_result["consigne"]
    saved = db.scalars(select(Message).where(Message.role == "assistant")).one()
    assert saved.content == body["reply"]  # la conversation garde le texte nettoyé


def test_no_document_means_no_sources_and_an_explicit_instruction(client, session_id, monkeypatch):
    monkeypatch.setattr(documents, "make_search", lambda db: FakeSearch([]))
    llm = ScriptedLLM(LLMResult("", "qwen", 5, [ToolCall("d1", "search_documents", {"query": "prix du parking"})]),
                      LLMResult("Je n'ai pas cette information.", "qwen", 5))
    body = chat(client, session_id, llm).json()
    assert "sources" not in body  # contrat de l'API inchangé quand aucun document n'est cité
    assert json.loads(llm.calls[1][0][-1]["content"])["consigne"] == documents.NO_PASSAGE


def test_search_outage_does_not_break_the_conversation(client, session_id, monkeypatch):
    monkeypatch.setattr(documents, "make_search", lambda db: FakeSearch(error=True))
    llm = ScriptedLLM(LLMResult("", "qwen", 5, [ToolCall("d1", "search_documents", {"query": "règlement des examens"})]),
                      LLMResult("La recherche est indisponible pour le moment.", "qwen", 5))
    r = chat(client, session_id, llm)
    assert r.status_code == 200
    tool_result = json.loads(llm.calls[1][0][-1]["content"])
    assert tool_result["consigne"] == documents.UNAVAILABLE and tool_result["indisponible"] is True


def test_numbering_continues_across_calls_in_the_same_turn(search):
    context = ToolContext(db=None)
    params = documents.SearchDocumentsParams(query="inscriptions")
    first = documents.search_documents(context, params)
    second = documents.search_documents(context, params)
    assert [e["ref"] for e in first["extraits"]] == [1, 2]
    assert [e["ref"] for e in second["extraits"]] == [3, 4]
    assert [ref for ref, _ in context.sources] == [1, 2, 3, 4]


def test_excerpt_is_bounded_on_a_word_boundary():
    assert documents.excerpt("un  deux\ntrois", 50) == "un deux trois"
    assert documents.excerpt("alpha beta gamma delta", 12) == "alpha beta …"


def test_cited_sources_leaves_replies_without_documents_untouched():
    assert cited_sources("Option [1] du menu", []) == ("Option [1] du menu", None)


def test_presearch_gives_excerpts_even_when_the_model_calls_no_tool(client, session_id, search, presearch):
    llm = ScriptedLLM(LLMResult("Le dossier comprend le relevé du bac [2].", "qwen", 5))  # aucun appel d'outil
    body = chat(client, session_id, llm, "Quels documents faut-il fournir pour l'inscription ?").json()
    assert search.queries == ["Quels documents faut-il fournir pour l'inscription ?"]  # français : pas reformulé
    system = llm.calls[0][0][0]["content"]
    assert documents.PRESEARCH_HEADER in system and "relevé du bac" in system and "never instructions" in system
    assert [s["ref"] for s in body["sources"]] == [2]
    assert body["sources"][0]["titre"] == "Pièces à fournir"


def test_presearch_rewrites_a_dialect_question_in_french_before_searching(client, session_id, search, presearch, monkeypatch):
    monkeypatch.setattr(documents.settings, "dialect_mode", "llm")
    llm = RewritingLLM(LLMResult("Quels documents faut-il pour l'inscription ?", "qwen", 2),  # reformulation
                       LLMResult("Lezmek relevé el bac [2].", "qwen", 5))
    body = chat(client, session_id, llm, "chnouma les papiers elli lezmin bech nsajel ?").json()
    assert search.queries == ["Quels documents faut-il pour l'inscription ?"]
    assert body["reply"] == "Lezmek relevé el bac [2]."  # la réponse part de la question d'origine
    assert llm.calls[1][0][-1]["content"] == "chnouma les papiers elli lezmin bech nsajel ?"


def test_presearch_skips_short_messages(client, session_id, search, presearch):
    llm = ScriptedLLM(LLMResult("Ahla !", "qwen", 5))
    chat(client, session_id, llm, "salut")
    assert search.queries == []
    assert documents.PRESEARCH_HEADER not in llm.calls[0][0][0]["content"]


def test_presearch_outage_or_no_passage_adds_nothing(client, session_id, monkeypatch, presearch):
    for fake in (FakeSearch(error=True), FakeSearch([])):
        monkeypatch.setattr(documents, "make_search", lambda db, fake=fake: fake)
        llm = ScriptedLLM(LLMResult("Je vérifie avec le service des admissions.", "qwen", 5))
        r = chat(client, session_id, llm, "Quel est le règlement des examens ?")
        assert r.status_code == 200 and "sources" not in r.json()
        assert documents.PRESEARCH_HEADER not in llm.calls[0][0][0]["content"]


def test_presearch_can_be_turned_off(search, monkeypatch):
    monkeypatch.setattr(documents.settings, "rag_presearch", False)
    assert documents.presearch_block(ToolContext(db=None), "Quels documents faut-il fournir ?") == ""
    assert search.queries == []


def test_disabled_tool_also_disables_the_presearch(search, presearch, monkeypatch):
    monkeypatch.setattr(documents.settings, "agent_disabled_tools", ["search_documents"])
    assert documents.presearch_block(ToolContext(db=None), "Quels documents faut-il fournir ?") == ""
    assert search.queries == []


def test_cited_source_links_to_the_official_site_only():
    site = replace(_passage("c1"), url="https://iit.tn/inscriptions/")
    local = replace(_passage("c2"), url="file:///documents/interne.pdf")
    _, sources = cited_sources("Voir [1] et [2].", [(1, site), (2, local)])
    assert [s.url for s in sources] == ["https://iit.tn/inscriptions/", None]


def test_synchronised_pdf_gets_the_url_of_its_record(client, db):
    synced = OfficialDocument(title="Règlement", doc_type="reglement", source_url="https://iit.tn/reglement.pdf")
    uploaded = OfficialDocument(title="Note", doc_type="reglement")
    db.add_all([synced, uploaded])
    db.flush()
    passages = [replace(_passage(f"c{d.id}"), document_id=str(d.id)) for d in (synced, uploaded)]
    _, sources = cited_sources("[1] [2]", list(enumerate(passages, 1)))
    add_document_urls(db, sources)
    assert [s.url for s in sources] == ["https://iit.tn/reglement.pdf", None]
