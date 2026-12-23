"""Conservative text cleanup, boilerplate removal, and source deduplication."""

from __future__ import annotations

import html
import json
import re
import unicodedata
from collections import Counter
from typing import Any

from src.inspect_data import normalize_for_comparison, normalized_content_hash


TAG_PATTERN = re.compile(r"<\s*/?\s*[A-Za-z][^>]*>")
SCRIPT_STYLE_PATTERN = re.compile(
    r"<(script|style|noscript)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL
)
PLACEHOLDER_LINES = {
    "en cours de chargement…",
    "en cours de chargement...",
    "cela prend trop de temps ?",
    "recharger le document",
    "ouvrir dans un nouvel onglet",
}
COPYRIGHT_PATTERN = re.compile(r"^copyright\b.*\ball rights reserved\.?$", re.IGNORECASE)


def _text_lines(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text)
    text = html.unescape(text)
    text = SCRIPT_STYLE_PATTERN.sub("\n", text)
    text = TAG_PATTERN.sub("\n", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = []
    for line in text.split("\n"):
        line = re.sub(r"[ \t\f\v]+", " ", line).strip()
        if line:
            lines.append(line)
        elif lines and lines[-1] != "":
            lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def _boilerplate_candidates(records: list[dict[str, Any]]) -> set[str]:
    html_records = [
        record for record in records if str(record.get("doc_type", "")).casefold() == "html"
    ]
    line_counts: Counter[str] = Counter()
    for record in html_records:
        line_counts.update(
            {
                line.casefold()
                for line in _text_lines(str(record.get("text", "")))
                if line
            }
        )
    threshold = max(3, round(len(html_records) * 0.15))
    return {
        line
        for line, count in line_counts.items()
        if count >= threshold and len(line) <= 120
    }


def _remove_edge_boilerplate(
    lines: list[str], common_lines: set[str]
) -> tuple[list[str], list[str]]:
    removed: list[str] = []
    start = 0
    while start < len(lines) and lines[start].casefold() in common_lines:
        start += 1
    if start >= 3 and lines[0].casefold() == "campus 3d":
        removed.extend(lines[:start])
        lines = lines[start:]

    end = len(lines)
    while end > 0 and lines[end - 1].casefold() in common_lines:
        end -= 1
    if (
        len(lines) - end >= 3
        and any("copyright" in line.casefold() for line in lines[end:])
    ):
        removed.extend(lines[end:])
        lines = lines[:end]
    return lines, removed


def _remove_repeated_line_blocks(lines: list[str]) -> tuple[list[str], int, int]:
    """Keep the first occurrence of repeated multi-line HTML content blocks."""
    kept: list[str] = []
    seen_blocks: set[tuple[str, ...]] = set()
    removed_lines = 0
    removed_blocks = 0
    index = 0

    while index < len(lines):
        repeated_size = 0
        for size in range(min(8, len(lines) - index), 2, -1):
            block = tuple(
                normalize_for_comparison(line)
                for line in lines[index : index + size]
            )
            if (
                all(block)
                and sum(len(line) for line in block) >= 80
                and block in seen_blocks
            ):
                repeated_size = size
                break

        if repeated_size:
            removed_lines += repeated_size
            removed_blocks += 1
            index += repeated_size
            continue

        kept.append(lines[index])
        index += 1
        for size in range(3, min(8, len(kept)) + 1):
            block_lines = kept[-size:]
            if any(not line.strip() for line in block_lines):
                continue
            block = tuple(normalize_for_comparison(line) for line in block_lines)
            if sum(len(line) for line in block) >= 80:
                seen_blocks.add(block)

    return kept, removed_lines, removed_blocks


def clean_text(
    text: str,
    common_lines: set[str],
    doc_type: str | None = None,
    title: str | None = None,
) -> tuple[str, dict[str, Any]]:
    lines = _text_lines(text)
    lines, removed = _remove_edge_boilerplate(lines, common_lines)
    if (
        len(lines) > 1
        and normalize_for_comparison(lines[0]) in {"a propos", "à propos"}
        and title
        and normalize_for_comparison(lines[1]) == normalize_for_comparison(title)
    ):
        removed.append(lines.pop(0))

    filtered: list[str] = []
    for line in lines:
        normalized = normalize_for_comparison(line)
        if normalized in PLACEHOLDER_LINES or COPYRIGHT_PATTERN.match(line):
            removed.append(line)
            continue
        filtered.append(line)

    repeated_line_count = 0
    repeated_block_count = 0
    if str(doc_type or "").casefold() == "html":
        filtered, repeated_line_count, repeated_block_count = _remove_repeated_line_blocks(filtered)

    cleaned = "\n".join(filtered)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n[ \t]+", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, {
        "removed_lines": removed,
        "removed_line_count": len(removed),
        "html_tags_removed": len(TAG_PATTERN.findall(text)),
        "repeated_lines_removed": repeated_line_count,
        "repeated_blocks_removed": repeated_block_count,
    }


