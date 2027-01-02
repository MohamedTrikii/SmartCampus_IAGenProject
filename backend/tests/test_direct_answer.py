"""Réponse directe aux questions d'information, et réponses inutilisables d'un petit modèle (SA-58)."""
import json
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from app.agent.tools import documents
from app.api import routes_chat
from app.api.routes_chat import FRENCH_REPLY_NOTE, NO_ANSWER
from app.core.config import settings
from app.llm.client import LLMBadOutput, LLMClient, LLMResult, LLMUnavailable, get_llm
from app.llm.derja import to_french
from app.llm.language import detect_language
from app.llm.quality import end_cleanly, is_broken
from app.db.models import RagChunk
from app.main import app
from app.services import direct_answer
from app.services.direct_answer import add_missing_source, catalogue_lines, excerpts, tidy_citations, wants_information, with_context
from app.services.semantic_search import SemanticSearchService
from test_rag_chat import _passage

API = "/api/v1"
FEES = replace(_passage("c1", "Frais annuels de la licence Cybersécurité : 5670 TND. " + "Texte officiel. " * 80
                        + "Paiement mensuel possible : 667 TND par mois."), url="https://iit.tn/cyber/")
LOOP = "3la 7el filière " * 60


class ScriptedLLM(LLMClient):
    """Joue les réponses prévues ; une exception est levée."""

    def __init__(self, *answers):
        super().__init__("openai")
        self.answers, self.calls = list(answers), []

    def chat(self, messages, tools=None, temperature=None):
        self.calls.append((messages, tools, self.max_tokens))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, LLMResult) else LLMResult(answer, "qwen", 10)


@pytest.fixture()
def ask(client, session_id, monkeypatch):
    queries = []

    class Search:
        def search(self, query, limit=None):
            queries.append((query, limit))
            return [FEES, _passage("c2", "Bourses accordées aux meilleurs candidats.")]

        def with_neighbours(self, passages):
            return passages

    monkeypatch.setattr(settings, "rag_presearch", True)
    monkeypatch.setattr(documents, "make_search", lambda _db: Search())

    def send(llm, message, conversation_id=None):
        app.dependency_overrides[get_llm] = lambda: llm
        return client.post(f"{API}/chat/messages", headers={"X-Session-Id": session_id},
                           json={"message": message, "conversation_id": conversation_id})

    send.queries = queries
    yield send
    app.dependency_overrides.pop(get_llm, None)


def test_information_question_reads_whole_passages_without_tools(ask):
    llm = ScriptedLLM("La mensualité est de 667 TND, à titre indicatif [1].")
    body = ask(llm, "Combien coûte la licence cybersécurité ?").json()
    (messages, tools, max_tokens), = llm.calls
    assert tools is None and max_tokens == settings.chat_max_tokens
    assert "667 TND par mois" in messages[0]["content"]  # au-delà de l'ancienne coupure à 700 caractères
    assert "TOOL USAGE" not in messages[0]["content"] and "(IIT)" in messages[0]["content"]
    assert body["reply"].endswith("[1].") and [s["ref"] for s in body["sources"]] == [1]
    assert ask.queries == [("Combien coûte la licence cybersécurité ?", settings.rag_answer_passages)]


def test_invented_figure_is_still_removed(ask):
    reply = ask(ScriptedLLM("Cela coûte 98765 TND [1]."), "Combien coûte la licence cybersécurité ?").json()["reply"]
    assert "98765" not in reply and "montant à confirmer" in reply


@pytest.mark.parametrize("bad", [LOOP, "[2]", "您好 la licence", LLMBadOutput("ValueError")])
def test_unusable_text_is_retried_then_the_official_passage_is_quoted(ask, bad):
    question = "Quel est le paiement mensuel possible ?"
    assert ask(ScriptedLLM(bad, "Oui, 667 TND par mois [1]."), question).json()["reply"].startswith("Oui")
    body = ask(ScriptedLLM(bad, bad), question).json()
    assert "667 TND par mois" in body["reply"] and body["sources"][0]["ref"] == 1


def test_model_outage_is_reported(ask):
    r = ask(ScriptedLLM(LLMUnavailable("ConnectError")), "Combien coûte la licence ?")
    assert r.status_code == 503 and r.json()["code"] == "LLM_UNAVAILABLE"


