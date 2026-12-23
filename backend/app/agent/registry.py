"""Registre des outils de l'agent (SA-67) : la configuration de tout ce que l'agent a le droit de faire.

Chaque outil déclare :
  - un nom et une description (lus par le LLM pour choisir l'outil) ;
  - ses paramètres (modèle pydantic : validés avant exécution, schéma JSON envoyé au LLM) ;
  - sa catégorie : `read` (consultation, exécutée aussitôt) ou `action` (crée ou modifie des données :
    jamais exécutée sans confirmation du candidat, docs/agent.md § 4) ;
  - les rôles autorisés (`visitor` = visiteur sans compte) ;
  - la fonction qui l'exécute, avec un contexte (base, utilisateur, session).

Ajouter un outil : écrire le service (testé), puis le déclarer avec `@REGISTRY.tool(...)` dans un module de
`app/agent/tools/`, importé par `app/agent/tools/__init__.py`. Un outil peut être coupé sans redéploiement de
code via AGENT_DISABLED_TOOLS dans .env.
Aucun outil ne prend de décision officielle (acceptation, refus, inscription) : elles restent humaines.
"""
import enum
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from app.agent.graph import ToolOutcome
from app.core.config import settings
from app.db.models import Conversation, User, UserRole, VisitorSession
from app.db.models_agent import AgentToolCall
from app.llm.client import ToolCall

log = logging.getLogger("smartcampus.agent")

VISITOR = "visitor"  # visiteur sans compte (session anonyme)
EVERYONE = frozenset({VISITOR, *(r.value for r in UserRole)})
SIGNED_IN = frozenset(r.value for r in UserRole)
MAX_ARGUMENTS_CHARS = 2000  # un appel plus long est suspect (injection, boucle du modèle)
MAX_JOURNAL_CHARS = 1000


class ToolKind(str, enum.Enum):
    read = "read"
    action = "action"


class NoParams(BaseModel):
    """Outil sans paramètre."""


@dataclass
class ToolContext:
    """Qui parle à l'agent : transmis à chaque outil (jamais choisi par le LLM)."""

    db: Any
    user: User | None = None
    session: VisitorSession | None = None
    conversation: Conversation | None = None  # mémoire longue : conversation.memory (profil, SA-66)
    llm: Any = None
    # passages documentaires consultés pendant ce tour (outil search_documents, SA-100) : [(numéro, passage)]
    sources: list = field(default_factory=list)

    @property
    def role(self) -> str:
        return self.user.role.value if self.user else VISITOR


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    params: type[BaseModel]
    kind: ToolKind
    roles: frozenset[str]
    handler: Callable[[ToolContext, BaseModel], Any]
    confirmation: str | None = None  # action : question posée au candidat, ex. « Je réserve le créneau {slot} ? »

    def openai_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description, "parameters": _clean_schema(self.params.model_json_schema()),
        }}


def _clean_schema(schema: Any) -> Any:
    """Retire les « title » générés par pydantic : moins de jetons pour un petit modèle, même sens."""
    if isinstance(schema, dict):
        return {k: _clean_schema(v) for k, v in schema.items() if k != "title"}
    if isinstance(schema, list):
        return [_clean_schema(v) for v in schema]
    return schema


def _to_text(value: Any) -> str:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    elif isinstance(value, list):
        value = [v.model_dump(mode="json") if isinstance(v, BaseModel) else v for v in value]
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)


@dataclass
class ToolRegistry:
    tools: dict[str, ToolSpec] = field(default_factory=dict)

    def tool(self, name: str, description: str, *, params: type[BaseModel] = NoParams,
             kind: ToolKind = ToolKind.read, roles: frozenset[str] = EVERYONE, confirmation: str | None = None):
        """Décorateur de déclaration d'un outil."""
        if kind == ToolKind.action and not confirmation:
            raise ValueError(f"L'action {name} doit déclarer la question de confirmation posée au candidat")
        unknown = roles - EVERYONE
        if unknown:
            raise ValueError(f"Rôles inconnus pour {name} : {sorted(unknown)}")

        def register(handler: Callable[[ToolContext, BaseModel], Any]):
            if name in self.tools:
                raise ValueError(f"Outil déjà déclaré : {name}")
            self.tools[name] = ToolSpec(name, description, params, kind, frozenset(roles), handler, confirmation)
            return handler

        return register

    def enabled(self, spec: ToolSpec) -> bool:
        return spec.name not in settings.agent_disabled_tools

    def available(self, context: ToolContext) -> list[ToolSpec]:
        """Outils proposés au LLM dans ce contexte : activés et autorisés pour ce rôle."""
        return [t for t in self.tools.values() if self.enabled(t) and context.role in t.roles]

    def executor(self, context: ToolContext) -> "RegistryExecutor":
        return RegistryExecutor(self, context)


