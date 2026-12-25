"""Prépare une base de démonstration en une commande (SA-100) et dit ce qui manque encore.

Étapes, toutes relançables sans risque :
  1. données de référence : compte admin et établissements (scripts.seed) ;
  2. catalogue : formations synchronisées depuis les sites officiels (--synchro, accès réseau) ;
  3. documents officiels : une fiche par page ou PDF du corpus RAG (data/processed), créée NON publiée ;
  4. publication (--publier) : décision de la personne qui lance le script, comme le bouton du responsable ;
  5. index RAG : passages et embeddings E5 (scripts.ingest_rag) s'ils manquent ou si le corpus a changé ;
  6. compte candidat de démonstration (DEMO_CANDIDATE_EMAIL / DEMO_CANDIDATE_PASSWORD) ;
  7. bilan : formations, documents publiés, passages indexés, règles d'éligibilité.

Rien n'est inventé : formations et documents viennent des sites officiels ; les règles d'éligibilité ne sont
jamais créées ici, elles restent saisies par les responsables (/rules).

Usage (depuis backend/, après `alembic upgrade head`) :
  python -m scripts.demo                      # bilan + étapes sans publication
  python -m scripts.demo --publier            # publie aussi les documents officiels
  python -m scripts.demo --synchro --publier  # resynchronise d'abord le catalogue
  python -m scripts.demo --dry-run            # n'enregistre rien, montre ce qui serait fait
  python -m scripts.demo --sans-index         # saute l'indexation (poste sans sentence-transformers)
"""
from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.db.models import OfficialDocument, Program, RagChunk, User, UserRole
from app.db.models_rules import BusinessRule, RuleKind
from scripts.ingest_rag import DEFAULT_INPUT, load_chunks

# Pages du corpus qui ne sont pas du contenu officiel : jamais publiées par ce script.
NOT_PUBLISHED = ("/page-d-exemple/",)  # page d'exemple de WordPress, laissée sur le site de l'IIT


@dataclass
class CorpusDocument:
    """Un document du corpus RAG : une page ou un PDF d'un site officiel, avec ses passages."""

    url: str
    title: str
    doc_type: str
    content_hash: str | None
    scraped_at: datetime | None
    chunks: int


@dataclass
class DemoReport:
    programs: int = 0
    documents_created: int = 0
    documents_published: int = 0
    documents_total: int = 0
    published_total: int = 0
    not_published: list[str] = field(default_factory=list)
    chunks_expected: int = 0
    chunks_indexed: int = 0
    index_message: str = ""
    candidate: str = ""
    eligibility_rules: int = 0
    warnings: list[str] = field(default_factory=list)


def corpus_documents(chunks: list[dict]) -> list[CorpusDocument]:
    """Documents distincts du fichier de passages (même URL = même document), dans l'ordre du fichier."""
    documents: dict[str, CorpusDocument] = {}
    for chunk in chunks:
        url = (chunk.get("url") or "").strip()
        if not url:
            continue
        if url not in documents:
            scraped = chunk.get("scraped_at")
            documents[url] = CorpusDocument(
                url=url,
                title=(chunk.get("title") or chunk.get("section_title") or url).strip()[:300],
                doc_type=(chunk.get("doc_type") or "html")[:50],
                content_hash=chunk.get("content_hash") if chunk.get("chunk_index") == 0 else None,
                scraped_at=datetime.fromisoformat(scraped) if scraped else None,
                chunks=0,
            )
        documents[url].chunks += 1
    return list(documents.values())


def register_documents(db: Session, documents: list[CorpusDocument]) -> int:
    """Fiche OfficialDocument pour chaque document (rattachée aux passages par l'URL). Jamais publiée ici ;
    une fiche existante (dépôt d'un PDF, synchronisation) garde ses valeurs et sa décision de publication."""
    existing = set(db.scalars(select(OfficialDocument.source_url).where(
        OfficialDocument.source_url.in_([d.url for d in documents]))).all())
    created = 0
    for document in documents:
        if document.url in existing:
            continue
        db.add(OfficialDocument(
            title=document.title, doc_type=document.doc_type, source_url=document.url,
            content_hash=document.content_hash, http_status=200, is_validated=False,
            last_fetched_at=document.scraped_at,
        ))
        created += 1
    db.flush()
    return created


def publishable(url: str) -> bool:
    return not any(marker in url for marker in NOT_PUBLISHED)


def publish_documents(db: Session, documents: list[CorpusDocument]) -> int:
    """Publie les documents du corpus (sauf NOT_PUBLISHED) : décision explicite de la personne qui lance --publier."""
    urls = [d.url for d in documents if publishable(d.url)]
    published = 0
    for document in db.scalars(select(OfficialDocument).where(OfficialDocument.source_url.in_(urls))).all():
        if not document.is_validated:
            document.is_validated = True
            published += 1
    db.flush()
    return published


def ensure_demo_candidate(db: Session) -> bool:
    """Compte candidat de démonstration ; True s'il vient d'être créé. Un compte existant n'est pas modifié."""
    email = settings.demo_candidate_email.lower()
    if db.scalar(select(User).where(User.email == email)):
        return False
    db.add(User(email=email, password_hash=hash_password(settings.demo_candidate_password),
                full_name="Candidat de démonstration", role=UserRole.candidate))
    db.flush()
    return True


def indexed_chunks(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(RagChunk).where(
        RagChunk.corpus == settings.rag_corpus, RagChunk.embedding_model == settings.rag_embedding_model)) or 0


