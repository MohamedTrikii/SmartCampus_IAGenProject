"""Configuration for the document cleaning and chunking pipeline."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PipelineConfig:
    input_path: Path = Path("data/iit_documents.json")
    cleaned_output_path: Path = Path("data/processed/iit_documents_cleaned.jsonl")
    chunked_output_path: Path = Path("data/processed/iit_documents_chunked.jsonl")
    cleaning_report_path: Path = Path("data/reports/cleaning_report.json")
    chunking_report_path: Path = Path("data/reports/chunking_report.json")
    chunk_size: int = 700
    chunk_overlap: int = 120
    min_chunk_size: int = 40
    max_chunk_size: int = 700
    tokenizer: str = "cl100k_base"
    short_document_chars: int = 100

    def __post_init__(self) -> None:
        if self.chunk_size <= 0 or self.max_chunk_size <= 0:
            raise ValueError("chunk_size and max_chunk_size must be positive")
        if self.min_chunk_size < 0:
            raise ValueError("min_chunk_size cannot be negative")
        if self.chunk_overlap < 0:
            raise ValueError("chunk_overlap cannot be negative")
        if self.chunk_overlap >= self.max_chunk_size:
            raise ValueError("chunk_overlap must be smaller than max_chunk_size")
        if self.chunk_size > self.max_chunk_size:
            raise ValueError("chunk_size cannot exceed max_chunk_size")
        if self.short_document_chars < 0:
            raise ValueError("short_document_chars cannot be negative")
