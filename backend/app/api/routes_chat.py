"""Conversation multi-tours avec mémoire (SA-35), accessible sans compte (SA-24) ou connecté (SA-27).

- Mémoire courte : les N derniers messages (CHAT_HISTORY_WINDOW) sont renvoyés au LLM à chaque tour.
- Mémoire longue : `conversations.memory` (profil scolaire) remplie par l'agent (SA-66).
- Agent (SA-62) : le LLM peut appeler les outils du registre (docs/agent.md) ; AGENT_ENABLED=false = Sprint 1.
- Contexte officiel : en attendant le RAG, les formations actives (et leurs frais officiels) sont injectées.

Qui voit quoi :
- visiteur anonyme (X-Session-Id non rattaché)  → uniquement les conversations de SA session ;
- utilisateur connecté (JWT)                    → toutes les conversations de toutes ses sessions ;
- JWT + X-Session-Id non rattaché               → la session est rattachée au compte ;
- session rattachée à un compte SANS son JWT    → 401 (après déconnexion, le poste ne montre plus l'historique).
"""
import logging
import os
import re
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.agent.account import login_note, login_required, normalize, required_demarche
from app.agent.graph import AgentResult, NoTools, run_agent
from app.agent.prompts import agent_instructions
from app.agent.registry import RegistryExecutor, ToolContext
from app.agent.security import PENDING_KEY, PENDING_MINUTES, new_pending, resolve_pending
from app.agent.tools import REGISTRY
from app.agent.tools import documents
from app.agent.tools.interview import INTERVIEW_SESSION_KEY
from app.api.deps import CurrentUser, DbDep, OptionalUser, OptionalVisitor
from app.api.routes_auth import new_visitor_session
from app.api.routes_rules import active_rules
from app.api.schemas import (
    ChatIn,
    ChatOut,
    ChatPendingActionOut,
    ChatSourceOut,
    ConversationOut,
    MessageOut,
    RagAskIn,
    RagAskOut,
    RagSourceOut,
)
from app.core.config import settings
from app.core.errors import ApiError
from app.core.rate_limit import chat_rate_limit
from app.db.models import Conversation, Message, MessageRole, OfficialDocument, Program, User, UserRole, VisitorSession
from app.db.models_rules import RuleKind
from app.domain.grounding import check_reply
from app.domain.rules import describe_rule
from app.llm.client import SYSTEM_PROMPT, LLMBadOutput, LLMClient, LLMUnavailable, get_llm
from app.llm.derja import vocabulary_note
from app.llm.language import detect_language
from app.llm.quality import is_broken
from app.services import direct_answer
from app.services.jev import JevClassifier
from app.services.rag_answer import RagAnswerService, search_query
from app.services.semantic_search import SemanticSearchService, SemanticSearchUnavailable

router = APIRouter(prefix="/chat", tags=["chat"])
log = logging.getLogger("smartcampus.chat")

LANG_HINT = {
    "fr": "The candidate is writing in French: respond in French.",
    "ar": "The candidate is writing in Arabic: respond in Arabic.",
    "tn": "The candidate is writing in Tunisian dialect using Arabic letters: respond in Tunisian dialect.",
    "arabizi": "The candidate is writing in Tunisian Arabizi using Latin letters and digits 3, 7, 9, 5: respond in Arabizi.",
}
# CHAT_DIALECT_REPLY=fr : on comprend le dialecte, on répond en français. Textes fixes, à relire par l'équipe.
FRENCH_REPLY_HINT = ("The candidate is not writing in French, but reads it: respond in simple, correct FRENCH only. "
                     "Never write in Tunisian dialect, Arabizi or Arabic.")
FRENCH_REPLY_NOTE = {
    "tn": "تنجم تكتب بالتونسي، أما نجاوبك بالفرنسية باش تكون المعلومة دقيقة.",
    "arabizi": "Tnajem tekteb bel tounsi, ama njewbek bel français bech tkoun el ma3louma s7i7a.",
    "ar": "يمكنك الكتابة بالعربية، وأجيبك بالفرنسية حتى تكون المعلومة دقيقة.",
}


