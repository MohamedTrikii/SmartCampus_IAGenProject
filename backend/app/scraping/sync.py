"""Synchronisation automatique du catalogue depuis les sites officiels (SA-19).

Pour chaque site : découverte des pages → extraction des formations → comparaison avec la base →
création / mise à jour / désactivation, avec un journal détaillé (`catalog_sync_runs`).

Règles :
- une formation saisie à la main (data_source="manual", ex. via data/catalogue.json) n'est jamais écrasée ;
- une formation n'est désactivée que si sa page répond 404/410 (jamais sur une simple erreur réseau), ou si
  cette page est l'accueil, une page institutionnelle ou (ISB, ISA, 2I2S) une page retirée du menu du site ;
- toutes les pages collectées sont gardées dans `official_documents` (corpus du RAG au sprint 2).
"""
import logging
from collections.abc import Callable
from datetime import date, datetime, timezone
from decimal import Decimal
from app.scraping.document_changes import detect_document_change
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload
from app.api.routes_catalog import apply_program
from app.api.schemas import ProgramIn
from app.db.models import CatalogSyncRun, Institution, OfficialDocument, Program, RagChunk
from app.scraping.extractor import ScrapedProgram, complete_with_llm, content_hash, extract_program, never_program, parse_page
from app.scraping.fetcher import (
    MAX_DOCUMENT_BYTES,
    BytesGetter,
    TECHNICAL_FILE,
    HttpGetter,
    SiteCrawler,
    make_bytes_getter,
    page_key,
    robots_allow,
)
from app.scraping.sources import SiteSource
from pathlib import Path
from uuid import uuid4
ChatFn = Callable[[list[dict]], str]
COMPARED_FIELDS = ("name", "level", "duration_years", "language", "description", "career_outcomes", "source_url")
PDF_CORPUS = "pdf"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _snapshot(program: Program) -> dict:
    return {
        "name": program.name,
        "level": program.level.value if hasattr(program.level, "value") else program.level,
        "duration_years": program.duration_years,
        "language": program.language,
        "description": program.description,
        "career_outcomes": list(program.career_outcomes or []),
        "source_url": program.source_url,
        "bac_sections": sorted({s for r in program.requirements for s in (r.bac_sections or [])}),
        "fees": sorted((f.fee_type, str(Decimal(f.amount).normalize()), f.currency) for f in program.fees),
        "is_active": program.is_active,
    }


def _payload_snapshot(payload: ProgramIn) -> dict:
    return {
        "name": payload.name,
        "level": payload.level.value,
        "duration_years": payload.duration_years,
        "language": payload.language,
        "description": payload.description,
        "career_outcomes": list(payload.career_outcomes),
        "source_url": payload.source_url,
        "bac_sections": sorted({s for r in payload.requirements for s in r.bac_sections}),
        "fees": sorted((f.fee_type, str(Decimal(f.amount).normalize()), f.currency) for f in payload.fees),
        "is_active": True,
    }


def _richness(p: ScrapedProgram) -> int:
    """Quantité d'information officielle extraite (pour départager deux pages au même code)."""
    return (3 * len(p.fees) + 2 * bool(p.duration_years) + len(p.bac_sections) + len(p.career_outcomes)
            + len(p.modules) + bool(p.language) + bool(p.conditions_notes))


def _diff(before: dict, after: dict) -> dict:
    return {k: {"avant": before[k], "apres": after[k]} for k in after if before.get(k) != after[k]}


def _ensure_institution(db: Session, site: SiteSource) -> Institution:
    inst = db.scalar(select(Institution).where(Institution.code == site.institution_code))
    if inst is None:
        inst = Institution(code=site.institution_code, name=site.institution_name, city=site.city, website=site.base_url)
        db.add(inst)
        db.flush()
    elif not inst.website:
        inst.website = site.base_url
    return inst


def _store_document(db: Session, inst: Institution, url: str, html: str, status: int, is_program: bool) -> None:
    page = parse_page(url, html)
    digest = content_hash(page.text)
    doc = db.scalar(select(OfficialDocument).where(OfficialDocument.source_url == url))
    now = _now()
    if doc is None:
        doc = OfficialDocument(source_url=url, institution_id=inst.id, created_at=now, last_changed_at=now)
        db.add(doc)
    elif doc.content_hash != digest:
        doc.last_changed_at = now
    doc.title = (page.title or url)[:300]
    doc.doc_type = "page_formation" if is_program else "page_site"
    doc.content_text = page.text
    doc.content_hash = digest
    doc.http_status = status
    doc.last_fetched_at = now


