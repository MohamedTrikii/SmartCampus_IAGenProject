import json

from src.config import PipelineConfig
from src.pipeline import run_pipeline
from src.validators import validate_jsonl


def test_pipeline_reads_json_array_and_writes_valid_outputs(tmp_path):
    source = tmp_path / "input.json"
    source.write_text(
        json.dumps(
            [
                {
                    "url": "https://iit.tn/formation/",
                    "title": "Formation",
                    "text": " ".join(
                        f"Le module {index} présente un contenu distinct pour les étudiants."
                        for index in range(18)
                    ),
                    "doc_type": "html",
                    "language": "fr",
                    "content_hash": "source-hash",
                    "scraped_at": "2026-12-01",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    config = PipelineConfig(
        input_path=source,
        cleaned_output_path=tmp_path / "processed" / "cleaned.jsonl",
        chunked_output_path=tmp_path / "processed" / "chunked.jsonl",
        cleaning_report_path=tmp_path / "reports" / "cleaning.json",
        chunking_report_path=tmp_path / "reports" / "chunking.json",
        chunk_size=30,
        chunk_overlap=5,
        min_chunk_size=2,
        max_chunk_size=30,
    )

    result = run_pipeline(config)

    assert validate_jsonl(config.cleaned_output_path) == 1
    assert validate_jsonl(config.chunked_output_path) > 1
    assert result["cleaning_report"]["inspection"]["total_records"] == 1
    assert result["chunking_report"]["total_chunks"] > 1
    assert config.cleaning_report_path.exists()
    assert config.chunking_report_path.exists()