def _without_note(text: str) -> str:
    """Le modèle ne relit pas la phrase en dialecte : il continuerait dans cette langue."""
    for note in FRENCH_REPLY_NOTE.values():
        text = text.removesuffix("\n\n" + note)
    return text


NO_ANSWER = ("Je n'ai pas réussi à répondre correctement à ce message. Pouvez-vous le reformuler, si possible en "
             "français ? Vous pouvez aussi contacter le service des inscriptions.")


@dataclass
class ChatIdentity:
    """Qui parle : une session (facultative si JWT) et/ou un utilisateur connecté."""

    session: VisitorSession | None
    user: User | None

    @property
    def owner_id(self) -> uuid.UUID | None:
        return self.user.id if self.user else None


def get_identity(db: DbDep, session: OptionalVisitor, user: OptionalUser) -> ChatIdentity:
    if session is None and user is None:
        raise ApiError(status.HTTP_400_BAD_REQUEST, "En-tête X-Session-Id manquant (POST /sessions) ou connexion requise",
                       "SESSION_ID_MISSING")
    if session is not None and session.user_id is not None:
        if user is None:
            raise ApiError(status.HTTP_401_UNAUTHORIZED, "Cette session appartient à un compte : connectez-vous",
                           "LOGIN_REQUIRED", headers={"WWW-Authenticate": "Bearer"})
        if session.user_id != user.id:
            raise ApiError(status.HTTP_403_FORBIDDEN, "Cette session appartient à un autre compte", "FORBIDDEN")
    if session is not None and user is not None and session.user_id is None:
        session.user_id = user.id  # connexion sur cet appareil : l'historique anonyme rejoint le compte
        db.flush()
    return ChatIdentity(session, user)


IdentityDep = Annotated[ChatIdentity, Depends(get_identity)]


def _visible(identity: ChatIdentity):
    """Filtre SQL des conversations visibles par cette identité."""
    if identity.owner_id is not None:
        account_sessions = select(VisitorSession.id).where(VisitorSession.user_id == identity.owner_id)
        return Conversation.session_id.in_(account_sessions)
    return Conversation.session_id == identity.session.id


def _get_conversation(db, identity: ChatIdentity, conversation_id: uuid.UUID) -> Conversation:
    conversation = db.scalar(select(Conversation).where(Conversation.id == conversation_id, _visible(identity)))
    if conversation is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Conversation introuvable", "CONVERSATION_NOT_FOUND")
    return conversation


def _recent_history(db, conversation_id: uuid.UUID, limit: int) -> list[Message]:
    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(limit)
    ).all()
    return sorted(messages, key=lambda message: (message.created_at, message.role != MessageRole.user))


def official_context(db) -> str:
    """Formations actives telles qu'enregistrées (synchronisées depuis les sites) — rien d'autre."""
    programs = db.scalars(
        select(Program)
        .where(Program.is_active.is_(True))
        .options(selectinload(Program.institution), selectinload(Program.fees))
        .order_by(Program.code)
    ).all()
    if not programs:
        return "OFFICIAL CONTEXT: no program loaded. Do not mention any specific program."
    lines = []
    for p in programs:
        line = f"- [{p.institution.code}] {p.name} ({p.level.value}"
        if p.duration_years:  # la durée n'est donnée que si la source l'indique
            line += f", {p.duration_years} years"
        line += ")"
        fees = [f for f in p.fees if f.is_official]
        if fees:
            line += " — indicative fees: " + ", ".join(
                f"{f.fee_type} {f.amount.normalize():f} {f.currency} ({f.academic_year})" for f in fees
            )
        if p.source_url:
            line += f" — source: {p.source_url}"
        lines.append(line)
    return "OFFICIAL CONTEXT (available programs):\n" + "\n".join(lines)


def rules_context(db) -> str:
    """Règles publiées par les responsables (SA-83) : informations à demander, conditions d'accès, remises."""
    rules = active_rules(db)
    if not rules:
        return ""
    text = "RULES DEFINED BY THE STAFF (follow them and never invent any other rule):\n" + "\n".join(
        describe_rule(r) for r in rules
    )
    needed = list(dict.fromkeys(r.field for r in rules if r.kind in (RuleKind.required_info, RuleKind.eligibility)))
    if needed:
        text += (
            "\nBEFORE suggesting an orientation, make sure you know: " + ", ".join(needed) + ". "
            "If any of this information is missing, ask ONE question at a time to obtain it instead of "
            "suggesting a program. Always present the result as a pre-orientation: the admission decision "
            "belongs to the institution."
        )
    return text


