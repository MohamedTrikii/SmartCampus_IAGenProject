"""Recherche des passages RAG publiés et accessibles aux candidats."""

import hashlib
import logging
import re
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from functools import lru_cache
from math import sqrt

from sqlalchemy import String, cast, func, or_, select, tuple_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import OfficialDocument, RagChunk
from app.domain.schools import from_another_school, named_schools, sites_to_ignore

log = logging.getLogger("smartcampus.rag.search")

# deux passages presque identiques ; à 0,95 un passage différent de la même page était supprimé (SA-58)
DUPLICATE_SIMILARITY = 0.98
# un passage plus court est complété par ses voisins courts de la même page : la réponse est souvent dans le morceau
# d'à côté (liste séparée de son titre, frais séparés du nom de la formation)
NEIGHBOUR_MAX_CHARS = 1000


class SemanticSearchUnavailable(Exception):
    """L'encodeur ou la base de recherche n'est pas disponible."""


@dataclass(frozen=True)
class SearchPassage:
    chunk_id: str
    document_id: str
    title: str
    version: str | None
    page: int | None
    section: str | None
    text: str
    score: float
    embedding: list[float]
    url: str | None = None
    index: int | None = None  # position du passage dans son document


def _normalized_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    left_norm = sqrt(sum(value * value for value in left))
    right_norm = sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=True)) / (left_norm * right_norm)


def _is_expired(value, now: datetime) -> bool:
    """Date ISO 8601 (`Z` ou `+00:00`, ou date seule) ; une valeur illisible est traitée comme expirée."""
    if value in (None, ""):
        return False
    try:
        expires = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        log.warning("Date d'expiration illisible dans un passage RAG : exclu par prudence")
        return True
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return expires < now


@lru_cache(maxsize=2)
def _load_embedding_model(model_name: str):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise SemanticSearchUnavailable(
            "Installez les dépendances RAG avec `pip install -r requirements-rag.txt`."
        ) from exc
    return SentenceTransformer(model_name)