class DocumentFetchError(ValueError):
    """Le PDF n'a pas pu être récupéré. `status` = code HTTP (0 = réseau, None = contenu refusé) : SA-50 distingue
    un retrait définitif (404/410) d'une erreur temporaire."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _check_pdf_change(
    db: Session, url: str, pdf_content: bytes
) -> tuple[str, str]:
    existing_document = db.scalar(
        select(OfficialDocument).where(OfficialDocument.source_url == url)
    )
    return detect_document_change(pdf_content, existing_document)


def _fetch_and_check_pdf(db: Session, url: str, http_get: BytesGetter) -> tuple[str, str, bytes]:
    if not robots_allow(url, http_get):
        raise DocumentFetchError("robots.txt interdit la lecture de ce document.", 403)
    status, pdf_content = http_get(url)
    if status != 200:
        raise DocumentFetchError(f"Le PDF n'est pas accessible (HTTP {status}).", status)
    if len(pdf_content) > MAX_DOCUMENT_BYTES:
        raise DocumentFetchError("Le PDF dépasse 10 Mio.")
    if not pdf_content.startswith(b"%PDF-"):
        raise DocumentFetchError("L'URL n'a pas renvoyé un PDF.")

    state, digest = _check_pdf_change(db, url, pdf_content)
    return state, digest, pdf_content


def sync_pdf_document(
    db: Session,
    url: str,
    title: str,
    storage_dir: Path,
    *,
    http_get: BytesGetter | None = None,
    index_pdf: Callable[[Session, OfficialDocument], None] | None = None,
) -> tuple[str, int]:
    """Synchronise un PDF et ses passages, en conservant la dernière version validée en cas d'échec."""
    try:
        state, digest, pdf_content = _fetch_and_check_pdf(
            db, url, http_get or make_bytes_getter()
        )
    except DocumentFetchError as exc:
        if exc.status not in (404, 410):
            raise

        try:
            doc = db.scalar(
                select(OfficialDocument)
                .where(OfficialDocument.source_url == url)
                .with_for_update()
            )
            if doc is None:
                raise exc

            doc.http_status = exc.status
            db.execute(
                delete(RagChunk).where(
                    RagChunk.corpus == PDF_CORPUS,
                    RagChunk.document_id == str(doc.id),
                )
            )
            db.commit()
        except Exception:
            db.rollback()
            raise

        return "removed", doc.id

    doc = db.scalar(
        select(OfficialDocument).where(OfficialDocument.source_url == url)
    )
    now = _now()
    new_path = None
    previous_path = Path(doc.file_path) if doc is not None and doc.file_path else None

    try:
        if doc is None:
            doc = OfficialDocument(
                source_url=url,
                title=title,
                doc_type="brochure",
                created_at=now,
            )
            db.add(doc)

        if state != "unchanged":
            storage_dir.mkdir(parents=True, exist_ok=True)
            new_path = storage_dir / f"{uuid4().hex}.pdf"
            new_path.write_bytes(pdf_content)
            doc.file_path = str(new_path)
            doc.content_hash = digest
            doc.last_changed_at = now

        doc.last_fetched_at = now
        doc.http_status = 200
        db.flush()
        document_id = doc.id

        if index_pdf is not None:
            has_passages = db.scalar(
                select(RagChunk.chunk_id)
                .where(
                    RagChunk.corpus == PDF_CORPUS,
                    RagChunk.document_id == str(document_id),
                )
                .limit(1)
            ) is not None
            if state != "unchanged" or not has_passages:
                index_pdf(db, doc)

        db.commit()
    except Exception:
        db.rollback()
        if new_path is not None:
            new_path.unlink(missing_ok=True)
        raise

    if previous_path is not None and new_path is not None:
        try:
            storage_root = storage_dir.resolve()
            old_file = previous_path.resolve()
            current_file = new_path.resolve()
            if old_file.parent == storage_root and old_file != current_file:
                old_file.unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning(
                "Impossible de retirer l'ancienne version du PDF : %s",
                previous_path,
                exc_info=True,
            )

    return state, document_id