def _pending_action_note(conversation: Conversation, executor, message: str) -> str:
    """Action en attente : c'est le backend qui décide si ce message est un « oui » (SA-63), jamais le LLM.
    L'action est retirée de la mémoire dans tous les cas (exécutée, refusée, expirée ou ignorée)."""
    pending = (conversation.memory or {}).get(PENDING_KEY)
    if not pending:
        return ""
    conversation.memory = {k: v for k, v in conversation.memory.items() if k != PENDING_KEY}
    if not isinstance(executor, RegistryExecutor):  # agent désactivé : l'action est simplement abandonnée
        return ""
    return "SUIVI DE L'ACTION : " + resolve_pending(executor, pending, message).note


def _llm_down(db, exc: LLMUnavailable) -> ApiError:
    db.rollback()  # rien n'est enregistré, pas même une action confirmée : le candidat pourra redire « oui »
    return ApiError(status.HTTP_503_SERVICE_UNAVAILABLE, f"LLM indisponible ({exc}), réessayez plus tard",
                    "LLM_UNAVAILABLE")


def _answer(db, llm: LLMClient, system_parts: list[str], conversation_messages: list[dict], executor,
            with_tools: bool):
    """Lance l'agent ; si le modèle refuse les outils (HTTP 400), rejoue sans outils (comportement du Sprint 1)."""
    def messages(parts):
        return [{"role": "system", "content": "\n".join(p for p in parts if p)}, *conversation_messages]

    result = None
    try:
        result = run_agent(llm, messages(system_parts), executor, settings.agent_max_steps)
        if result.pending_action or not is_broken(result.reply):
            return result
        log.warning("texte sans suite ou en boucle : nouvel essai sans outils")
    except LLMUnavailable as exc:
        if not isinstance(exc, LLMBadOutput) and not (with_tools and exc.status_code == 400):
            raise _llm_down(db, exc)
        log.warning("le modèle refuse ou rate les outils (%s) : réponse sans outils", exc)
    try:
        retry = run_agent(llm, messages([p for p in system_parts if p != agent_instructions()]), NoTools())
        if not is_broken(retry.reply):
            # ce que les outils ont donné au premier essai reste dans le contrôle des chiffres et dans le journal
            return retry if result is None else replace(retry, tool_calls=result.tool_calls)
    except LLMBadOutput as exc:
        log.warning("réponse inutilisable du modèle (%s)", exc)
    except LLMUnavailable as exc:
        raise _llm_down(db, exc)
    return AgentResult(NO_ANSWER, settings.llm_model, 0, tool_calls=result.tool_calls if result else [])


def _agent_answer(db, context: ToolContext, llm: LLMClient, executor, with_tools: bool, message: str, french: str,
                  history: list[dict], action_note: str, demarche: str | None, language: str,
                  reply_language: str) -> AgentResult:
    """Démarche, orientation personnelle, entretien ou conversation : l'agent et ses outils."""
    # extraits des documents officiels cherchés avant la réponse (SA-100) ; vide si rien ne correspond
    documents_part = documents.presearch_block(context, message, llm, query=french) if with_tools else ""
    translation = f"The candidate's message in French (automatic translation): {french}" if french != message else ""
    system_parts = [SYSTEM_PROMPT, official_context(db), rules_context(db), documents_part,
                    agent_instructions() if with_tools else "", action_note, login_note(demarche),
                    vocabulary_note(message) if settings.dialect_mode == "lexique" else "", translation,
                    LANG_HINT[language] if reply_language == language else FRENCH_REPLY_HINT]
    return _answer(db, llm, system_parts, [*history, {"role": "user", "content": message}], executor, with_tools)


