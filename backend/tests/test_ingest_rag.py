import json

import pytest

from scripts.ingest_rag import (
    VECTOR_DIMENSION,
    build_database_rows,
    load_chunks,
)


def test_load_chunks_reads_valid_jsonl_and_rejects_duplicate_ids(tmp_path):
    path = tmp_path / "chunks.jsonl"
    chunk = {
        "chunk_id": "chunk-1",
        "document_id": "document-1",
        "chunk_index": 0,
        "text": "Conditions d'admission.",
        "title": "Admissions",
        "url": "https://iit.tn/admissions/",
    }
    path.write_text(
        json.dumps(chunk, ensure_ascii=False) + "\n"
        + json.dumps(chunk, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Duplicate chunk_id"):
        load_chunks(path)


def test_build_database_rows_preserves_metadata_and_validates_vector_dimension():
    chunk = {
        "chunk_id": "chunk-1",
        "document_id": "document-1",
        "chunk_index": 0,
        "text": "Conditions d'admission.",
        "title": "Admissions",
        "url": "https://iit.tn/admissions/",
    }
    embedding = [1.0] + [0.0] * (VECTOR_DIMENSION - 1)

    [row] = build_database_rows(
        [chunk],
        [embedding],
        model_name="intfloat/multilingual-e5-base",
        corpus="iit",
    )

    assert row["content_text"] == chunk["text"]
    assert row["chunk_metadata"]["url"] == chunk["url"]
    assert row["embedding_model"] == "intfloat/multilingual-e5-base"
    assert len(row["embedding"]) == VECTOR_DIMENSION

    with pytest.raises(ValueError, match="dimensional"):
        build_database_rows(
            [chunk],
            [[1.0, 0.0]],
            model_name="model",
            corpus="iit",
        )