def sync_site(
    db: Session,
    site: SiteSource,
    http_get: HttpGetter,
    llm_chat: ChatFn | None = None,
    today: date | None = None,
) -> tuple[dict, list[dict], list[str]]:
    stats = dict(pages=0, programs_found=0, created=0, updated=0, unchanged=0, deactivated=0, ignored_manual=0, errors=0)
    changes: list[dict] = []
    errors: list[str] = []

    crawler = SiteCrawler(site, http_get)
    urls = crawler.discover()
    errors.extend(f"[{site.institution_code}] {e}" for e in crawler.errors)
    if not urls or all(crawler.fetch(u).status == 0 for u in urls[:1]):
        errors.append(f"[{site.institution_code}] site injoignable ({site.base_url}) : aucune modification")
        stats["errors"] = len(errors)
        return stats, changes, errors

    inst = _ensure_institution(db, site)
    seen_codes: set[str] = set()

    menu = crawler.menu_pages() if site.menu_only else None
    if menu is not None and not menu:
        errors.append(f"[{site.institution_code}] menu du site illisible ({site.base_url}) : formations non modifiées")

    # 1) lecture de toutes les pages ; si deux pages donnent le même code, on garde la plus complète
    extracted: dict[str, tuple[str, str, ScrapedProgram]] = {}
    for url in crawler.program_candidates(urls):
        res = crawler.fetch(url)
        if res.status != 200 or not res.html:
            continue
        stats["pages"] += 1
        scraped = extract_program(site, url, res.html, today)
        if scraped is not None and menu is not None and page_key(url) not in menu:
            # formation absente du menu : page oubliée, ni proposée ni citée par le chat
            old = db.scalar(select(OfficialDocument).where(OfficialDocument.source_url == url)) if menu else None
            if old is not None and old.is_validated:
                old.is_validated = False
                changes.append({"code": old.title, "action": "document_retire", "url": url})
            continue
        _store_document(db, inst, url, res.html, res.status, scraped is not None)
        if scraped is None:
            continue
        previous = extracted.get(scraped.code)
        if previous is None or _richness(scraped) > _richness(previous[2]):
            extracted[scraped.code] = (url, res.html, scraped)

    # 2) création / mise à jour des formations
    for code, (url, html, scraped) in extracted.items():
        seen_codes.add(code)
        stats["programs_found"] += 1
        if llm_chat is not None:
            scraped = complete_with_llm(scraped, html, llm_chat)

        try:
            payload = ProgramIn.model_validate(scraped.to_program_in())
        except ValidationError as exc:
            err = exc.errors()[0]
            errors.append(f"[{site.institution_code}] {url} : {'.'.join(map(str, err['loc']))} — {err['msg']}")
            continue

        program = db.scalar(
            select(Program)
            .where(Program.code == payload.code)
            .options(selectinload(Program.requirements), selectinload(Program.fees))
        )
        if program is not None and program.data_source == "manual":
            stats["ignored_manual"] += 1
            changes.append({"code": payload.code, "action": "ignoree_saisie_manuelle", "url": url})
            continue
        if program is not None and program.page_hash == scraped.page_hash and program.is_active:
            program.last_synced_at = _now()
            stats["unchanged"] += 1
            continue

        is_new = program is None
        before = {} if is_new else _snapshot(program)
        target = Program() if is_new else program
        try:
            with db.begin_nested():
                apply_program(db, target, payload)
                target.data_source = "scraped"
                target.page_hash = scraped.page_hash
                target.last_synced_at = _now()
                target.is_active = True
                if is_new:
                    db.add(target)
        except HTTPException as exc:
            errors.append(f"[{site.institution_code}] {payload.code} : {exc.detail}")
            continue

        after = _payload_snapshot(payload)
        diff = after if is_new else _diff(before, after)
        stats["created" if is_new else "updated"] += 1
        changes.append({
            "code": payload.code, "action": "creee" if is_new else "mise_a_jour", "url": url,
            "extrait_par": scraped.extracted_by, "champs": diff,
        })

    # formations synchronisées précédemment dont la page a disparu (404 / 410) → désactivées
    previous = db.scalars(
        select(Program).where(
            Program.institution_id == inst.id, Program.data_source == "scraped", Program.is_active.is_(True)
        )
    ).all()
    for program in previous:
        if program.code in seen_codes or not program.source_url:
            continue
        # seen_codes : si aucune formation n'a été reconnue, le site a changé et on ne désactive rien
        off_menu = bool(menu and seen_codes) and page_key(program.source_url) not in menu
        if never_program(site, program.source_url) or off_menu:
            program.is_active = False
            stats["deactivated"] += 1
            changes.append({"code": program.code, "action": "desactivee", "url": program.source_url,
                            "raison": "absente du menu du site" if off_menu else
                            "page institutionnelle, pas une formation"})
            continue
        status = crawler.fetch(program.source_url).status
        if status in (404, 410):
            program.is_active = False
            program.last_synced_at = _now()
            stats["deactivated"] += 1
            changes.append({"code": program.code, "action": "desactivee", "url": program.source_url, "http": status})

    # fichiers techniques et pages périmées d'une ancienne synchronisation : le chat ne doit pas les citer
    for doc in db.scalars(select(OfficialDocument).where(
            OfficialDocument.institution_id == inst.id, OfficialDocument.doc_type.in_(("page_site", "page_formation")),
            OfficialDocument.is_validated.is_(True))):
        url = (doc.source_url or "").lower()
        if TECHNICAL_FILE.search(url) or any(part in url for part in site.stale_url_parts):
            doc.is_validated = False
            changes.append({"code": doc.title, "action": "document_retire", "url": doc.source_url})

    if stats["pages"] == 0:
        errors.append(f"[{site.institution_code}] aucune page lisible ({site.base_url}) : site protégé contre "
                      "les robots ou indisponible — aucune modification")
    elif stats["programs_found"] == 0 and site.expects_programs:
        errors.append(f"[{site.institution_code}] {stats['pages']} pages lues mais aucune formation reconnue : "
                      "vérifier l'extracteur sur une page réelle")
    stats["errors"] = len(errors)
    return stats, changes, errors


