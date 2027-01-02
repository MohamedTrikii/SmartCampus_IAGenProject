"""Backend des tests de parcours (SA-101), lancé par frontend/playwright.config.ts.

C'est la vraie application : seuls le LLM, le modèle d'embedding et le serveur d'email sont simulés (réponses déterministes, aucun accès
réseau). Données : catalogue fictif de tests/fixtures, base vidée à chaque lancement.

Base : E2E_DATABASE_URL (PostgreSQL + pgvector, nom terminé par « _e2e », comme dans la CI), sinon SQLite. Avec
SQLite, la similarité est calculée en Python : la requête pgvector n'est vérifiée qu'avec PostgreSQL.

Usage, depuis backend/ : python tests/e2e/serveur.py
"""
import hashlib
import json
import os
import re
import sys
import tempfile
from math import sqrt
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

WORK_DIR = Path(tempfile.mkdtemp(prefix="smartcampus-e2e-"))
DATABASE_URL = os.environ.get("E2E_DATABASE_URL") or f"sqlite:///{(WORK_DIR / 'e2e.db').as_posix()}"
if not DATABASE_URL.startswith("sqlite") and not DATABASE_URL.split("?")[0].endswith("_e2e"):
    sys.exit("Refusé : la base est vidée au lancement, son nom doit se terminer par « _e2e ».")

# avant tout import de l'application : ces valeurs passent avant le fichier .env du poste
os.environ.update(
    DATABASE_URL=DATABASE_URL,
    DOCUMENTS_DIR=str(WORK_DIR / "documents"),
    UPLOAD_DIR=str(WORK_DIR / "uploads"),
    LLM_PROVIDER="fake",
    JWT_SECRET="secret-reserve-aux-tests-de-parcours",
    ADMIN_EMAIL="admin@smartcampus.local",
    ADMIN_PASSWORD="Admin123!",
    CORS_ORIGINS=json.dumps([os.environ.get("E2E_FRONTEND_URL", "http://localhost:3100")]),
    AGENT_ENABLED="true",
    RAG_PRESEARCH="true",
    RAG_INDEX_ON_UPLOAD="true",
    STT_PROVIDER="local",
    SMTP_HOST="smtp.simule.test",
    SMTP_FROM="no-reply@exemple.tn",
    RAG_MIN_SCORE="0.25",  # réglé pour les embeddings simulés ci-dessous, pas pour E5
)

import uvicorn  # noqa: E402
from sqlalchemy import String, cast, func, select, text  # noqa: E402

import app.db.models_agent  # noqa: E402,F401
import app.db.models_rules  # noqa: E402,F401
import app.db.models_workflow  # noqa: E402,F401
from app.agent.tools.documents import PRESEARCH_HEADER  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.db.models import Base, OfficialDocument, RagChunk  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.llm.client import LLMClient, LLMResult, get_llm  # noqa: E402
from app.main import app  # noqa: E402
from app.services import document_indexing, mailer, semantic_search  # noqa: E402
from app.services.speech import Transcription, get_transcriber  # noqa: E402
from scripts.seed import seed  # noqa: E402


class SimulatedEmbedder:
    """Sac de mots haché sur 768 valeurs : deux textes qui partagent des mots sont proches."""

    def encode(self, texts, **_options):
        return [self._vector(re.sub(r"^(query|passage): ", "", t)) for t in texts]

    @staticmethod
    def _vector(content: str) -> list[float]:
        vector = [0.0] * 768
        for word in re.findall(r"\w{4,}", content.casefold()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 768] += 1.0
        norm = sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]


class SimulatedLLM(LLMClient):
    """Cite le premier extrait officiel reçu dans le prompt ; sinon, la réponse du mode `fake`."""

    def chat(self, messages, tools=None, temperature=None):
        system = messages[0]["content"] if messages[0]["role"] == "system" else ""
        if direct := re.search(r"EXTRAITS OFFICIELS\n\[(\d+)\] [^\n]*\n([^\n]+)", system):
            return LLMResult(f"D'après le document officiel : {direct[2][:700]} [{direct[1]}]", "simulé", 0)
        if PRESEARCH_HEADER in system:
            block = system.split(PRESEARCH_HEADER + "\n", 1)[1].split("\n", 1)[0]
            first = json.loads(block)["extraits"][0]
            return LLMResult(f"D'après le document officiel : {first['extrait']} [{first['ref']}]", "simulé", 0)
        return super().chat(messages, tools, temperature)


class SimulatedTranscriber:
    def transcribe(self, data, filename, content_type):
        return Transcription("je cherche une licence en informatique", "fr")


class SimulatedMailServer:
    """Garde les emails au lieu de les envoyer ; lus par les tests sur GET /test/emails."""

    sent: list[dict] = []

    def send_message(self, message):
        self.sent.append({"to": message["To"], "subject": message["Subject"], "body": message.get_content()})

    def quit(self):
        pass


def sqlite_candidates(self, vector, _ignored_sites):
    """Équivalent de `candidate_statement` sans pgvector : documents publiés, seuil et tri par similarité."""
    rows = self.db.execute(
        select(RagChunk, OfficialDocument.title)
        .join(OfficialDocument, cast(OfficialDocument.id, String) == RagChunk.document_id)
        .where(RagChunk.corpus == settings.rag_corpus, OfficialDocument.is_validated.is_(True),
               func.length(RagChunk.content_text) >= settings.rag_min_chunk_chars)
    ).all()
    scored = [(chunk, title, sum(a * float(b) for a, b in zip(vector, chunk.embedding))) for chunk, title in rows]
    return sorted((r for r in scored if r[2] >= settings.rag_min_score), key=lambda r: -r[2])[: settings.rag_top_k]


def reset_database() -> None:
    if engine.dialect.name == "sqlite":
        Base.metadata.create_all(engine)
        semantic_search.SemanticSearchService._fetch_candidates = sqlite_candidates
    else:
        from alembic import command
        from alembic.config import Config

        with engine.begin() as connection:
            connection.execute(text("DROP SCHEMA public CASCADE"))
            connection.execute(text("CREATE SCHEMA public"))
        command.upgrade(Config("alembic.ini"), "head")
    with SessionLocal() as db:
        seed(db, BACKEND / "tests" / "fixtures" / "catalogue_test.json")


if __name__ == "__main__":
    reset_database()
    embedder = SimulatedEmbedder()
    semantic_search._load_embedding_model = document_indexing._load_embedding_model = lambda _name: embedder
    app.dependency_overrides[get_llm] = lambda: SimulatedLLM("fake")
    app.dependency_overrides[get_transcriber] = SimulatedTranscriber
    mailer._connect = SimulatedMailServer
    app.add_api_route("/test/emails", lambda: SimulatedMailServer.sent)
    print(f"Backend de test ({engine.dialect.name}) prêt", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("E2E_BACKEND_PORT", "8100")), log_level="warning")