@dataclass
class RegistryExecutor:
    """Exécuteur branché sur le graphe (app/agent/graph.py) pour une conversation donnée."""

    registry: ToolRegistry
    context: ToolContext

    def schemas(self) -> list[dict]:
        return [t.openai_schema() for t in self.registry.available(self.context)]

    def _check(self, call: ToolCall) -> tuple[ToolSpec | None, BaseModel | None, ToolOutcome | None]:
        """Contrôles communs (SA-63) : outil connu et activé, rôle autorisé, arguments raisonnables et valides."""
        spec = self.registry.tools.get(call.name)
        if spec is None or not self.registry.enabled(spec):
            self.journal(call, None, "refused", "outil inconnu ou désactivé")
            return None, None, ToolOutcome(f"Erreur : l'outil « {call.name} » n'existe pas. Réponds sans cet outil.")
        if self.context.role not in spec.roles:
            log.warning("outil %s refusé au rôle %s", call.name, self.context.role)
            self.journal(call, spec, "refused", f"rôle {self.context.role} non autorisé")
            return spec, None, ToolOutcome(
                f"Erreur : l'outil « {call.name} » n'est pas autorisé pour cet utilisateur.")
        if len(json.dumps(call.arguments, ensure_ascii=False, default=str)) > MAX_ARGUMENTS_CHARS:
            self.journal(call, spec, "invalid", "arguments trop longs")
            return spec, None, ToolOutcome(f"Erreur de paramètres pour « {call.name} » : arguments trop longs")
        try:
            params = spec.params.model_validate(call.arguments)
        except ValidationError as exc:
            problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'paramètres'} : {e['msg']}" for e in exc.errors())
            self.journal(call, spec, "invalid", problems)
            return spec, None, ToolOutcome(f"Erreur de paramètres pour « {call.name} » : {problems}")
        return spec, params, None

    def _run(self, call: ToolCall, spec: ToolSpec, params: BaseModel, status: str) -> ToolOutcome:
        try:
            content = _to_text(spec.handler(self.context, params))
        except Exception:  # un outil en panne ne doit pas faire échouer la conversation
            log.exception("outil %s en erreur", call.name)
            self.journal(call, spec, "error", "exception (voir les logs)")
            return ToolOutcome(f"Erreur : l'outil « {call.name} » est momentanément indisponible.")
        self.journal(call, spec, status, content)
        return ToolOutcome(content)

    def execute(self, call: ToolCall) -> ToolOutcome:
        # les messages d'erreur sont renvoyés au LLM pour qu'il corrige ou réponde sans l'outil
        spec, params, refusal = self._check(call)
        if refusal is not None:
            return refusal
        if spec.kind == ToolKind.action:
            # jamais exécutée ici : la question de confirmation devient la réponse au candidat ; l'action ne
            # s'exécute qu'après son accord explicite (execute_confirmed)
            question = spec.confirmation.format(**params.model_dump())
            self.journal(call, spec, "pending_confirmation", question)
            return ToolOutcome(question, needs_confirmation=True)
        return self._run(call, spec, params, "executed")

    def execute_confirmed(self, call: ToolCall) -> ToolOutcome:
        """Exécute une action APRÈS l'accord du candidat, en refaisant tous les contrôles : le rôle a pu changer
        (déconnexion), l'outil a pu être coupé, et les arguments stockés ne sont pas une source de confiance."""
        spec, params, refusal = self._check(call)
        if refusal is not None:
            return refusal
        if spec.kind != ToolKind.action:
            self.journal(call, spec, "refused", "seule une action peut être confirmée")
            return ToolOutcome(f"Erreur : « {call.name} » n'est pas une action à confirmer.")
        return self._run(call, spec, params, "confirmed")

    def journal(self, call: ToolCall, spec: ToolSpec | None, status: str, result: str | None = None) -> None:
        """Trace en base (agent_tool_calls) ; enregistrée avec la conversation au commit de la route du chat."""
        if self.context.db is None:
            return
        self.context.db.add(AgentToolCall(
            conversation_id=self.context.conversation.id if self.context.conversation is not None else None,
            user_id=self.context.user.id if self.context.user is not None else None,
            role=self.context.role, tool=call.name[:60], kind=spec.kind.value if spec else None,
            arguments=call.arguments if isinstance(call.arguments, dict) else {}, status=status,
            result=(result or "")[:MAX_JOURNAL_CHARS] or None,
        ))


REGISTRY = ToolRegistry()  # registre de l'application, rempli par app/agent/tools/
