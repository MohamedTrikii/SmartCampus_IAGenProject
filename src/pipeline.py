"""Command-line entry point for cleaning and chunking IIT Sfax documents."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from src.chunker import chunk_documents
from src.cleaner import clean_records
from src.config import PipelineConfig
from src.inspect_data import inspect_records, read_records
from src.validators import validate_chunks, validate_documents, validate_jsonl


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def run_pipeline(config: PipelineConfig) -> dict[str, Any]:
    records, invalid_records = read_records(config.input_path)
    if not records:
        raise ValueError(f"No valid document records found in {config.input_path}")
    inspection = inspect_records(
        records,
        invalid_records,
        short_document_chars=config.short_document_chars,
    )
    documents, cleaning_summary = clean_records(records)
    if not documents:
        raise ValueError(f"No documents with usable text remain after cleaning {config.input_path}")
    cleaning_report = {
        "input_path": str(config.input_path),
        "inspection": inspection,
        "cleaning": cleaning_summary,
    }

    chunks, chunking_report = chunk_documents(
        documents,
        chunk_size=config.chunk_size,
        chunk_overlap=config.chunk_overlap,
        min_chunk_size=config.min_chunk_size,
        max_chunk_size=config.max_chunk_size,
        tokenizer=config.tokenizer,
    )
    chunking_report["input_path"] = str(config.input_path)
    chunking_report["configuration"] = {
        "chunk_size_tokens": config.chunk_size,
        "chunk_overlap_tokens": config.chunk_overlap,
        "min_chunk_size_tokens": config.min_chunk_size,
        "max_chunk_size_tokens": config.max_chunk_size,
        "tokenizer": "tiktoken:" + config.tokenizer,
    }

    validate_documents(documents)
    validate_chunks(chunks, documents, config.max_chunk_size, config.tokenizer)

    _write_jsonl(config.cleaned_output_path, documents)
    _write_jsonl(config.chunked_output_path, chunks)
    _write_report(config.cleaning_report_path, cleaning_report)
    _write_report(config.chunking_report_path, chunking_report)
    validate_jsonl(config.cleaned_output_path)
    validate_jsonl(config.chunked_output_path)

    return {
        "cleaning_report": cleaning_report,
        "chunking_report": chunking_report,
        "outputs": {
            "cleaned_documents": str(config.cleaned_output_path),
            "chunked_documents": str(config.chunked_output_path),
            "cleaning_report": str(config.cleaning_report_path),
            "chunking_report": str(config.chunking_report_path),
        },
    }


def _parse_args() -> PipelineConfig:
    parser = argparse.ArgumentParser(
        description="Clean and structure-aware chunk IIT Sfax documents."
    )
    parser.add_argument("--input", type=Path, default=Path("data/iit_documents.json"))
    parser.add_argument(
        "--cleaned-output",
        type=Path,
        default=Path("data/processed/iit_documents_cleaned.jsonl"),
    )
    parser.add_argument(
        "--chunked-output",
        type=Path,
        default=Path("data/processed/iit_documents_chunked.jsonl"),
    )
    parser.add_argument(
        "--cleaning-report",
        type=Path,
        default=Path("data/reports/cleaning_report.json"),
    )
    parser.add_argument(
        "--chunking-report",
        type=Path,
        default=Path("data/reports/chunking_report.json"),
    )
    parser.add_argument("--chunk-size", type=int, default=700)
    parser.add_argument("--chunk-overlap", type=int, default=120)
    parser.add_argument("--min-chunk-size", type=int, default=40)
    parser.add_argument("--max-chunk-size", type=int, default=700)
    parser.add_argument("--tokenizer", default="cl100k_base")
    parser.add_argument("--short-document-chars", type=int, default=100)
    args = parser.parse_args()
    return PipelineConfig(
        input_path=args.input,
        cleaned_output_path=args.cleaned_output,
        chunked_output_path=args.chunked_output,
        cleaning_report_path=args.cleaning_report,
        chunking_report_path=args.chunking_report,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
        min_chunk_size=args.min_chunk_size,
        max_chunk_size=args.max_chunk_size,
        tokenizer=args.tokenizer,
        short_document_chars=args.short_document_chars,
    )


def main() -> None:
    result = run_pipeline(_parse_args())
    cleaning = result["cleaning_report"]
    inspection = cleaning["inspection"]
    chunks = result["chunking_report"]
    print(
        json.dumps(
            {
                "input_records": inspection["total_records"],
                "invalid_records": inspection["invalid_records"],
                "cleaned_documents": cleaning["cleaning"]["cleaned_documents"],
                "duplicate_records_removed": cleaning["cleaning"]["duplicate_records_removed"],
                "total_chunks": chunks["total_chunks"],
                "average_chunk_size_tokens": chunks["average_chunk_size_tokens"],
                "minimum_chunk_size_tokens": chunks["minimum_chunk_size_tokens"],
                "maximum_chunk_size_tokens": chunks["maximum_chunk_size_tokens"],
                "duplicate_chunks_removed": chunks["duplicate_chunks_removed"],
                "outputs": result["outputs"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