def default_indexer(input_path: Path) -> str:
    """Calcule les embeddings E5 et remplace le corpus (scripts.ingest_rag) ; ~2 Go de mémoire en plus."""
    from scripts.ingest_rag import ingest

    report = ingest(input_path)
    return f"{report['chunks']} passages indexés avec {report['embedding_model']}"


def prepare_demo(
    db: Session,
    *,
    chunks: list[dict],
    publish: bool = False,
    index: bool = True,
    dry_run: bool = False,
    input_path: Path = DEFAULT_INPUT,
    indexer: Callable[[Path], str] = default_indexer,
) -> DemoReport:
    report = DemoReport()
    documents = corpus_documents(chunks)

    report.documents_created = register_documents(db, documents)
    if publish:
        report.documents_published = publish_documents(db, documents)
        report.not_published = [d.url for d in documents if not publishable(d.url)]
    report.candidate = settings.demo_candidate_email.lower()
    if ensure_demo_candidate(db):
        report.candidate += " (créé)"

    report.chunks_expected = len(chunks)
    if dry_run:
        db.rollback()
    else:
        db.commit()

    report.chunks_indexed = indexed_chunks(db)
    if report.chunks_indexed == report.chunks_expected:
        report.index_message = "à jour"
    elif not index:
        report.index_message = "non indexé (--sans-index)"
    elif dry_run:
        report.index_message = "serait recalculé (--dry-run)"
    else:
        try:
            report.index_message = indexer(input_path)
        except (RuntimeError, ImportError) as error:  # sentence-transformers absent, base sans pgvector…
            report.index_message = f"échec : {error}"
        report.chunks_indexed = indexed_chunks(db)

    report.programs = db.scalar(select(func.count()).select_from(Program).where(Program.is_active.is_(True))) or 0
    report.documents_total = db.scalar(select(func.count()).select_from(OfficialDocument)) or 0
    report.published_total = db.scalar(select(func.count()).select_from(OfficialDocument).where(
        OfficialDocument.is_validated.is_(True))) or 0
    report.eligibility_rules = db.scalar(select(func.count()).select_from(BusinessRule).where(
        BusinessRule.kind == RuleKind.eligibility, BusinessRule.is_active.is_(True))) or 0

    if report.programs == 0:
        report.warnings.append("Aucune formation : relancez avec --synchro (accès aux sites officiels).")
    if report.published_total == 0:
        report.warnings.append("Aucun document publié : le chat répondra sans sources. Relancez avec --publier "
                               "ou publiez-les depuis Gestion › Documents officiels.")
    if report.chunks_indexed < report.chunks_expected:
        report.warnings.append("Index RAG incomplet : installez requirements-rag.txt puis relancez sans --sans-index.")
    if report.eligibility_rules == 0:
        report.warnings.append("Aucune règle d'éligibilité : toutes les formations paraîtront « accessibles » dans "
                               "l'orientation. Elles doivent être saisies par un responsable académique (/rules).")
    if settings.demo_candidate_password == "Candidat123!" or settings.admin_password == "Admin123!":
        report.warnings.append("Mots de passe de démo par défaut : changez-les dans .env hors poste de développement.")
    return report


def format_report(report: DemoReport, dry_run: bool = False) -> str:
    lines = ["", "Démo SmartCampus AI" + (" (dry-run : rien n'est enregistré)" if dry_run else ""), ""]
    lines.append(f"  Formations actives      : {report.programs}")
    lines.append(f"  Documents officiels     : {report.documents_total} (+{report.documents_created} créés)")
    lines.append(f"  Documents publiés       : {report.published_total} (+{report.documents_published} publiés)")
    for url in report.not_published:
        lines.append(f"      non publié (pas du contenu officiel) : {url}")
    lines.append(f"  Passages indexés (RAG)  : {report.chunks_indexed} / {report.chunks_expected} — {report.index_message}")
    lines.append(f"  Règles d'éligibilité    : {report.eligibility_rules}")
    lines.append(f"  Compte admin            : {settings.admin_email}")
    lines.append(f"  Compte candidat de démo : {report.candidate}")
    lines.append("  Mots de passe           : ADMIN_PASSWORD et DEMO_CANDIDATE_PASSWORD du fichier .env")
    if report.warnings:
        lines += ["", "À faire :"] + [f"  - {w}" for w in report.warnings]
    return "\n".join(lines)


def main() -> None:
    from scripts import utf8_console

    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--publier", action="store_true", help="publie les documents officiels du corpus")
    parser.add_argument("--synchro", action="store_true", help="synchronise d'abord le catalogue (réseau)")
    parser.add_argument("--sans-index", action="store_true", help="ne calcule pas les embeddings")
    parser.add_argument("--dry-run", action="store_true", help="n'enregistre rien")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="fichier JSONL des passages")
    args = parser.parse_args()

    from app.db.session import SessionLocal
    from scripts.seed import seed

    with SessionLocal() as db:
        if not args.dry_run:
            seed(db)
    if args.synchro and not args.dry_run:
        from scripts.sync_sites import sync_from_settings
        from app.scraping.sync import format_report as sync_report

        print(sync_report(sync_from_settings("demo")))

    chunks = load_chunks(args.input)
    with SessionLocal() as db:
        report = prepare_demo(db, chunks=chunks, publish=args.publier, index=not args.sans_index,
                              dry_run=args.dry_run, input_path=args.input)
    print(format_report(report, args.dry_run))
    sys.exit(0)


if __name__ == "__main__":
    main()