def _direct_answer(context: ToolContext, llm: LLMClient, message: str, french: str, history: list[dict],
                   language: str) -> AgentResult | None:
    """Question d'information : réponse tirée des extraits officiels, sans outils (app/services/direct_answer.py).
    None si aucun passage ne correspond ou si la recherche est en panne : l'agent répond alors comme avant."""
    query = direct_answer.with_context(french, history).strip()[:300]
    try:
        search = documents.make_search(context.db)
        passages = search.with_neighbours(search.search(query, limit=settings.rag_answer_passages))
    except SemanticSearchUnavailable:
        return None
    if not passages:
        return None
    note = "" if language == "fr" else f"\nException à la langue : {LANG_HINT[language]}"
    answer = direct_answer.answer_directly(context.db, llm, message=message, french=french, query=query,
                                           history=history, passages=passages, language_note=note)
    context.sources = list(enumerate(answer.passages, 1))
    return AgentResult(answer.reply, answer.model, answer.latency_ms,
                       messages=[*answer.messages, {"role": "assistant", "content": answer.reply}])


def _public_url(url: str | None) -> str | None:
    """Seules les adresses web sont données au navigateur (jamais un chemin de fichier)."""
    return url if url and url.lower().startswith(("https://", "http://")) else None


def add_document_urls(db, sources: list[ChatSourceOut] | None) -> None:
    """Un PDF synchronisé est relié à sa fiche par l'identifiant : son adresse officielle est sur la fiche."""
    for source in sources or []:
        if source.url is None and source.document_id.isdecimal():
            document = db.get(OfficialDocument, int(source.document_id))
            source.url = _public_url(document.source_url) if document else None


def cited_sources(reply: str, consulted: list) -> tuple[str, list[ChatSourceOut] | None]:
    """Sources documentaires réellement citées [n] dans la réponse du chat (SA-100).

    Un numéro qui ne correspond à aucun passage consulté est retiré du texte : le modèle ne peut pas inventer une
    référence. Sans passage consulté pendant ce tour, la réponse est laissée telle quelle."""
    if not consulted:
        return reply, None
    by_ref = dict(consulted)
    cited: list[int] = []

    def check(match: re.Match[str]) -> str:
        ref = int(match.group(1))
        if ref in by_ref:
            if ref not in cited:
                cited.append(ref)
            return match.group(0)
        log.warning("référence documentaire inventée par le modèle : retirée")
        return ""

    cleaned = re.sub(r" ?\[(\d+)\]", check, reply).strip()
    sources = [ChatSourceOut(ref=ref, document_id=by_ref[ref].document_id, titre=by_ref[ref].title,
                             version=by_ref[ref].version, page=by_ref[ref].page, section=by_ref[ref].section,
                             url=_public_url(by_ref[ref].url))
               for ref in sorted(cited)]
    return cleaned, sources or None


def get_semantic_search(db: DbDep) -> SemanticSearchService:
    return SemanticSearchService(db)


def get_jev_classifier() -> JevClassifier:
    return JevClassifier()


# rendez-vous cité dans le message, même sans verbe de réservation (« reporter mon rdv avec le conseiller »)
_APPOINTMENT = re.compile(r"\brendez-?\s?vous\b|\brdv\b|\bmaw3ed|موعد")


def _jev_allowed(conversation: Conversation, message: str) -> bool:
    """Jev ne court-circuite jamais l'agent quand celui-ci a un travail à faire :
    - action en attente : tout message doit l'exécuter ou l'abandonner (_pending_action_note, SA-63) ;
    - démarche ou rendez-vous demandé : c'est le flux habituel qui le traite (SA-76, SA-84, SA-90)."""
    if (conversation.memory or {}).get(PENDING_KEY):
        return False
    return required_demarche(message) is None and not _APPOINTMENT.search(normalize(message))


