"""Generate multilingual embeddings and replace a pgvector corpus.

Run from the backend directory after applying migrations:
    python -m scripts.ingest_rag

All the files of a corpus are ingested together: the previous passages are replaced in one transaction.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Sequence

from sqlalchemy import String, cast, delete, inspect, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import OfficialDocument, RagChunk
from app.db.session import SessionLocal


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = REPOSITORY_ROOT / "data" / "processed" / "iit_documents_chunked.jsonl"
# ISB, ISA et 2I2S (scripts.collect_corpus) : même corpus que l'IIT, la recherche n'en consulte qu'un
SCHOOLS_INPUT = REPOSITORY_ROOT / "data" / "processed" / "ecoles_documents_chunked.jsonl"
DEFAULT_INPUTS = (DEFAULT_INPUT, SCHOOLS_INPUT)
DEFAULT_MODEL = settings.rag_embedding_model
DEFAULT_CORPUS = settings.rag_corpus
VECTOR_DIMENSION = 768


def load_chunks(path: Path) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                raise ValueError(f"Blank JSONL line at {path}:{line_number}")
            try:
                chunk = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON at {path}:{line_number}: {error}") from error
            if not isinstance(chunk, dict):
                raise ValueError(f"Expected a JSON object at {path}:{line_number}")
            if not isinstance(chunk.get("chunk_id"), str) or not chunk["chunk_id"]:
                raise ValueError(f"Missing chunk_id at {path}:{line_number}")
            if chunk["chunk_id"] in seen_ids:
                raise ValueError(f"Duplicate chunk_id {chunk['chunk_id']} at line {line_number}")
            if not isinstance(chunk.get("text"), str) or not chunk["text"].strip():
                raise ValueError(f"Empty chunk text at {path}:{line_number}")
            if not isinstance(chunk.get("document_id"), str) or not chunk["document_id"]:
                raise ValueError(f"Missing document_id at {path}:{line_number}")
            seen_ids.add(chunk["chunk_id"])
            chunks.append(chunk)

    if not chunks:
        raise ValueError(f"No chunks found in {path}")
    return chunks


def load_corpus(paths: Sequence[Path]) -> list[dict[str, Any]]:
    """Passages de tous les fichiers ; un même identifiant dans deux fichiers est une erreur."""
    chunks = [chunk for path in paths for chunk in load_chunks(path)]
    if not chunks:
        raise ValueError("No input file given")
    seen: set[str] = set()
    for chunk in chunks:
        if chunk["chunk_id"] in seen:
            raise ValueError(f"Duplicate chunk_id {chunk['chunk_id']} across input files")
        seen.add(chunk["chunk_id"])
    return chunks


def build_database_rows(
    chunks: Sequence[dict[str, Any]],
    embeddings: Sequence[Sequence[float]],
    model_name: str,
    corpus: str,
) -> list[dict[str, Any]]:
    if not model_name.strip() or not corpus.strip():
        raise ValueError("model_name and corpus cannot be empty")
    if len(chunks) != len(embeddings):
        raise ValueError("The embedding count does not match the chunk count")

    rows = []
    for chunk, embedding in zip(chunks, embeddings):
        vector = [float(value) for value in embedding]
        if len(vector) != VECTOR_DIMENSION:
            raise ValueError(
                f"Expected {VECTOR_DIMENSION}-dimensional embeddings, got {len(vector)}"
            )
        if not all(math.isfinite(value) for value in vector):
            raise ValueError(f"Non-finite embedding value for chunk {chunk['chunk_id']}")
        if not any(vector):
            raise ValueError(f"Zero-length embedding for chunk {chunk['chunk_id']}")
        if not isinstance(chunk.get("chunk_index"), int) or chunk["chunk_index"] < 0:
            raise ValueError(f"Invalid chunk_index for chunk {chunk['chunk_id']}")
        rows.append(
            {
                "corpus": corpus,
                "chunk_id": chunk["chunk_id"],
                "document_id": chunk["document_id"],
                "chunk_index": int(chunk["chunk_index"]),
                "content_text": chunk["text"],
                "chunk_metadata": {
                    key: value for key, value in chunk.items() if key != "text"
                },
                "embedding": vector,
                "embedding_model": model_name,
            }
        )
    return rows


def not_indexed_by_app():
    """Passages venant du fichier JSONL. Ceux d'un PDF indexé par l'application portent l'id de sa fiche."""
    return RagChunk.document_id.notin_(select(cast(OfficialDocument.id, String)))


def replace_corpus(session: Session, rows: Sequence[dict[str, Any]], corpus: str) -> None:
    """Remplace les passages du fichier JSONL, sans toucher aux PDF indexés depuis l'application (SA-94)."""
    session.execute(
        delete(RagChunk).where(RagChunk.corpus == corpus, not_indexed_by_app()),
        execution_options={"synchronize_session": False},
    )
    session.add_all(RagChunk(**row) for row in rows)
    session.flush()


def _check_database(session: Session) -> None:
    bind = session.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("RAG ingestion requires the configured PostgreSQL database.")
    if not inspect(bind).has_table("rag_chunks"):
        raise RuntimeError("Table rag_chunks is missing; run `alembic upgrade head` first.")
    installed = session.execute(
        text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
    ).scalar_one_or_none()
    if installed is None:
        raise RuntimeError("pgvector is not installed in PostgreSQL; run `alembic upgrade head`.")


def ingest(
    input_paths: Sequence[Path],
    model_name: str = DEFAULT_MODEL,
    corpus: str = DEFAULT_CORPUS,
    batch_size: int = 32,
    device: str = "cpu",
    dry_run: bool = False,
) -> dict[str, Any]:
    if not corpus.strip():
        raise ValueError("corpus cannot be empty")
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    chunks = load_corpus(input_paths)

    with SessionLocal() as session:
        _check_database(session)
        session.rollback()

        if dry_run:
            return {
                "corpus": corpus,
                "chunks": len(chunks),
                "embedding_model": model_name,
                "vector_dimension": VECTOR_DIMENSION,
                "written": False,
            }

        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as error:
            raise RuntimeError(
                "Install the embedding dependencies with "
                "`python -m pip install -r requirements-rag.txt`."
            ) from error

        model = SentenceTransformer(model_name, device=device)
        model_dimension = model.get_sentence_embedding_dimension()
        if model_dimension != VECTOR_DIMENSION:
            raise ValueError(
                f"Model {model_name} returns {model_dimension} dimensions; "
                f"rag_chunks is configured for {VECTOR_DIMENSION}."
            )

        encoded = model.encode(
            [f"passage: {chunk['text']}" for chunk in chunks],
            batch_size=batch_size,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=True,
        )
        rows = build_database_rows(chunks, encoded.tolist(), model_name, corpus)

        with session.begin():
            replace_corpus(session, rows, corpus)

    return {
        "corpus": corpus,
        "chunks": len(chunks),
        "embedding_model": model_name,
        "vector_dimension": VECTOR_DIMENSION,
        "written": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, nargs="+", default=list(DEFAULT_INPUTS))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--corpus", default=DEFAULT_CORPUS)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--device", default="cpu", help="Sentence Transformers device, e.g. cpu or cuda")
    parser.add_argument("--dry-run", action="store_true", help="validate input/database without embedding or writes")
    args = parser.parse_args()
    report = ingest(
        input_paths=args.input,
        model_name=args.model,
        corpus=args.corpus,
        batch_size=args.batch_size,
        device=args.device,
        dry_run=args.dry_run,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
