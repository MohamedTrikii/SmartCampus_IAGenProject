"""Metadata construction and ChromaDB-compatible conversion."""

from __future__ import annotations

import json
from typing import Any


REQUIRED_CHUNK_FIELDS = (
    "document_id",
    "chunk_id",
    "chunk_index",
    "total_chunks",
    "title",
    "url",
    "doc_type",
    "language",
    "source_date",
    "content_hash",
    "scraped_at",
    "section_title",
    "token_count",
)


def chroma_scalar(value: Any) -> str | int | float | bool | None:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def build_chunk_metadata(
    document: dict[str, Any],
    chunk_id: str,
    chunk_index: int,
    total_chunks: int,
    section_title: str | None,
    token_count: int,
) -> dict[str, Any]:
    metadata = {
        key: chroma_scalar(value)
        for key, value in document.items()
        if key not in {"text", "document_id"}
    }
    metadata.update(
        {
            "document_id": document["document_id"],
            "chunk_id": chunk_id,
            "chunk_index": chunk_index,
            "total_chunks": total_chunks,
            "section_title": section_title,
            "token_count": token_count,
        }
    )
    for field in REQUIRED_CHUNK_FIELDS:
        metadata.setdefault(field, None)
    return metadata


def to_chroma_metadata(chunk: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Return only Chroma-supported scalar metadata values."""
    return {
        key: value
        for key, value in chunk.items()
        if key not in {"text", "chunk_id"}
        and isinstance(value, (str, int, float, bool))
    }