@router.post(
    "/ask",
    response_model=RagAskOut,
    dependencies=[Depends(chat_rate_limit)],
    summary="Répondre à une question à partir des documents officiels",
    description=(
        "Recherche uniquement les documents validés accessibles aux candidats, "
        "puis génère une réponse sourcée. Sans passage au-dessus du seuil, aucun appel LLM n'est effectué."
    ),
)
def ask_with_rag(
    payload: RagAskIn,
    db: DbDep,
    request: Request,
    user: CurrentUser,
    llm: Annotated[LLMClient, Depends(get_llm)],
    search: Annotated[SemanticSearchService, Depends(get_semantic_search)],
):
    if user.role != UserRole.candidate:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Cette route est réservée aux candidats.", "FORBIDDEN")
    if payload.candidate_id is not None and user.id != payload.candidate_id:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Le candidat demandé ne correspond pas au compte connecté.",
                       "FORBIDDEN")

    history_messages = []
    if payload.conversation_id:
        identity = ChatIdentity(session=None, user=user)
        conversation = _get_conversation(db, identity, payload.conversation_id)
        history = _recent_history(db, conversation.id, settings.rag_history_turns * 2)
        history_messages = [{"role": message.role.value, "content": message.content} for message in history]
    else:
        session = new_visitor_session(db, request.headers.get("user-agent"), user.id)
        conversation = Conversation(session_id=session.id, title=payload.question[:80])
        db.add(conversation)
        db.flush()

    try:
        result = RagAnswerService(search, llm).answer(payload.question, history_messages)
    except SemanticSearchUnavailable as exc:
        log.error("Service de recherche sémantique indisponible (%s)", type(exc).__name__)
        raise ApiError(status.HTTP_503_SERVICE_UNAVAILABLE, "Recherche documentaire indisponible.",
                       "RAG_SEARCH_UNAVAILABLE") from exc
    except LLMUnavailable as exc:
        raise _llm_down(db, exc)

    sources = [
        RagSourceOut(
            document_id=source.document_id,
            titre=source.title,
            version=source.version,
            page=source.page,
            chunk_id=source.chunk_id,
            score=source.score,
        )
        for source in result.sources
    ]
    # la question et la réponse rejoignent la conversation, comme pour /chat/messages
    language = detect_language(payload.question)
    conversation.detected_language = language
    conversation.updated_at = datetime.now(timezone.utc)
    db.add(Message(conversation_id=conversation.id, role=MessageRole.user, content=payload.question,
                   language=language))
    db.flush()  # garantit l'ordre user < assistant
    db.add(Message(conversation_id=conversation.id, role=MessageRole.assistant, content=result.answer,
                   language=language, model=result.model, latency_ms=result.latency_ms))
    db.commit()
    return RagAskOut(conversation_id=conversation.id, answer=result.answer, sources=sources,
                     has_reliable_answer=result.has_reliable_answer)


@router.post("/messages", response_model=ChatOut, response_model_exclude_none=True,
             dependencies=[Depends(chat_rate_limit)])
