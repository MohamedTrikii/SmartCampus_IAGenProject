"""Jeu de test du RAG (SA-57) et fonctions de notation du banc (SA-58, llm-eval/rag_eval.py)."""

import importlib.util
import json
from collections import Counter
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
QUESTIONS = REPO / "llm-eval" / "rag" / "questions.jsonl"
SCHOOL_QUESTIONS = REPO / "llm-eval" / "rag" / "questions_ecoles.jsonl"
CHUNKS = REPO / "data" / "processed" / "iit_documents_chunked.jsonl"
SCHOOL_CHUNKS = REPO / "data" / "processed" / "ecoles_documents_chunked.jsonl"


def _load(path):
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


@pytest.fixture(scope="module")
def rag_eval():
    spec = importlib.util.spec_from_file_location("rag_eval", REPO / "llm-eval" / "rag_eval.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_each_topic_is_asked_in_the_three_languages():
    questions = _load(QUESTIONS)
    assert len({q["id"] for q in questions}) == len(questions)
    languages = Counter(q["topic"] for q in questions)
    assert set(languages.values()) == {3}
    for topic in languages:
        assert {q["language"] for q in questions if q["topic"] == topic} == {"fr", "tn", "arabizi"}
    assert any(not q["answerable"] for q in questions), "il faut des questions sans réponse dans le corpus"


@pytest.mark.parametrize("questions,corpus", [(QUESTIONS, CHUNKS), (SCHOOL_QUESTIONS, SCHOOL_CHUNKS)])
def test_every_answerable_question_has_its_answer_in_the_corpus(rag_eval, questions, corpus):
    chunks = _load(corpus)
    for question in _load(questions):
        gold = [c for c in chunks if rag_eval.is_gold(c, question)]
        if question["answerable"]:
            assert gold, f"{question['id']} : aucun passage du corpus ne contient la réponse"
            assert question["expected_facts"], question["id"]
            # les faits attendus sont copiés des passages sources, jamais inventés (au moins une variante française)
            text = " ".join(c["text"] for c in chunks if c["url"] in question["source_urls"]).lower()
            for group in question["expected_facts"]:
                assert any(alt.lower() in text for alt in group), (question["id"], group)
        else:
            assert not question["source_urls"] and not question["expected_facts"]


def test_scoring_helpers(rag_eval):
    assert rag_eval.facts_ok("Il faut un dossier puis un entretien.", [["dossier"], ["entretien", "مقابلة"]])
    assert not rag_eval.facts_ok("Il faut un dossier.", [["dossier"], ["entretien"]])
    assert rag_eval.invented_amounts("Les frais sont de 667 DT.", "Frais national 667DT/9 mois*") == []
    assert rag_eval.invented_amounts("Comptez 1 200 DT par an.", "Frais national 667DT/9 mois*") == ["1 200 DT"]
    assert rag_eval.invented_amounts("Comptez 900 €.", "") == ["900 €"]
    assert rag_eval.lang_consistent("Bonjour, la licence dure trois ans.", "fr")
    assert not rag_eval.lang_consistent("", "fr")