def _valid_source_record(record: Any) -> bool:
    return (
        isinstance(record, dict)
        and isinstance(record.get("text"), str)
        and bool(record["text"].strip())
    )


def clean_records(
    records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Clean records and merge duplicate content while retaining source metadata."""
    valid_records = [record for record in records if _valid_source_record(record)]
    invalid_count = len(records) - len(valid_records)
    common_lines = _boilerplate_candidates(valid_records)
    cleaned: list[dict[str, Any]] = []
    emptied_by_cleaning: list[dict[str, Any]] = []
    repeated_block_removals: list[dict[str, Any]] = []
    removed_line_counts: Counter[str] = Counter()

    for record in valid_records:
        text, details = clean_text(
            record["text"],
            common_lines,
            str(record.get("doc_type") or ""),
            str(record.get("title") or ""),
        )
        if details["repeated_blocks_removed"]:
            repeated_block_removals.append(
                {
                    "url": record.get("url"),
                    "blocks_removed": details["repeated_blocks_removed"],
                    "lines_removed": details["repeated_lines_removed"],
                }
            )
        if not text:
            emptied_by_cleaning.append(
                {"url": record.get("url"), "title": record.get("title")}
            )
            removed_line_counts.update(
                line.casefold() for line in details["removed_lines"]
            )
            continue
        result = dict(record)
        result["text"] = text
        result["_normalized_text_key"] = normalize_for_comparison(text)
        result["_source_metadata"] = {
            key: value for key, value in record.items() if key != "text"
        }
        for key, value in record.items():
            if isinstance(value, str):
                result[key] = unicodedata.normalize("NFC", value)
        result["text"] = text
        if not isinstance(result.get("content_hash"), str) or not result["content_hash"].strip():
            result["content_hash"] = normalized_content_hash(text)
        result["_normalized_text_key"] = normalize_for_comparison(text)
        result["_cleaning_details"] = details
        removed_line_counts.update(
            line.casefold() for line in details["removed_lines"]
        )
        cleaned.append(result)

    parent = list(range(len(cleaned)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(first: int, second: int) -> None:
        first_root = find(first)
        second_root = find(second)
        if first_root != second_root:
            parent[second_root] = first_root

    seen_keys: dict[tuple[str, str], int] = {}
    for index, record in enumerate(cleaned):
        content_key = record["_normalized_text_key"]
        key = ("text", content_key) if content_key else None
        if key is not None:
            if key in seen_keys:
                union(index, seen_keys[key])
            else:
                seen_keys[key] = index

    groups: dict[int, list[dict[str, Any]]] = {}
    for index, record in enumerate(cleaned):
        groups.setdefault(find(index), []).append(record)

    documents: list[dict[str, Any]] = []
    duplicate_groups = 0
    for group in groups.values():
        canonical = max(
            group,
            key=lambda item: (
                sum(value is not None and value != "" for value in item.values()),
                len(item["text"]),
            ),
        )
        result = {
            key: value
            for key, value in canonical.items()
            if not key.startswith("_")
        }
        result["source_urls_json"] = json.dumps(
            sorted(
                {
                    item["url"].strip()
                    for item in group
                    if isinstance(item.get("url"), str) and item["url"].strip()
                }
            ),
            ensure_ascii=False,
        )
        source_metadata = (
            [item["_source_metadata"] for item in group[1:]]
            if len(group) > 1
            else []
        )
        result["duplicate_sources_json"] = json.dumps(
            source_metadata,
            ensure_ascii=False,
            sort_keys=True,
        )
        result["document_id"] = normalized_content_hash(result["text"])
        if len(group) > 1:
            duplicate_groups += 1
        documents.append(result)

    report = {
        "input_records": len(records),
        "records_without_nonempty_text": invalid_count,
        "documents_without_content_after_cleaning": emptied_by_cleaning,
        "repeated_html_blocks_removed": repeated_block_removals,
        "cleaned_documents": len(documents),
        "duplicate_document_groups_removed": duplicate_groups,
        "duplicate_records_removed": len(cleaned) - len(documents),
        "detected_repetitive_html_lines": sorted(common_lines),
        "removed_line_occurrences": dict(sorted(removed_line_counts.items())),
        "characters_before": sum(
            len(record["text"]) for record in valid_records
        ),
        "characters_after": sum(len(record["text"]) for record in documents),
        "short_documents_after_cleaning": [
            {
                "document_id": record["document_id"],
                "url": record.get("url"),
                "characters": len(record["text"]),
            }
            for record in documents
            if len(record["text"]) < 100
        ],
    }
    return documents, report