def run_sync(
    db: Session,
    sites: list[SiteSource],
    http_get: HttpGetter,
    trigger: str = "cli",
    dry_run: bool = False,
    llm_chat: ChatFn | None = None,
    today: date | None = None,
) -> CatalogSyncRun:
    """Synchronise tous les sites. En --dry-run, rien n'est enregistré sauf le journal de l'exécution."""
    all_stats: dict[str, dict] = {}
    all_changes: list[dict] = []
    all_errors: list[str] = []
    started = _now()

    for site in sites:
        try:
            with db.begin_nested():
                stats, changes, errors = sync_site(db, site, http_get, llm_chat, today)
        except Exception as exc:  # une panne sur un site n'empêche pas les autres
            stats, changes, errors = {"errors": 1}, [], [f"[{site.institution_code}] erreur inattendue : {exc!r}"]
        all_stats[site.institution_code] = stats
        all_changes.extend(changes)
        all_errors.extend(errors)

    if dry_run:
        db.rollback()
    ok_sites = [c for c, s in all_stats.items() if s.get("pages", 0) > 0]
    status = "failed" if not ok_sites else ("partial" if all_errors else "success")
    run = CatalogSyncRun(
        trigger=trigger, dry_run=dry_run, status=status, started_at=started, finished_at=_now(),
        stats=all_stats, changes=all_changes, errors=all_errors,
    )
    db.add(run)
    db.commit()
    return run


def format_report(run: CatalogSyncRun) -> str:
    lines = [f"Synchronisation #{run.id} ({run.trigger}{', dry-run' if run.dry_run else ''}) : {run.status}"]
    for code, s in run.stats.items():
        lines.append(
            f"  {code:5} pages={s.get('pages', 0):3} formations={s.get('programs_found', 0):3} "
            f"créées={s.get('created', 0)} maj={s.get('updated', 0)} inchangées={s.get('unchanged', 0)} "
            f"désactivées={s.get('deactivated', 0)} manuelles={s.get('ignored_manual', 0)} erreurs={s.get('errors', 0)}"
        )
    for c in run.changes:
        detail = ", ".join(c.get("champs", {}).keys()) if c["action"] == "mise_a_jour" else c.get("url", "")
        lines.append(f"  • {c['action']:24} {c['code']:40} {detail}")
    lines += [f"  ⚠️ {e}" for e in run.errors]
    return "\n".join(lines)
