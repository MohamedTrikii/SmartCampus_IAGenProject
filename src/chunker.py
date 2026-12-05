"""Token-aware, section-preserving document chunking."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import tiktoken

from src.inspect_data import normalize_for_comparison
from src.metadata import build_chunk_metadata


@dataclass(frozen=True)
class Section:
    title: str
    heading: str | None
    body: str


def _is_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if re.match(r"^#{1,6}\s+\S", stripped):
        return True
    if stripped.startswith(("-", "*", "•")) or re.match(r"^\d+[.)]\s", stripped):
        return False
    if len(stripped) > 100:
        return False
    if stripped.endswith(":") and len(stripped.split()) <= 12:
        return True
    letters = [character for character in stripped if character.isalpha()]
    if len(letters) >= 3 and sum(character.isupper() for character in letters) / len(letters) >= 0.8:
        return True
    return stripped.istitle() and len(stripped.split()) <= 8


def _sections(text: str, document_title: str) -> list[Section]:
    sections: list[Section] = []
    current_title = document_title or "Document"
    current_heading: str | None = None
    body_lines: list[str] = []

    def flush() -> None:
        body = "\n".join(body_lines).strip()
        if body:
            sections.append(Section(current_title, current_heading, body))

    for line in text.splitlines():
        if _is_heading(line):
            flush()
            heading = re.sub(r"^#{1,6}\s+", "", line.strip())
            current_title = heading.rstrip(":").strip()
            current_heading = heading
            body_lines.clear()
        else:
            body_lines.append(line)
    flush()
    if not sections and text.strip():
        sections.append(Section(document_title or "Document", None, text.strip()))
    return sections


def _token_count(text: str, encoding: tiktoken.Encoding) -> int:
    return len(encoding.encode(text))


def _split_at(text: str, pattern: re.Pattern[str]) -> list[str] | None:
    matches = list(pattern.finditer(text))
    if not matches:
        return None
    pieces: list[str] = []
    start = 0
    for match in matches:
        boundary = match.end()
        if boundary > start:
            pieces.append(text[start:boundary])
        start = boundary
    if start < len(text):
        pieces.append(text[start:])
    return [piece for piece in pieces if piece]


def _split_by_characters(
    text: str, max_tokens: int, encoding: tiktoken.Encoding
) -> list[str]:
    pieces: list[str] = []
    start = 0
    while start < len(text):
        low = start + 1
        high = len(text)
        best = low
        while low <= high:
            middle = (low + high) // 2
            if _token_count(text[start:middle], encoding) <= max_tokens:
                best = middle
                low = middle + 1
            else:
                high = middle - 1
        pieces.append(text[start:best])
        start = best
    return pieces


def _recursive_split(
    text: str, max_tokens: int, encoding: tiktoken.Encoding
) -> list[str]:
    if _token_count(text, encoding) <= max_tokens:
        return [text]

    separators = (
        re.compile(r"\n\s*\n+"),
        re.compile(r"\n"),
        re.compile(r"(?<=[.!?])\s+"),
        re.compile(r"\s+"),
    )
    for separator in separators:
        pieces = _split_at(text, separator)
        if pieces and len(pieces) > 1:
            result: list[str] = []
            for piece in pieces:
                result.extend(_recursive_split(piece, max_tokens, encoding))
            return result
    return _split_by_characters(text, max_tokens, encoding)


def _tail_overlap(
    text: str, overlap_tokens: int, encoding: tiktoken.Encoding
) -> str:
    if overlap_tokens == 0:
        return ""
    words = re.findall(r"\S+\s*", text)
    tail: list[str] = []
    for word in reversed(words):
        candidate = word + "".join(tail)
        if _token_count(candidate, encoding) > overlap_tokens:
            break
        tail.insert(0, word)
    return "".join(tail)


def _pack_section(
    body: str,
    max_tokens: int,
    overlap_tokens: int,
    encoding: tiktoken.Encoding,
) -> list[str]:
    pieces = _recursive_split(body, max_tokens, encoding)
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        if current and _token_count(current + piece, encoding) > max_tokens:
            chunks.append(current.strip())
            current = _tail_overlap(current, overlap_tokens, encoding)
            while current and _token_count(current + piece, encoding) > max_tokens:
                current = _tail_overlap(current, max(0, _token_count(current, encoding) - 1), encoding)
        current += piece
    if current.strip():
        chunks.append(current.strip())

    return chunks


def _get_encoding(name: str) -> tiktoken.Encoding:
    try:
        return tiktoken.get_encoding(name)
    except ValueError as error:
        raise ValueError(f"Unknown tiktoken encoding: {name}") from error


def chunk_document(
    document: dict[str, Any],
    chunk_size: int = 700,
    chunk_overlap: int = 120,
    min_chunk_size: int = 40,
    max_chunk_size: int = 700,
    tokenizer: str = "cl100k_base",
) -> list[dict[str, Any]]:
    """Split one cleaned document while preserving headings and contextual overlap."""
    if chunk_size <= 0 or max_chunk_size <= 0:
        raise ValueError("chunk_size and max_chunk_size must be positive")
    if chunk_size > max_chunk_size:
        raise ValueError("chunk_size cannot exceed max_chunk_size")
    if chunk_overlap < 0 or chunk_overlap >= max_chunk_size:
        raise ValueError("chunk_overlap must be nonnegative and smaller than max_chunk_size")
    if min_chunk_size < 0:
        raise ValueError("min_chunk_size cannot be negative")

    encoding = _get_encoding(tokenizer)
    effective_max = min(chunk_size, max_chunk_size)
    chunks_with_sections: list[tuple[str, str]] = []
    for section in _sections(str(document.get("text") or ""), str(document.get("title") or "")):
        header_tokens = _token_count(section.heading, encoding) + 1 if section.heading else 0
        body_budget = max(1, effective_max - header_tokens)
        section_chunks = _pack_section(
            section.body,
            body_budget,
            min(chunk_overlap, max(0, body_budget - 1)),
            encoding,
        )
        for section_chunk in section_chunks:
            text = (
                f"{section.heading}\n{section_chunk}".strip()
                if section.heading
                else section_chunk
            )
            if _token_count(text, encoding) > effective_max:
                text_parts = _recursive_split(text, effective_max, encoding)
                for part in text_parts:
                    chunks_with_sections.append((part.strip(), section.title))
            else:
                chunks_with_sections.append((text, section.title))

    chunks_with_sections = [
        (text, title) for text, title in chunks_with_sections if text.strip()
    ]

    # Merge undersized adjacent pieces where the configured maximum permits it.
    merged: list[tuple[str, str]] = []
    for text, section_title in chunks_with_sections:
        if (
            merged
            and _token_count(text, encoding) < min_chunk_size
            and _token_count(merged[-1][0] + "\n" + text, encoding) <= effective_max
        ):
            previous, previous_title = merged[-1]
            merged[-1] = (f"{previous}\n{text}", previous_title)
        else:
            merged.append((text, section_title))
    chunks_with_sections = merged

    total = len(chunks_with_sections)
    output = []
    for index, (text, section_title) in enumerate(chunks_with_sections):
        token_count = _token_count(text, encoding)
        chunk_id = f"{document['document_id']}-chunk-{index:05d}"
        output.append(
            {
                "text": text,
                **build_chunk_metadata(
                    document,
                    chunk_id=chunk_id,
                    chunk_index=index,
                    total_chunks=total,
                    section_title=section_title or document.get("title"),
                    token_count=token_count,
                ),
            }
        )
    return output


def chunk_documents(
    documents: list[dict[str, Any]],
    chunk_size: int = 700,
    chunk_overlap: int = 120,
    min_chunk_size: int = 40,
    max_chunk_size: int = 700,
    tokenizer: str = "cl100k_base",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    chunks_per_document: dict[str, int] = {}
    for document in documents:
        document_chunks = chunk_document(
            document,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            min_chunk_size=min_chunk_size,
            max_chunk_size=max_chunk_size,
            tokenizer=tokenizer,
        )
        chunks.extend(document_chunks)

    unique_chunks: list[dict[str, Any]] = []
    seen_chunks: dict[str, int] = {}
    duplicate_groups = 0
    duplicate_chunks_removed = 0
    for chunk in chunks:
        key = normalize_for_comparison(chunk["text"])
        existing_index = seen_chunks.get(key)
        if existing_index is None:
            chunk["source_document_ids_json"] = json.dumps(
                [chunk["document_id"]], ensure_ascii=False
            )
            unique_chunks.append(chunk)
            seen_chunks[key] = len(unique_chunks) - 1
            continue

        canonical = unique_chunks[existing_index]
        if "duplicate_chunk_sources_json" not in canonical:
            canonical["duplicate_chunk_sources_json"] = json.dumps(
                [
                    {
                        field: value
                        for field, value in canonical.items()
                        if field != "text"
                    }
                ],
                ensure_ascii=False,
                sort_keys=True,
            )
            duplicate_groups += 1
        source_entries = json.loads(canonical["duplicate_chunk_sources_json"])
        source_entries.append(
            {field: value for field, value in chunk.items() if field != "text"}
        )
        canonical["duplicate_chunk_sources_json"] = json.dumps(
            source_entries, ensure_ascii=False, sort_keys=True
        )
        source_document_ids = json.loads(canonical["source_document_ids_json"])
        if chunk["document_id"] not in source_document_ids:
            source_document_ids.append(chunk["document_id"])
        canonical["source_document_ids_json"] = json.dumps(
            source_document_ids, ensure_ascii=False
        )
        duplicate_chunks_removed += 1

    primary_chunks: dict[str, list[dict[str, Any]]] = {}
    for chunk in unique_chunks:
        primary_chunks.setdefault(chunk["document_id"], []).append(chunk)
    for document_id, document_chunks in primary_chunks.items():
        for index, chunk in enumerate(document_chunks):
            chunk["chunk_index"] = index
            chunk["total_chunks"] = len(document_chunks)

    for chunk in unique_chunks:
        for document_id in json.loads(chunk["source_document_ids_json"]):
            chunks_per_document[document_id] = chunks_per_document.get(document_id, 0) + 1

    chunks = unique_chunks

    token_counts = [chunk["token_count"] for chunk in chunks]
    buckets = {
        "1-99": sum(1 <= count < 100 for count in token_counts),
        "100-299": sum(100 <= count < 300 for count in token_counts),
        "300-499": sum(300 <= count < 500 for count in token_counts),
        "500-699": sum(500 <= count < 700 for count in token_counts),
        "700+": sum(count >= 700 for count in token_counts),
    }
    per_document_values = list(chunks_per_document.values())
    document_lookup = {
        document["document_id"]: document for document in documents
    }
    undersized_chunks = [
        {
            "chunk_id": chunk["chunk_id"],
            "document_id": chunk["document_id"],
            "title": chunk.get("title"),
            "url": chunk.get("url"),
            "token_count": chunk["token_count"],
            "section_title": chunk.get("section_title"),
            "reason": (
                "The source section is shorter than the configured minimum; "
                "it was retained rather than dropped or padded with invented text."
            ),
        }
        for chunk in chunks
        if chunk["token_count"] < min_chunk_size
    ]
    report = {
        "total_documents": len(documents),
        "total_chunks": len(chunks),
        "duplicate_chunk_groups_merged": duplicate_groups,
        "duplicate_chunks_removed": duplicate_chunks_removed,
        "average_chunk_size_tokens": (
            sum(token_counts) / len(token_counts) if token_counts else 0
        ),
        "minimum_chunk_size_tokens": min(token_counts, default=0),
        "maximum_chunk_size_tokens": max(token_counts, default=0),
        "minimum_chunk_size_tokens_configured": min_chunk_size,
        "chunks_below_configured_minimum": len(undersized_chunks),
        "undersized_chunk_exceptions": undersized_chunks,
        "undersized_chunk_policy": (
            "Short source sections are retained when they cannot be combined "
            "without exceeding the maximum chunk size."
        ),
        "token_distribution": {
            "buckets": buckets,
            "counts": token_counts,
        },
        "chunks_per_document": chunks_per_document,
        "chunks_per_document_summary": {
            "minimum": min(per_document_values, default=0),
            "maximum": max(per_document_values, default=0),
            "average": (
                sum(per_document_values) / len(per_document_values)
                if per_document_values
                else 0
            ),
        },
        "documents_without_chunks": [
            document["document_id"]
            for document in documents
            if not chunks_per_document.get(document["document_id"])
        ],
        "document_metadata_for_chunks": {
            document_id: {
                "title": document_lookup[document_id].get("title"),
                "url": document_lookup[document_id].get("url"),
            }
            for document_id in chunks_per_document
            if document_id in document_lookup
        },
        "tokenizer": "tiktoken:" + tokenizer,
    }
    return chunks, report