def test_dialect_question_is_answered_in_french_and_explained_once(ask, monkeypatch):
    monkeypatch.setattr(settings, "dialect_mode", "llm")
    llm = ScriptedLLM("Combien coûte la licence cybersécurité ?", "Elle coûte 5670 TND par an [1].")
    body = ask(llm, "9adech yeklef el licence cybersécurité ?").json()
    assert body["language"] == "arabizi" and body["reply"].endswith(FRENCH_REPLY_NOTE["arabizi"])
    assert "Question d'origine : 9adech" in llm.calls[1][0][-1]["content"]
    llm = ScriptedLLM("Quels sont les frais d'inscription ?", "Les frais sont inclus [1].")
    again = ask(llm, "w 9adech les frais d'inscription ?", body["conversation_id"]).json()
    assert FRENCH_REPLY_NOTE["arabizi"] not in again["reply"]
    assert FRENCH_REPLY_NOTE["arabizi"] not in json.dumps(llm.calls[1][0], ensure_ascii=False)  # ni dans l'historique lu


def test_lexicon_translates_without_calling_the_model(ask):
    llm = ScriptedLLM("Elle coûte 5670 TND par an [1].")  # une seule réponse prévue : un seul appel
    assert "5670" in ask(llm, "9adech yeklef el licence cybersécurité ?").json()["reply"]
    assert ask.queries[0][0] == "combien coûter licence cybersécurité ?"


def test_same_language_reply_can_be_kept(ask, monkeypatch):
    monkeypatch.setattr(settings, "dialect_mode", "llm")
    monkeypatch.setattr(settings, "chat_dialect_reply", "same")
    llm = ScriptedLLM("Combien coûte la licence ?", "El licence b 5670 TND [1].")
    assert ask(llm, "9adech yeklef el licence ?").json()["reply"] == "El licence b 5670 TND [1]."
    assert "respond in Arabizi" in llm.calls[1][0][0]["content"]


def test_agent_keeps_personal_questions_and_recovers_from_a_bad_reply(ask):
    llm = ScriptedLLM(LOOP, "Quelle est votre section de bac ?")
    assert ask(llm, "Je suis perdu, aide-moi à choisir ma voie").json()["reply"] == "Quelle est votre section de bac ?"
    assert llm.calls[0][1] and llm.calls[1][1] is None  # deuxième essai sans outils
    assert ask(ScriptedLLM(LLMBadOutput("x", 500), LOOP), "Je suis perdu, aide-moi").json()["reply"] == NO_ANSWER


@pytest.mark.parametrize("message, direct", [
    ("Combien coûte la licence cybersécurité ?", True),
    ("Comment s'inscrire en architecture à l'ISA ?", True),
    ("Y a-t-il un foyer pour les étudiants ?", True),
    ("Je veux me préinscrire", False),
    ("Où en est mon dossier ?", False),
    ("Quelle formation me conseillez-vous ?", False),
    ("J'ai un bac math avec 13, quelle licence choisir ?", False),
    ("Bonjour, comment ça va ?", False),
    ("Je suis perdu, je fais quoi ?", False),
    ("merci beaucoup pour votre aide", False),
])
def test_which_questions_go_to_the_documents(message, direct):
    assert wants_information(message, message) is direct


