from hashlib import sha256

from app.db.models import OfficialDocument


def detect_document_change(
    pdf_content: bytes,
    existing_document: OfficialDocument | None,
) -> tuple[str, str]:
    new_hash = sha256(pdf_content).hexdigest()

    if existing_document is None:
        return "new", new_hash

    if existing_document.content_hash == new_hash:
        return "unchanged", new_hash

    return "changed", new_hash