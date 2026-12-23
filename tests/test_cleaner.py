from src.cleaner import clean_records, clean_text


def test_clean_text_removes_markup_noise_and_preserves_french_accents():
    cleaned, details = clean_text(
        "<p>  Étudiants   internationaux </p>\n\nCopyright by IIT Developers © All rights reserved.",
        set(),
    )

    assert cleaned == "Étudiants internationaux"
    assert details["html_tags_removed"] == 2
    assert details["removed_line_count"] == 1


def test_clean_records_deduplicates_content_and_retains_source_urls():
    records = [
        {
            "url": "https://iit.tn/programme-a/",
            "title": "Programme A",
            "text": "Formation en ingénierie.",
            "content_hash": "same-hash",
            "doc_type": "html",
        },
        {
            "url": "https://iit.tn/programme-b/",
            "title": "Programme B",
            "text": "Formation en ingénierie.",
            "content_hash": "same-hash",
            "doc_type": "html",
        },
    ]

    documents, report = clean_records(records)

    assert len(documents) == 1
    assert "https://iit.tn/programme-a/" in documents[0]["source_urls_json"]
    assert "https://iit.tn/programme-b/" in documents[0]["source_urls_json"]
    assert report["duplicate_records_removed"] == 1


def test_clean_text_removes_repeated_html_blocks_but_keeps_first_copy():
    card = (
        "Équipe pédagogique\nDépartement informatique\n"
        "Une description suffisamment longue pour identifier une carte répétée."
    )
    text = f"{card}\n{card}"

    cleaned, details = clean_text(text, set(), "html")

    assert cleaned == card
    assert details["repeated_blocks_removed"] == 1


def test_clean_text_removes_about_breadcrumb_before_matching_title():
    cleaned, details = clean_text(
        "À propos\nGénie Civil\nLe contenu de la formation est détaillé ici.",
        set(),
        "html",
        "Génie Civil",
    )

    assert cleaned == "Génie Civil\nLe contenu de la formation est détaillé ici."
    assert details["removed_lines"] == ["À propos"]
