"""Aucun chiffre officiel inventé n'est affiché au candidat (montant, moyenne, date, téléphone)."""
import json
from types import SimpleNamespace

import pytest

from app.domain.grounding import NOTES, PLACEHOLDERS, remove_invented_figures
from app.llm.client import LLMResult, ToolCall
from app.services.rag_answer import RagAnswerService
from scripts.ingest_rag import DEFAULT_INPUTS, load_corpus
from tests.test_agent_chat import restore_llm, send, use  # noqa: F401
from tests.test_agent_graph import ScriptedLLM
from tests.test_rag_chat import _passage

SOURCES = ("Frais national 667DT/9 mois. Inscription : 1 200 DT. Moyenne supérieure à 12. Date limite : 15 Septembre. "
           'Tél 74 248 222. {"montant": "450", "creneau": "2026-10-01T09:00"}. 14 partenaires.')


@pytest.mark.parametrize("reply", [
    "La licence coûte 667 DT par mois.", "Comptez 667,000 DT.", "L'inscription est de 1.200 dinars.", "Il reste 450 DT.",
    "Il faut 12/20.", "Avant le 15 septembre 2026.", "Rendez-vous le 1er octobre 2026 (01/10/2026).",
    "Appelez le +216 74248222.", "En 3 ans, 180 crédits, niveau L3, année 2026-2027, ouvert 24/7.",
    "Avec votre moyenne de 15/20 et votre budget de 3000 DT…",  # donnés par le candidat
])
def test_figures_found_in_the_sources_are_kept(reply):
    checked = remove_invented_figures(reply, SOURCES, "j'ai 15 de moyenne et 3000 dinars", "fr")
    assert checked.text == reply and checked.removed == ()


@pytest.mark.parametrize("reply,kind,figure", [
    ("La licence coûte 900 DT par mois.", "amount", "900"), ("Comptez entre 3000 et 5000 DT.", "amount", "5000"),
    ("القراية ب 900 دينار", "amount", "900"),
    ("Il faut 14/20.", "grade", "14"),  # « 14 partenaires » n'est pas une moyenne
    ("La rentrée est le 20 septembre.", "date", "20 sep"), ("Le 01/10/2031.", "date", "2031"),
    ("Appelez le 71 111 222.", "phone", "111"),
])
def test_invented_figures_are_removed_and_the_candidate_is_told(reply, kind, figure):
    checked = remove_invented_figures(reply, SOURCES, "", "fr")
    assert figure not in checked.text and PLACEHOLDERS[kind] in checked.text
    assert checked.text.endswith(NOTES["fr"]) and len(checked.removed) == 1


def test_no_official_passage_contradicts_itself():
    """Un texte officiel recopié mot pour mot n'est jamais modifié."""
    for chunk in load_corpus(DEFAULT_INPUTS):
        assert remove_invented_figures(chunk["text"], chunk["text"], "", "fr").removed == (), chunk["url"]


def test_chat_hides_an_invented_fee_and_keeps_the_catalogue_one(client, session_id):
    use(ScriptedLLM(LLMResult("La licence coûte 98765 DT.", "qwen", 1)))
    r = send(client, session_id, "Combien coûte la licence ?")
    assert "98765" not in r.json()["reply"] and r.json()["reply"].endswith(NOTES["fr"])
    assert set(r.json()) == {"conversation_id", "message_id", "reply", "language"}  # contrat de l'API inchangé
    history = client.get(f"/api/v1/chat/conversations/{r.json()['conversation_id']}/messages",
                         headers={"X-Session-Id": session_id}).json()
    assert "98765" not in json.dumps(history)  # ni affiché, ni enregistré


def test_chat_accepts_a_figure_read_in_a_tool_result(client, session_id, monkeypatch):
    from app.agent.registry import RegistryExecutor
    from app.agent.graph import ToolOutcome

    monkeypatch.setattr(RegistryExecutor, "execute", lambda *_: ToolOutcome('{"montant": "4321", "devise": "TND"}'))
    use(ScriptedLLM(LLMResult("", "qwen", 1, [ToolCall("c1", "search_programs", {})]),
                    LLMResult("Les frais sont de 4 321 TND.", "qwen", 1)))
    assert send(client, session_id, "quels sont les frais ?").json()["reply"] == "Les frais sont de 4 321 TND."


def test_rag_answer_with_an_invented_fee_is_not_reliable():
    search = SimpleNamespace(search=lambda *_args, **_kwargs: [_passage("c1", "Frais national 667DT/9 mois*")])

    def answer(text):
        llm = SimpleNamespace(chat=lambda *_args, **_kwargs: SimpleNamespace(content=text))
        return RagAnswerService(search, llm).answer("Quels sont les frais ?")

    assert answer("667 DT par mois [1].").has_reliable_answer
    wrong = answer("800 DT par mois [1].")
    assert not wrong.has_reliable_answer and "800" not in wrong.answer