def test_real_evaluation_questions_go_to_the_documents():
    """Questions du banc RAG, avec la traduction par le lexique pour le dialecte."""
    folder = Path(__file__).resolve().parents[2] / "llm-eval" / "rag"
    questions = [json.loads(line) for name in ("questions", "questions_ecoles", "questions_dialecte")
                 for line in (folder / f"{name}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    french = {q["question"]: q["question"] if detect_language(q["question"]) == "fr" else to_french(q["question"])
              for q in questions}
    missed = [q["id"] for q in questions if not wants_information(q["question"], french[q["question"]])]
    assert len(missed) <= len(questions) * 0.1, missed


def test_short_follow_up_is_searched_with_the_previous_question():
    history = [{"role": "user", "content": "Parlez-moi de la licence cybersécurité"}, {"role": "assistant", "content": "…"}]
    assert with_context("et combien ça coûte ?", history) == "Parlez-moi de la licence cybersécurité et combien ça coûte ?"
    assert with_context("et à l'ISB ?", history) == "et à l'ISB ?"
    assert with_context("et combien ça coûte ?", []) == "et combien ça coûte ?"


class Neighbours(SemanticSearchService):
    def __init__(self, *chunks):
        super().__init__(None)
        self.chunks = {(c.document_id, c.chunk_index): c for c in chunks}

    def _fetch_neighbours(self, keys):
        return [self.chunks[k] for k in keys if k in self.chunks]


def _chunk(index, text, **metadata):
    return RagChunk(corpus="iit", chunk_id=f"n{index}", document_id="d", chunk_index=index, content_text=text,
                    chunk_metadata=metadata)


def test_short_passage_is_completed_by_its_neighbours():
    conditions = replace(_passage("n1", "Bourse : valable un an."), document_id="d", index=1)
    search = Neighbours(_chunk(0, "Excellence, aide sociale."), _chunk(2, "Dépôt du dossier en ligne."))
    assert [p.text for p in search.with_neighbours([conditions])] == [
        "Excellence, aide sociale.\nBourse : valable un an.\nDépôt du dossier en ligne."]
    # un voisin déjà donné ne revient pas comme passage à part
    first = replace(_passage("n0", "Excellence, aide sociale."), document_id="d", index=0)
    assert len(search.with_neighbours([conditions, first])) == 1


def test_hidden_or_long_neighbours_are_not_added():
    passage = replace(_passage("n1", "Bourse."), document_id="d", index=1)
    for hidden in ({"expires_at": "2020-01-01"}, {"archived": True}, {"status": "draft"}):
        assert Neighbours(_chunk(0, "Ancien texte.", **hidden)).with_neighbours([passage]) == [passage]
    assert Neighbours(_chunk(0, "x" * 2000)).with_neighbours([passage]) == [passage]
    long = replace(passage, text="y" * 2000)
    assert Neighbours(_chunk(0, "Court.")).with_neighbours([long]) == [long]


def test_neighbours_are_read_in_the_database(db):
    db.add(RagChunk(corpus="iit", chunk_id="v0", document_id="doc-v", chunk_index=0, content_text="Liste des bourses.",
                    chunk_metadata={}, embedding=[0.0] * 768, embedding_model="test"))
    db.flush()
    passage = replace(_passage("v1", "Conditions."), document_id="doc-v", index=1)
    assert SemanticSearchService(db).with_neighbours([passage])[0].text == "Liste des bourses.\nConditions."
    db.rollback()


def test_text_budget_is_shared_between_passages():
    passages = [_passage("a", "mot " * 100), _passage("b", "mot " * 100), _passage("c", "mot " * 100)]
    parts = excerpts(passages, 700)
    assert len(parts) == 2 and parts[0].startswith("[1]") and parts[1].endswith("…")


def test_missing_citation_is_added_only_when_the_passage_says_it():
    passages = [_passage("a", "Le foyer universitaire accueille gratuitement les étudiantes boursières de Sfax.")]
    said = "Le foyer accueille gratuitement les étudiantes boursières."
    assert add_missing_source(said, passages) == said + " [1]"
    other = "La piscine olympique ouvre chaque matin aux étudiants étrangers."
    assert add_missing_source(other, passages) == other
    assert add_missing_source("Déjà cité [1].", passages) == "Déjà cité [1]."


def test_citations_have_one_form():
    assert tidy_citations("[V1] Le foyer est gratuit.") == "Le foyer est gratuit. [1]"
    assert tidy_citations("Accrédité ENAEE [Voir l'extrait 6].") == "Accrédité ENAEE [6]."
    assert tidy_citations("[1] [2] Frais inclus [2].") == "Frais inclus [2]. [1]"
    assert tidy_citations("Frais de 667 TND [1].") == "Frais de 667 TND [1]."


def test_catalogue_gives_only_the_programs_of_the_question(db):
    lines = catalogue_lines(db, "Combien coûte la prépa ?") + catalogue_lines(db, "Quelles formations proposez-vous ?")
    assert lines and all(line.startswith("- ") for line in lines)
    assert catalogue_lines(db, "Y a-t-il une piscine ?") == []


def test_broken_text_detection():
    assert is_broken("") and is_broken("[1] .") and is_broken(LOOP)
    assert not is_broken("Oui.") and not is_broken("Les frais sont de 667 TND par mois [1].")
    assert not is_broken("\n".join(f"- Licence numéro {i} : {300 + i} TND, durée de {i} ans" for i in range(3, 15)))
    assert end_cleanly("Première phrase complète. Deuxième phrase cou") == "Première phrase complète."


def test_client_limits_the_length_and_recognises_bad_output(monkeypatch):
    sent = []

    def post(answer):
        def fake(url, **kwargs):
            sent.append(kwargs["json"])
            return httpx.Response(answer[0], json=answer[1], request=httpx.Request("POST", url))
        return fake

    llm = LLMClient("openai")
    ok = {"choices": [{"message": {"content": "Bonjour"}, "finish_reason": "length"}]}
    monkeypatch.setattr(httpx, "post", post((200, ok)))
    assert llm.chat([]).truncated and llm.limited(50).chat([]).content == "Bonjour"
    assert [s["max_tokens"] for s in sent] == [settings.llm_max_tokens, 50]
    for answer in ((500, {}), (200, {"choices": [{"message": {"content": ""}}]})):
        monkeypatch.setattr(httpx, "post", post(answer))
        with pytest.raises(LLMBadOutput):
            llm.chat([])
    monkeypatch.setattr(httpx, "post", post((429, {})))
    with pytest.raises(LLMUnavailable) as error:
        llm.chat([])
    assert not isinstance(error.value, LLMBadOutput)
