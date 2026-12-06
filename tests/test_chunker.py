import tiktoken

from src.chunker import chunk_document


def test_chunks_preserve_heading_and_respect_token_limit():
    encoding = tiktoken.get_encoding("cl100k_base")
    text = (
        "# Admissions\n"
        "Les candidats doivent présenter un dossier complet avant la date limite. "
        "Les pièces demandées comprennent les relevés de notes et une copie du diplôme.\n\n"
        "## Conditions\n"
        "La commission examine chaque candidature selon les critères publiés. "
        "Les résultats sont communiqués aux candidats après vérification."
    )
    document = {
        "document_id": "doc-1",
        "title": "Admissions",
        "text": text,
        "url": "https://iit.tn/admissions/",
        "doc_type": "html",
        "content_hash": "hash",
    }

    chunks = chunk_document(
        document,
        chunk_size=20,
        max_chunk_size=20,
        chunk_overlap=3,
        min_chunk_size=1,
    )

    assert len(chunks) > 1
    assert all(0 < chunk["token_count"] <= 20 for chunk in chunks)
    assert all(chunk["token_count"] == len(encoding.encode(chunk["text"])) for chunk in chunks)
    assert all(chunk["section_title"] in {"Admissions", "Conditions"} for chunk in chunks)
    assert all(chunk["chunk_index"] == index for index, chunk in enumerate(chunks))
    assert all(chunk["total_chunks"] == len(chunks) for chunk in chunks)


def test_short_document_still_produces_a_nonempty_chunk():
    document = {
        "document_id": "doc-short",
        "title": "Contact",
        "text": "Contact : info@iit.tn",
        "url": "https://iit.tn/contact/",
    }

    chunks = chunk_document(document, min_chunk_size=40)

    assert len(chunks) == 1
    assert chunks[0]["text"] == "Contact : info@iit.tn"


def test_duplicate_chunks_merge_source_metadata():
    from src.chunker import chunk_documents

    documents = [
        {
            "document_id": "doc-a",
            "title": "Programme A",
            "text": "Conditions d'admission identiques.",
            "url": "https://iit.tn/a/",
        },
        {
            "document_id": "doc-b",
            "title": "Programme B",
            "text": "Conditions d'admission identiques.",
            "url": "https://iit.tn/b/",
        },
    ]

    chunks, report = chunk_documents(documents)

    assert len(chunks) == 1
    assert report["duplicate_chunks_removed"] == 1
    assert "doc-a" in chunks[0]["source_document_ids_json"]
    assert "doc-b" in chunks[0]["source_document_ids_json"]
