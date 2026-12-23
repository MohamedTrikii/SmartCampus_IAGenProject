"""Input parsing and data-quality inspection."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


EXPECTED_FIELDS = (
    "url",
    "title",
    "text",
    "doc_type",
    "language",
    "source_date",
    "content_hash",
    "scraped_at",
)

TAG_PATTERN = re.compile(r"<\s*/?\s*[A-Za-z][^>]*>")


def normalize_for_comparison(text: str) -> str:
    """Normalize whitespace and Unicode for exact duplicate comparisons."""
    normalized = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def _read_json_or_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw = path.read_text(encoding="utf-8-sig")
    if not raw.strip():
        return [], [{"location": "file", "error": "Input file is empty"}]

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = None
    else:
        if isinstance(parsed, dict):
            return [parsed], []
        if isinstance(parsed, list):
            records: list[dict[str, Any]] = []
            invalid: list[dict[str, Any]] = []
            for index, item in enumerate(parsed, start=1):
                if isinstance(item, dict):
                    records.append(item)
                else:
                    invalid.append(
                        {"location": f"record {index}", "error": "Record must be a JSON object"}
                    )
            return records, invalid

    records = []
    invalid = []
    for line_number, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as error:
            invalid.append(
                {"location": f"line {line_number}", "error": error.msg}
            )
            continue
        if not isinstance(item, dict):
            invalid.append(
                {"location": f"line {line_number}", "error": "Record must be a JSON object"}
            )
            continue
        records.append(item)
    return records, invalid


def read_records(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read either a JSON array/object or newline-delimited JSON records."""
    return _read_json_or_jsonl(path)


def _duplicate_groups(keys: list[str | None]) -> list[dict[str, Any]]:
    grouped: dict[str, list[int]] = defaultdict(list)
    for index, key in enumerate(keys):
        if key:
            grouped[key].append(index)
    return [
        {"key": key, "record_indexes": indexes, "count": len(indexes)}
        for key, indexes in grouped.items()
        if len(indexes) > 1
    ]


def inspect_records(
    records: list[dict[str, Any]],
    invalid_records: list[dict[str, Any]],
    short_document_chars: int = 100,
) -> dict[str, Any]:
    """Summarize input quality without changing the source records."""
    field_counts = Counter(key for record in records for key in record)
    missing = {
        field: sum(
            field not in record
            or record[field] is None
            or (isinstance(record[field], str) and not record[field].strip())
            for record in records
        )
        for field in EXPECTED_FIELDS
    }

    urls = [record.get("url") if isinstance(record.get("url"), str) else None for record in records]
    hashes = [
        record.get("content_hash")
        if isinstance(record.get("content_hash"), str)
        else None
        for record in records
    ]
    normalized_texts = [
        normalize_for_comparison(record["text"])
        if isinstance(record.get("text"), str) and record["text"].strip()
        else None
        for record in records
    ]
    hash_to_texts: dict[str, set[str]] = defaultdict(set)
    for content_hash, normalized_text in zip(hashes, normalized_texts):
        if content_hash and normalized_text:
            hash_to_texts[content_hash].add(normalized_text)
    duplicate_hash_conflicts = [
        {"content_hash": content_hash, "distinct_normalized_texts": len(texts)}
        for content_hash, texts in hash_to_texts.items()
        if len(texts) > 1
    ]

    html_records = [
        record for record in records if str(record.get("doc_type", "")).casefold() == "html"
    ]
    line_frequencies: Counter[str] = Counter()
    for record in html_records:
        line_frequencies.update(
            {line.strip().casefold() for line in str(record.get("text", "")).splitlines() if line.strip()}
        )
    repetitive_lines = [
        {"line": line, "document_count": count}
        for line, count in line_frequencies.most_common()
        if count >= max(3, round(len(html_records) * 0.15))
    ]

    lengths = [
        len(record["text"].strip())
        for record in records
        if isinstance(record.get("text"), str)
    ]
    html_tags = sum(
        len(TAG_PATTERN.findall(str(record.get("text", ""))))
        for record in records
    )
    replacement_chars = sum(
        str(record.get("text", "")).count("\ufffd")
        for record in records
    )
    invalid_urls = []
    for index, record in enumerate(records, start=1):
        url = record.get("url")
        if url is not None:
            parsed = urlparse(url) if isinstance(url, str) else None
            if parsed is None or parsed.scheme not in {"http", "https"} or not parsed.netloc:
                invalid_urls.append({"record_index": index, "url": url})
    whitespace_anomalies = [
        {
            "record_index": index,
            "url": record.get("url"),
            "repeated_spaces_or_tabs": bool(re.search(r"[ \t]{2,}", str(record.get("text", "")))),
            "excessive_line_breaks": bool(re.search(r"\n(?:[ \t]*\n){2,}", str(record.get("text", "")))),
        }
        for index, record in enumerate(records, start=1)
        if re.search(r"[ \t]{2,}", str(record.get("text", "")))
        or re.search(r"\n(?:[ \t]*\n){2,}", str(record.get("text", "")))
    ]

    return {
        "total_records": len(records) + len(invalid_records),
        "valid_object_records": len(records),
        "invalid_records": len(invalid_records),
        "invalid_record_details": invalid_records,
        "fields_present": sorted(field_counts),
        "missing_or_empty_fields": missing,
        "duplicate_url_groups": _duplicate_groups(urls),
        "duplicate_content_hash_groups": _duplicate_groups(hashes),
        "content_hash_text_conflicts": duplicate_hash_conflicts,
        "duplicate_normalized_text_groups": _duplicate_groups(normalized_texts),
        "doc_type_distribution": dict(Counter(
            str(record.get("doc_type") or "<missing>") for record in records
        )),
        "language_distribution": dict(Counter(
            str(record.get("language") or "<missing>") for record in records
        )),
        "text_character_count": {
            "minimum": min(lengths, default=0),
            "maximum": max(lengths, default=0),
            "shorter_than_threshold": sum(length < short_document_chars for length in lengths),
            "empty": sum(length == 0 for length in lengths),
            "threshold": short_document_chars,
        },
        "html_tag_artifacts": html_tags,
        "unicode_replacement_characters": replacement_chars,
        "invalid_source_urls": invalid_urls,
        "excessive_whitespace_records": whitespace_anomalies,
        "repetitive_html_lines": repetitive_lines,
    }


def normalized_content_hash(text: str) -> str:
    return hashlib.sha256(normalize_for_comparison(text).encode("utf-8")).hexdigest()