def send_message(
    payload: ChatIn, db: DbDep, identity: IdentityDep, request: Request,
    llm: Annotated[LLMClient, Depends(get_llm)],
    jev: Annotated[JevClassifier, Depends(get_jev_classifier)],
):
    if payload.conversation_id:
        conversation = _get_conversation(db, identity, payload.conversation_id)
    else:
        session = identity.session or new_visitor_session(db, request.headers.get("user-agent"), identity.owner_id)
        conversation = Conversation(session_id=session.id, title=payload.message[:80])
        db.add(conversation)
        db.flush()

    language = detect_language(payload.message)
    conversation.detected_language = language
    conversation.updated_at = datetime.now(timezone.utc)
    if identity.session is not None:
        identity.session.preferred_language = language

    history = _recent_history(db, conversation.id, settings.chat_history_window)

    # Jev ne produit pas de réponse : il ne détourne que les salutations seules
    # et les demandes explicites de conseiller. Toute panne revient au flux actuel.
    decision = None
    if os.getenv("TYPESAFE_API_KEY", "").strip() and _jev_allowed(conversation, payload.message):
        try:
            decision = jev.classify(payload.message)
        except Exception as exc:
            log.warning("Jev indisponible (%s); routage LLM habituel", exc.__class__.__name__)
    if decision and decision.confidence >= 0.6 and decision.choice in {"salutation", "humain"}:
        reply = ("Bonjour ! Comment puis-je vous aider ?" if decision.choice == "salutation"
                 else settings.jev_human_reply)
        db.add(Message(conversation_id=conversation.id, role=MessageRole.user, content=payload.message,
                       language=language, input_mode=payload.input_mode))
        db.flush()
        answer = Message(conversation_id=conversation.id, role=MessageRole.assistant, content=reply,
                         language=language, model="jev", latency_ms=0)
        db.add(answer)
        db.commit()
        return ChatOut(conversation_id=conversation.id, message_id=answer.id, reply=reply, language=language)

    context = ToolContext(db=db, user=identity.user, session=identity.session, conversation=conversation, llm=llm)
    executor = REGISTRY.executor(context) if settings.agent_enabled else NoTools()
    with_tools = bool(executor.schemas())

    action_note = _pending_action_note(conversation, executor, payload.message)
    # connexion progressive (SA-84) : un visiteur qui veut commencer une démarche est invité à se connecter
    demarche = login_required(payload.message, identity.user)
    history_messages = [{"role": m.role.value, "content": _without_note(m.content)} for m in history]
    llm = llm.limited(settings.chat_max_tokens) if isinstance(llm, LLMClient) else llm
    reply_language = language if settings.chat_dialect_reply == "same" else "fr"
    searching = (with_tools and settings.rag_presearch and REGISTRY.enabled(REGISTRY.tools["search_documents"])
                 and len(payload.message.split()) >= documents.PRESEARCH_MIN_WORDS)
    french = search_query(payload.message, llm) if searching else payload.message
    result = None
    if (searching and settings.chat_direct_answers and not action_note
            and INTERVIEW_SESSION_KEY not in (conversation.memory or {})
            and direct_answer.wants_information(payload.message, french)):
        try:
            result = _direct_answer(context, llm, payload.message, french, history_messages, reply_language)
        except LLMUnavailable as exc:
            raise _llm_down(db, exc)
    if result is None:
        result = _agent_answer(db, context, llm, executor, with_tools, payload.message, french, history_messages,
                               action_note, demarche, language, reply_language)
    if result.tool_calls:
        log.info("conversation %s : outils %s", conversation.id, [c["name"] for c in result.tool_calls])
    reply, sources = cited_sources(result.reply, context.sources)
    if not result.pending_action:  # la question de confirmation est écrite par le backend, pas par le modèle
        checked = check_reply(reply, result.messages[:-1], reply_language)
        reply = checked.text
        if checked.removed:
            log.warning("%d chiffre(s) absent(s) des sources retiré(s) de la réponse", len(checked.removed))
        if reply_language != language and not history:  # expliqué une fois, au début de la conversation
            reply += "\n\n" + FRENCH_REPLY_NOTE[language]
    add_document_urls(db, sources)
    pending_out = None
    if result.pending_action:
        # action en attente de l'accord du candidat : exécutée seulement s'il confirme au prochain message
        pending = new_pending(**result.pending_action)
        conversation.memory = {**(conversation.memory or {}), PENDING_KEY: pending}
        # boutons Confirmer / Annuler de l'interface (SA-83) : ils renvoient un « oui » / « non » ordinaire,
        # donc la décision reste celle du backend (classify_reply) avec tous ses contrôles
        pending_out = ChatPendingActionOut(
            name=pending["name"],
            expires_at=datetime.fromisoformat(pending["created_at"]) + timedelta(minutes=PENDING_MINUTES),
        )

    db.add(Message(conversation_id=conversation.id, role=MessageRole.user, content=payload.message, language=language,
                   input_mode=payload.input_mode))
    db.flush()  # garantit l'ordre user < assistant
    answer = Message(conversation_id=conversation.id, role=MessageRole.assistant, content=reply, language=language,
                     model=result.model, latency_ms=result.latency_ms)
    db.add(answer)
    db.commit()
    return ChatOut(conversation_id=conversation.id, message_id=answer.id, reply=reply, language=language,
                   sources=sources, login_required=demarche, pending_action=pending_out)


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(db: DbDep, identity: IdentityDep):
    conversations = db.scalars(
        select(Conversation).where(_visible(identity)).order_by(Conversation.updated_at.desc())
    ).all()
    db.commit()  # enregistre last_seen_at et un éventuel rattachement de session
    return conversations


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def list_messages(conversation_id: uuid.UUID, db: DbDep, identity: IdentityDep):
    conversation = _get_conversation(db, identity, conversation_id)
    messages = list(conversation.messages)
    db.commit()
    return messages
