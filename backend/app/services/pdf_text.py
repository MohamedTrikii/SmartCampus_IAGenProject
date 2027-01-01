from pathlib import Path

from pypdf import PdfReader


def extract_pdf_pages(file_path: Path) -> list[tuple[int, str]]:
    """Renvoie le numéro et le texte de chaque page du PDF (sans caractère nul, refusé par PostgreSQL)."""
    with file_path.open("rb") as pdf_file:
        reader = PdfReader(pdf_file)
        return [
            (page_number, (page.extract_text() or "").replace("\x00", "").strip())
            for page_number, page in enumerate(reader.pages, start=1)
        ]


def split_pdf_pages(pages: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Découpe le texte de chaque page en passages qui se chevauchent."""
    passage_size = 200
    overlap = 30
    passages = []

    for page_number, text in pages:
        words = text.split()
        for start in range(0, len(words), passage_size - overlap):
            end = start + passage_size
            passages.append((page_number, " ".join(words[start:end])))
            if end >= len(words):
                break

    return passages