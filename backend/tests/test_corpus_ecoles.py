"""Documents de l'ISB, de l'ISA et de 2I2S pour le chatbot : collecte, nettoyage, fichiers livrés."""
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.scraping.corpus import clean_html, clean_text, collect_documents
from app.scraping.extractor import parse_page
from app.scraping.fetcher import SiteCrawler
from app.scraping.sources import get_site
from scripts.collect_corpus import collect
from scripts.ingest_rag import DEFAULT_INPUTS, SCHOOLS_INPUT, load_chunks, load_corpus

FIXTURES = Path(__file__).parent / "fixtures" / "sites"
NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)


def _real(path: str) -> str:
    return (FIXTURES / path).read_text(encoding="utf-8")


def _site(pages: dict[str, str]):
    return lambda url: (200, pages[url]) if url in pages else (404, "")


def _text(url: str, html: str) -> str:
    return clean_text(parse_page(url, clean_html(html)).text)


def test_only_menu_pages_are_collected_and_named_after_their_school():
    pages = {"https://2i2s.tn/": _real("2i2s/reel/accueil.html"),
             "https://2i2s.tn/admission/bourse/": _real("2i2s/reel/bourse.html"),
             "https://2i2s.tn/public/admission/bourse/": _real("2i2s/reel/bourse.html")}
    crawler = SiteCrawler(get_site("2I2S"), _site(pages))
    [document] = collect_documents(crawler, NOW)
    assert document["url"] == "https://2i2s.tn/admission/bourse/"
    assert document["title"] == "Bourses et aides financières — 2I2S"
    assert document["institution"] == "2I2S" and document["scraped_at"] == NOW.isoformat()
    assert any("réponse 404" in error for error in crawler.errors)  # les autres pages du menu sont signalées
    assert not any("assistant-ia" in error for error in crawler.errors)  # jamais demandée


def test_placeholder_phone_of_2i2s_is_never_given_to_a_candidate():
    html = _real("2i2s/reel/bourse.html")
    assert "74 000 000" in html
    text = _text("https://2i2s.tn/admission/bourse/", html)
    assert "000 000" not in text
    assert "contactez le service scolarité via le" in text
    assert "contact@2i2s.tn" in text  # la vraie adresse reste
    assert "Déposez votre pré-inscription en ligne" not in text  # bandeau répété sur chaque page


def test_animated_counters_of_isb_give_their_real_value():
    lines = _text("https://isb.tn/isb/", _real("isb/reel/a-propos.html")).splitlines()
    assert lines[lines.index("Partenariats professionnels") + 2] == "100"
    assert "0" not in lines


def test_technical_leftovers_are_removed_and_bold_words_do_not_cut_sentences():
    html = """<html><body><main><h1>Centre</h1><!-- À coller dans
      le champ --><p>La <strong>vie étudiante</strong> commence
      dès la rentrée.</p><p>.isb-visits__list li{margin-bottom:2px;}</p><p>Copier la réponse</p>
      <div class="eael-img-accordion"><p>Une autre formation</p></div></main></body></html>"""
    assert _text("https://isb.tn/pcp/", html) == "Centre\nLa vie étudiante commence dès la rentrée."


def test_nothing_is_returned_when_a_site_is_unreadable():
    with pytest.raises(RuntimeError, match="2I2S"):
        collect(["2I2S"], lambda _url: (0, "ConnectError"))


def test_delivered_passages_are_official_pages_of_the_three_schools():
    chunks = load_chunks(SCHOOLS_INPUT)
    assert set(Counter(c["institution"] for c in chunks)) == {"ISB", "ISA", "2I2S"}
    for chunk in chunks:
        assert chunk["title"].endswith(f"— {chunk['institution']}")
        assert chunk["url"].startswith(f"https://{chunk['institution'].lower()}.tn/")
    text = "\n".join(c["text"] for c in chunks)
    for forbidden in ("000 000", "Copier la réponse", "IBAN", "{", "/public/"):
        assert forbidden not in text


def test_all_files_are_loaded_together_without_duplicate_passages(tmp_path):
    chunks = load_corpus(DEFAULT_INPUTS)
    assert len(chunks) == sum(len(load_chunks(path)) for path in DEFAULT_INPUTS)
    assert {c.get("institution") for c in chunks} == {None, "ISB", "ISA", "2I2S"}  # None = corpus de l'IIT

    copy = tmp_path / "copie.jsonl"
    copy.write_text(json.dumps(chunks[0], ensure_ascii=False) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="across input files"):
        load_corpus([*DEFAULT_INPUTS, copy])
    with pytest.raises(ValueError, match="No input file"):
        load_corpus([])
