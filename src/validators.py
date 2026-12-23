"""Output validation for JSONL, chunk metadata, and token limits."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse
from typing import Any

import tiktoken

from src.metadata import REQUIRED_CHUNK_FIELDS


def is_valid_url(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def validate_jsonl(path: Path) -> int:
    count = 0
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                raise ValueError(f"Blank JSONL line at {path}:{line_number}")
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON at {path}:{line_number}: {error}") from error
            if not isinstance(value, dict):
                raise ValueError(f"JSONL record is not an object at {path}:{line_number}")
            count += 1
    return count


def validate_documents(documents: list[dict[str, Any]]) -> None:
    ids: set[str] = set()
    for document in documents:
        document_id = document.get("document_id")
        if not isinstance(document_id, str) or not document_id:
            raise ValueError("Cleaned document has no document_id")
        if document_id in ids:
            raise ValueError(f"Duplicate document_id: {document_id}")
        ids.add(document_id)
        if not isinstance(document.get("text"), str) or not document["text"].strip():
            raise ValueError(f"Document {document_id} has empty text")


def validate_chunks(
    chunks: list[dict[str, Any]],
    documents: list[dict[str, Any]],
    max_chunk_size: int,
    tokenizer: str,
) -> None:
    encoding = tiktoken.get_encoding(tokenizer)
    document_ids = {document["document_id"] for document in documents}
    chunk_ids: set[str] = set()
    chunk_texts: set[str] = set()

    for chunk in chunks:
        missing_fields = [field for field in REQUIRED_CHUNK_FIELDS if field not in chunk]
        if missing_fields:
            raise ValueError(f"Chunk is missing metadata fields: {missing_fields}")
        if not isinstance(chunk.get("text"), str) or not chunk["text"].strip():
            raise ValueError(f"Chunk {chunk.get('chunk_id')} has empty text")
        if chunk.get("document_id") not in document_ids:
            raise ValueError(f"Chunk refers to unknown document {chunk.get('document_id')}")

        chunk_id = chunk.get("chunk_id")
        if not isinstance(chunk_id, str) or not chunk_id or chunk_id in chunk_ids:
            raise ValueError(f"Missing or duplicate chunk_id: {chunk_id}")
        chunk_ids.add(chunk_id)

        normalized = " ".join(chunk["text"].split()).casefold()
        if normalized in chunk_texts:
            raise ValueError(f"Duplicate chunk text: {chunk_id}")
        chunk_texts.add(normalized)

        if chunk.get("url") is not None and not is_valid_url(chunk["url"]):
            raise ValueError(f"Chunk has invalid source URL: {chunk['url']}")
        actual_token_count = len(encoding.encode(chunk["text"]))
        if chunk.get("token_count") != actual_token_count:
            raise ValueError(f"Incorrect token_count for chunk {chunk_id}")
        if actual_token_count > max_chunk_size:
            raise ValueError(
                f"Chunk {chunk_id} has {actual_token_count} tokens; "
                f"configured maximum is {max_chunk_size}"
            )
