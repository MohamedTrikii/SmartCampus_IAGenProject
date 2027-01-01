"""SA-100 : script de préparation de la démo (scripts/demo.py). Aucun modèle d'embeddings ni accès réseau."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select

from app.core.config import settings
from app.db.models import OfficialDocument, RagChunk, User, UserRole
from scripts.demo import corpus_documents, format_report, prepare_demo
from scripts.ingest_rag import DEFAULT_INPUTS, load_corpus


def chunk(url: str, index: int, title: str = "Page", text: str = "texte") -> dict:
    return {"chunk_id": f"{url}#{index}", "chunk_index": index, "document_id": url, "url": url, "title": title,
            "doc_type": "html", "content_hash": f"h-{url}", "scraped_at": "2026-12-02T15:22:08+00:00", "text": text}


CHUNKS = [
    chunk("https://iit.tn/licences/", 0, "Licences"),
    chunk("https://iit.tn/licences/", 1, "Licences"),
    chunk("https://iit.tn/frais/", 0, "Frais de scolarité"),
    chunk("https://iit.tn/page-d-exemple/", 0, "Page d'exemple"),
]


def no_index(_path):
    raise AssertionError("l'index ne doit pas être recalculé ici")


def documents(db) -> dict[str, bool]:
    return {d.source_url: d.is_validated for d in db.scalars(select(OfficialDocument)).all()}


def test_corpus_documents_groups_chunks_by_url():
    docs = corpus_documents(CHUNKS)
    assert [(d.url, d.title, d.chunks) for d in docs] == [
        ("https://iit.tn/licences/", "Licences", 2),
        ("https://iit.tn/frais/", "Frais de scolarité", 1),
        ("https://iit.tn/page-d-exemple/", "Page d'exemple", 1),
    ]
    assert docs[0].content_hash == "h-https://iit.tn/licences/" and docs[0].scraped_at.year == 2026


def test_documents_are_registered_unpublished_by_default(db):
    report = prepare_demo(db, chunks=CHUNKS, index=False, indexer=no_index)
    assert report.documents_created == 3
    assert documents(db) == {u: False for u in ("https://iit.tn/licences/", "https://iit.tn/frais/",
                                                 "https://iit.tn/page-d-exemple/")}
    assert any("Aucun document publié" in w for w in report.warnings)


def test_publish_is_explicit_and_skips_non_official_pages(db):
    report = prepare_demo(db, chunks=CHUNKS, publish=True, index=False, indexer=no_index)
    assert report.documents_published == 2
    assert documents(db) == {"https://iit.tn/licences/": True, "https://iit.tn/frais/": True,
                             "https://iit.tn/page-d-exemple/": False}
    assert report.not_published == ["https://iit.tn/page-d-exemple/"]
    assert "non publié (pas du contenu officiel) : https://iit.tn/page-d-exemple/" in format_report(report)


def test_script_is_idempotent_and_keeps_existing_decisions(db):
    # document déjà déposé et retiré par un responsable : le script ne le recrée ni ne le republie sans --publier
    db.add(OfficialDocument(title="Frais (dépôt manuel)", doc_type="pdf", source_url="https://iit.tn/frais/",
                            is_validated=False))
    db.commit()
    first = prepare_demo(db, chunks=CHUNKS, index=False, indexer=no_index)
    second = prepare_demo(db, chunks=CHUNKS, index=False, indexer=no_index)
    assert (first.documents_created, second.documents_created) == (2, 0)
    assert db.scalar(select(func.count()).select_from(OfficialDocument)) == 3
    assert db.scalar(select(OfficialDocument.title).where(OfficialDocument.source_url == "https://iit.tn/frais/")) \
        == "Frais (dépôt manuel)"


def test_demo_candidate_is_created_once(db):
    prepare_demo(db, chunks=CHUNKS, index=False, indexer=no_index)
    report = prepare_demo(db, chunks=CHUNKS, index=False, indexer=no_index)
    users = db.scalars(select(User).where(User.email == settings.demo_candidate_email.lower())).all()
    assert len(users) == 1 and users[0].role == UserRole.candidate
    assert report.candidate == settings.demo_candidate_email.lower()  # pas « (créé) » la deuxième fois


def test_demo_candidate_can_sign_in(client, db):
    prepare_demo(db, chunks=CHUNKS, index=False, indexer=no_index)
    db.rollback()  # libère la connexion SQLite partagée avec l'API
    r = client.post("/api/v1/auth/login",
                    data={"username": settings.demo_candidate_email, "password": settings.demo_candidate_password})
    assert r.status_code == 200, r.text


def test_dry_run_writes_nothing(db):
    report = prepare_demo(db, chunks=CHUNKS, publish=True, dry_run=True, indexer=no_index)
    assert report.documents_created == 3 and report.index_message == "serait recalculé (--dry-run)"
    assert documents(db) == {}
    assert db.scalar(select(func.count()).select_from(User).where(
        User.email == settings.demo_candidate_email.lower())) == 0


def test_index_is_built_only_when_missing(db):
    calls = []

    def fake_indexer(path):
        calls.append(path)
        for c in CHUNKS:
            db.add(RagChunk(corpus=settings.rag_corpus, chunk_id=c["chunk_id"], document_id=c["document_id"],
                            chunk_index=c["chunk_index"], content_text=c["text"], chunk_metadata={"url": c["url"]},
                            embedding=[0.1] * 768, embedding_model=settings.rag_embedding_model))
        db.commit()
        return "4 passages indexés"

    first = prepare_demo(db, chunks=CHUNKS, indexer=fake_indexer)
    second = prepare_demo(db, chunks=CHUNKS, indexer=no_index)
    assert len(calls) == 1
    assert (first.chunks_indexed, first.index_message) == (4, "4 passages indexés")
    assert second.index_message == "à jour"
    assert not any("Index RAG incomplet" in w for w in second.warnings)


def test_missing_embedding_dependencies_are_reported(db):
    def broken(_path):
        raise RuntimeError("Install the embedding dependencies")

    report = prepare_demo(db, chunks=CHUNKS, indexer=broken)
    assert report.index_message.startswith("échec : Install the embedding dependencies")
    assert any("Index RAG incomplet" in w for w in report.warnings)


def test_rules_are_never_invented(db):
    report = prepare_demo(db, chunks=CHUNKS, publish=True, index=False, indexer=no_index)
    assert report.eligibility_rules == 0
    assert any("responsable académique doit valider" in w for w in report.warnings)


def test_real_corpus_file_maps_every_chunk_to_one_document():
    """Les vrais fichiers data/processed : chaque passage a une URL, une URL = un document (jointure du RAG)."""
    chunks = load_corpus(DEFAULT_INPUTS)
    docs = corpus_documents(chunks)
    assert all(c.get("url") for c in chunks)
    assert sum(d.chunks for d in docs) == len(chunks)
    assert len({d.url for d in docs}) == len(docs)
    assert all(len(d.url) <= 500 and d.title for d in docs)  # tient dans official_documents


# --- créneaux d'entretien de démonstration ---

FRIDAY_EVENING = datetime(2027, 1, 8, 18, 0, tzinfo=timezone.utc)


def test_next_working_days_skip_the_weekend():
    from scripts.demo import next_working_days

    # vendredi 8 janvier 2027 → lundi, mardi, mercredi
    assert next_working_days(date(2027, 1, 8), 3) == [date(2027, 1, 11), date(2027, 1, 12), date(2027, 1, 13)]


def test_demo_slots_are_created_once_marked_as_demo(db):
    from app.db.models_workflow import AvailabilitySlot
    from scripts.demo import DEMO_SLOT_LOCATION, TUNIS, ensure_demo_slots

    assert ensure_demo_slots(db, now=FRIDAY_EVENING) == 9
    assert ensure_demo_slots(db, now=FRIDAY_EVENING) == 0  # relançable

    slots = db.scalars(select(AvailabilitySlot).order_by(AvailabilitySlot.starts_at)).all()
    admin_id = db.scalar(select(User.id).where(User.email == settings.admin_email.lower()))
    assert {s.interviewer_id for s in slots} == {admin_id}
    assert {s.location for s in slots} == {DEMO_SLOT_LOCATION} and "Démo" in DEMO_SLOT_LOCATION
    starts = [s.starts_at.replace(tzinfo=s.starts_at.tzinfo or timezone.utc).astimezone(TUNIS)
              for s in slots]
    assert {(s.day, s.hour) for s in starts} == {(d, h) for d in (11, 12, 13) for h in (9, 10, 11)}
    assert all(s.ends_at - s.starts_at == timedelta(minutes=30) for s in slots)
    assert not any(s.is_booked for s in slots)


def test_demo_slots_top_up_without_duplicates(db):
    from app.db.models_workflow import AvailabilitySlot
    from scripts.demo import ensure_demo_slots

    ensure_demo_slots(db, now=FRIDAY_EVENING)
    booked = db.scalars(select(AvailabilitySlot)).first()
    booked.is_booked = True  # un candidat a réservé : il manque un créneau libre
    db.flush()

    assert ensure_demo_slots(db, now=FRIDAY_EVENING) == 0  # mêmes heures déjà prises : rien en double
    assert db.scalar(select(func.count()).select_from(AvailabilitySlot)) == 9


def test_report_counts_free_slots_and_dry_run_creates_none(db):
    from app.db.models_workflow import AvailabilitySlot

    dry = prepare_demo(db, chunks=CHUNKS, index=False, indexer=no_index, dry_run=True)
    assert dry.slots_created == 9
    assert db.scalar(select(func.count()).select_from(AvailabilitySlot)) == 0

    report = prepare_demo(db, chunks=CHUNKS, index=False, indexer=no_index)
    assert (report.slots_created, report.slots_free) == (9, 9)
    assert "Créneaux libres à venir : 9 (+9 créés pour la démo)" in format_report(report)
    assert not any("Aucun créneau" in w for w in report.warnings)