class SemanticSearchService:
    def __init__(self, db: Session, embedder=None):
        self.db = db
        self.embedder = embedder

    def _embed_query(self, question: str) -> list[float]:
        try:
            model = self.embedder or _load_embedding_model(settings.rag_embedding_model)
            encoded = model.encode(
                [f"query: {question}"],
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            vector = [float(value) for value in encoded[0]]
        except SemanticSearchUnavailable:
            raise
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            log.error("Échec de vectorisation de la requête (%s)", type(exc).__name__)
            raise SemanticSearchUnavailable("Le modèle d'embedding est indisponible.") from exc
        if len(vector) != 768:
            raise SemanticSearchUnavailable("Le modèle d'embedding doit produire 768 dimensions.")
        return vector

    @staticmethod
    def candidate_statement(vector: list[float], ignored_sites: list[str]):
        """Construit la requête avec les règles de publication côté base (l'expiration est vérifiée ensuite).

        `ignored_sites` : sites des écoles dont la question ne parle pas. Un PDF déposé (sans adresse) reste cherché.
        """
        metadata = RagChunk.chunk_metadata
        status = metadata["status"].as_string()
        archived = metadata["archived"].as_boolean()
        deleted = metadata["deleted"].as_boolean()
        distance = RagChunk.embedding.cosine_distance(vector)

        return (
            select(RagChunk, OfficialDocument.title, (1.0 - distance).label("score"))
            .join(
                OfficialDocument,
                or_(
                    cast(OfficialDocument.id, String) == RagChunk.document_id,
                    metadata["url"].as_string() == OfficialDocument.source_url,
                ),
            )
            .where(
                RagChunk.corpus == settings.rag_corpus,
                func.length(RagChunk.content_text) >= settings.rag_min_chunk_chars,
                OfficialDocument.is_validated.is_(True),
                or_(OfficialDocument.http_status.is_(None), OfficialDocument.http_status == 200),
                or_(status.is_(None), status == "published"),
                or_(archived.is_(None), archived.is_(False)),
                or_(deleted.is_(None), deleted.is_(False)),
                distance <= 1.0 - settings.rag_min_score,
                *(or_(OfficialDocument.source_url.is_(None),
                      OfficialDocument.source_url.not_like(f"%://{site}/%")) for site in ignored_sites),
            )
            .order_by(distance)
            .limit(settings.rag_top_k)
        )

    def _fetch_candidates(self, vector: list[float], ignored_sites: list[str]):
        return self.db.execute(self.candidate_statement(vector, ignored_sites)).all()

    def _fetch_neighbours(self, keys: set[tuple[str, int]]):
        """Passages (document, position) du corpus ; le document est déjà vérifié par `candidate_statement`."""
        return self.db.scalars(select(RagChunk).where(
            RagChunk.corpus == settings.rag_corpus,
            tuple_(RagChunk.document_id, RagChunk.chunk_index).in_(keys))).all()

    def with_neighbours(self, passages: list[SearchPassage]) -> list[SearchPassage]:
        """Ajoute au texte des passages courts celui des voisins courts ; un voisin n'est donné qu'une fois."""
        short = [p for p in passages if p.index is not None and len(p.text) < NEIGHBOUR_MAX_CHARS]
        if not short:
            return passages
        try:
            rows = self._fetch_neighbours({(p.document_id, p.index + step) for p in short for step in (-1, 1)})
        except SQLAlchemyError as exc:
            log.error("Échec d'accès à la base vectorielle (%s)", type(exc).__name__)
            raise SemanticSearchUnavailable("La recherche documentaire est temporairement indisponible.") from exc
        now = datetime.now(timezone.utc)
        around = {}
        for chunk in rows:
            metadata = chunk.chunk_metadata or {}
            hidden = (metadata.get("status") not in (None, "published") or metadata.get("archived")
                      or metadata.get("deleted") or _is_expired(metadata.get("expires_at"), now))
            if not hidden and len(chunk.content_text) < NEIGHBOUR_MAX_CHARS:
                around[(chunk.document_id, chunk.chunk_index)] = chunk
        given: set[str] = set()
        completed = []
        for passage in passages:
            if passage.chunk_id in given:
                continue
            given.add(passage.chunk_id)
            texts = [passage.text]
            if passage in short:
                for step in (-1, 1):
                    chunk = around.get((passage.document_id, passage.index + step))
                    if chunk is not None and chunk.chunk_id not in given:
                        given.add(chunk.chunk_id)
                        texts.insert(0 if step < 0 else len(texts), chunk.content_text)
            completed.append(replace(passage, text="\n".join(texts)))
        return completed

    def search(self, question: str, *, limit: int | None = None) -> list[SearchPassage]:
        vector = self._embed_query(question)
        try:
            rows = self._fetch_candidates(vector, sites_to_ignore(question))
        except SQLAlchemyError as exc:
            log.error("Échec d'accès à la base vectorielle (%s)", type(exc).__name__)
            raise SemanticSearchUnavailable("La recherche documentaire est temporairement indisponible.") from exc

        now = datetime.now(timezone.utc)
        candidates = []
        for chunk, document_title, score in rows:
            metadata = chunk.chunk_metadata or {}
            if _is_expired(metadata.get("expires_at"), now):
                continue
            candidates.append(
                SearchPassage(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    title=str(metadata.get("title") or document_title),
                    version=metadata.get("version"),
                    page=metadata.get("page_number", metadata.get("page")),
                    section=metadata.get("section_title", metadata.get("section")),
                    text=chunk.content_text,
                    score=float(score),
                    embedding=[float(value) for value in chunk.embedding],
                    url=metadata.get("url"),
                    index=chunk.chunk_index,
                )
            )

        candidates.sort(key=lambda passage: passage.score, reverse=True)
        unique: list[SearchPassage] = []
        # sans école nommée, les autres sites ne prennent pas toutes les places : l'IIT doit rester visible
        others_left = None if named_schools(question) else settings.rag_max_other_schools
        seen_hashes: set[str] = set()
        for passage in candidates:
            normalized = _normalized_text(passage.text)
            digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
            if digest in seen_hashes:
                continue
            duplicate = any(
                _cosine(passage.embedding, kept.embedding) > DUPLICATE_SIMILARITY
                or (
                    passage.document_id == kept.document_id
                    and (
                        normalized in _normalized_text(kept.text)
                        or _normalized_text(kept.text) in normalized
                    )
                )
                for kept in unique
            )
            if duplicate:
                continue
            if others_left is not None and from_another_school(passage.url):
                if others_left <= 0:
                    continue
                others_left -= 1
            seen_hashes.add(digest)
            unique.append(passage)
        return unique[: max(0, limit if limit is not None else settings.rag_max_sources)]
