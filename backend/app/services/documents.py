from pathlib import Path
from uuid import uuid4

from sqlalchemy.orm import Session

from app.db.models import Institution, OfficialDocument


def save_official_document(
    db: Session,
    *,
    pdf_content: bytes,
    title: str,
    doc_type: str,
    storage_dir: Path,
    institution_id: int | None = None,
) -> int:
    title = title.strip()
    doc_type = doc_type.strip()

    if not title or len(title) > 300:
        raise ValueError("Le titre doit contenir entre 1 et 300 caractères.")
    if not doc_type or len(doc_type) > 50:
        raise ValueError("Le type doit contenir entre 1 et 50 caractères.")
    if not pdf_content.startswith(b"%PDF-"):
        raise ValueError("Le fichier doit commencer par une signature PDF.")
    if institution_id is not None and db.get(Institution, institution_id) is None:
        raise ValueError("Établissement introuvable.")

    # Créer le dossier si nécessaire et donner au fichier un nom unique.
    storage_dir.mkdir(parents=True, exist_ok=True)
    file_path = storage_dir / f"{uuid4().hex}.pdf"

    try:
        # Enregistrer le PDF, puis sa fiche dans PostgreSQL.
        file_path.write_bytes(pdf_content)
        document = OfficialDocument(
            title=title,
            doc_type=doc_type,
            institution_id=institution_id,
            file_path=str(file_path),
        )
        db.add(document)
        db.flush()  # Exécute l'insertion et récupère l'identifiant.
        document_id = document.id
        db.commit()
    except Exception:
        db.rollback()
        file_path.unlink(missing_ok=True)
        raise

    return document_id