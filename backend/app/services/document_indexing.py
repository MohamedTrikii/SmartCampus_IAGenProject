import json
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.embeddings import embed_texts
from app.services.pdf_text import extract_pdf_pages, split_pdf_pages


def index_pdf_document(db: Session, document_id: int) -> int:
    """Indexe le PDF et renvoie le nombre de passages enregistrés."""
    document = db.execute(
        text("""
            SELECT file_path
            FROM official_documents
            WHERE id = :document_id
            FOR UPDATE
        """),
        {"document_id": document_id},
    ).one_or_none()

    if document is None or not document.file_path:
        raise ValueError("Le document ne possède pas de fichier PDF enregistré.")

    passages = split_pdf_pages(extract_pdf_pages(Path(document.file_path)))
    if not passages:
        raise ValueError("Aucun texte n'a été extrait du PDF.")

    vectors = embed_texts([content for _, content in passages])

    db.execute(
        text("DELETE FROM document_passages WHERE document_id = :document_id"),
        {"document_id": document_id},
    )
    db.execute(
        text("""
            INSERT INTO document_passages
                (document_id, passage_number, page_number, content, embedding)
            VALUES
                (:document_id, :passage_number, :page_number, :content,
                 CAST(:embedding AS vector))
        """),
        [
            {
                "document_id": document_id,
                "passage_number": number,
                "page_number": page,
                "content": content,
                "embedding": json.dumps(vector),
            }
            for number, ((page, content), vector) in enumerate(
                zip(passages, vectors, strict=True), start=1
            )
        ],
    )
    return len(passages)