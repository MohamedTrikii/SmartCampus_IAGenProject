"""Lexique tunisien / Arabizi → français (app/llm/derja.py)."""
import pytest

from app.core.config import settings
from app.llm.client import LLMClient, LLMResult, get_llm
from app.llm.derja import to_french, vocabulary, vocabulary_note
from app.llm.language import detect_language
from app.main import app
from app.services.rag_answer import search_query


@pytest.mark.parametrize(("question", "expected"), [
    ("chnowa el far9 bin el prepa w el licence ?", "quoi différence entre prepa licence ?"),
    ("قداش تخلص في الليسانس، متاع الريزو؟", "combien payer licence ، réseaux ؟"),
    ("n7eb na3mel préinscription, kifech ?", "je veux faire préinscription , comment ?"),
    ("كيفاش نسجلو للهندسة؟", "comment s'inscrire ingénieur ؟"),
])
def test_common_questions(question, expected):
    assert to_french(question) == expected


@pytest.mark.parametrize("variants", [
    "kifech kifach kifesh kifeh", "nheb n7eb n7ib", "chnowa chnoua chnoowa", "9adech qadech 9addech b9adech", "3lech 3lach",
    "شنوة شنية", "قداش بقداش وقداش",
])
def test_spelling_variants_have_the_same_meaning(variants):
    assert len({to_french(word) for word in variants.split()}) == 1


def test_names_and_french_words_are_kept():
    assert to_french("win el ISB fi Sfax ?") == "où ISB Sfax ?"
    french = "Quelle est la fiche de la licence Big Data, et que faut-il faire pour la famille ?"
    assert vocabulary(french) == {} and vocabulary_note(french) == ""


def test_vocabulary_gives_the_meaning_of_known_words_only():
    assert vocabulary("9adech yeklef el licence xyzt ?") == {"9adech": "combien", "yeklef": "coûter"}


def test_arabic_comma_does_not_hide_a_tunisian_word():
    assert detect_language("نجم، ندخل للبريبا") == "tn"


class NoLLM:
    def chat(self, *_args, **_kwargs):
        pytest.fail("aucun appel au LLM attendu")


def test_lexicon_mode_searches_without_calling_the_llm(monkeypatch):
    monkeypatch.setattr(settings, "dialect_mode", "lexique")
    assert search_query("9adech yeklef el licence fel ISB ?", NoLLM()) == "combien coûter licence ISB ?"
    assert search_query("aslema labes", NoLLM()) == "aslema labes"


@pytest.mark.parametrize(("mode", "expected"), [("lexique", True), ("llm", False)])
def test_chat_prompt_contains_the_vocabulary_only_in_lexicon_mode(client, session_id, monkeypatch, mode, expected):
    monkeypatch.setattr(settings, "dialect_mode", mode)
    prompts = []

    class Spy(LLMClient):
        def chat(self, messages, tools=None, temperature=None):
            prompts.append(messages[0]["content"])
            return LLMResult("ok", "espion", 0)

    app.dependency_overrides[get_llm] = lambda: Spy("fake")
    r = client.post("/api/v1/chat/messages", json={"message": "9adech yeklef el licence ?"}, headers={"X-Session-Id": session_id})
    app.dependency_overrides.pop(get_llm, None)
    assert r.status_code == 200
    assert ("9adech = combien" in prompts[-1]) is expected
