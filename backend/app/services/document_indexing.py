from collections.abc import Callable
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.models import RagChunk
from app.services.pdf_text import extract_pdf_pages, split_pdf_pages


def index_pdf_document(
    db: Session,
    *,
    pdf_path: Path,
    corpus: str,
    document_id: str,
    embedding_model: str,
    embed_passages: Callable[[list[str]], list[list[float]]],
) -> int:
    passages = split_pdf_pages(extract_pdf_pages(pdf_path))
    if not passages:
        raise ValueError("Aucun texte extrait du PDF.")

    vectors = embed_passages([content for _, content in passages])
    if len(vectors) != len(passages) or any(len(vector) != 768 for vector in vectors):
        raise ValueError("Un vecteur de 768 valeurs est attendu par passage.")

    chunks = [
        RagChunk(
            corpus=corpus,
            chunk_id=f"{document_id}:{index}",
            document_id=document_id,
            chunk_index=index,
            content_text=content,
            chunk_metadata={"page_number": page_number},
            embedding=vector,
            embedding_model=embedding_model,
        )
        for index, ((page_number, content), vector) in enumerate(
            zip(passages, vectors, strict=True)
        )
    ]

    db.execute(
        delete(RagChunk).where(
            RagChunk.corpus == corpus,
            RagChunk.document_id == document_id,
        )
    )
    db.add_all(chunks)
    db.flush()
    return len(chunks)