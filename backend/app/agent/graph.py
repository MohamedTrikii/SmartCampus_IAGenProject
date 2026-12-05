"""Graphe de l'agent (SA-61) : un seul agent qui raisonne et appelle des outils, en boucle bornée.

    START → agent ──(appels d'outils ?)──► tools ──(action à confirmer ?)──► END
              ▲  └──(réponse finale)──► END   │
              └────────────(résultats)─────────┘

- `agent` : le LLM reçoit la conversation et les schémas des outils autorisés ; il répond OU demande des outils.
- `tools` : l'exécuteur (registre des outils, SA-67 ; contrôles de sécurité, SA-63) lance chaque appel et renvoie
  le résultat au LLM. Une action qui modifie des données (préinscription, rendez-vous…) n'est jamais exécutée
  directement : l'agent s'arrête et demande la confirmation du candidat.
- au-delà de `max_steps` tours d'outils, le LLM doit répondre sans outil (latence bornée sur CPU).

Le graphe ne connaît ni la base ni FastAPI : il reçoit un client LLM et un exécuteur d'outils, ce qui permet de
le tester avec un faux LLM scénarisé.
"""
import json
import operator
from dataclasses import dataclass, field
from typing import Annotated, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from app.llm.client import LLMClient, ToolCall

MAX_CALLS_PER_STEP = 3  # un petit modèle peut demander le même outil en boucle (SA-63)


@dataclass
class ToolOutcome:
    """Résultat d'un outil, renvoyé au LLM (content) ; needs_confirmation arrête l'agent."""

    content: str
    needs_confirmation: bool = False


class ToolExecutor(Protocol):
    def schemas(self) -> list[dict]:
        """Schémas OpenAI des outils proposés au LLM pour cette conversation (déjà filtrés par rôle)."""

    def execute(self, call: ToolCall) -> ToolOutcome:
        """Exécute (ou refuse) un appel d'outil ; ne lève pas d'exception pour une erreur métier."""


class NoTools:
    """Exécuteur vide : l'agent se comporte comme le chat du Sprint 1."""

    def schemas(self) -> list[dict]:
        return []

    def execute(self, call: ToolCall) -> ToolOutcome:
        return ToolOutcome(f"Outil inconnu : {call.name}")


class AgentState(TypedDict, total=False):
    messages: Annotated[list[dict], operator.add]  # format OpenAI ; chaque nœud AJOUTE des messages
    steps: int  # tours d'outils déjà effectués
    tool_calls: Annotated[list[dict], operator.add]  # trace {name, arguments, result} pour le journal
    pending_action: dict | None  # action en attente de confirmation du candidat
    reply: str
    model: str
    latency_ms: Annotated[int, operator.add]


@dataclass
class AgentResult:
    reply: str
    model: str
    latency_ms: int
    tool_calls: list[dict] = field(default_factory=list)
    pending_action: dict | None = None
    messages: list[dict] = field(default_factory=list)


def _assistant_with_calls(content: str, calls: list[ToolCall]) -> dict:
    return {
        "role": "assistant", "content": content or None,
        "tool_calls": [
            {"id": c.id, "type": "function",
             "function": {"name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)}}
            for c in calls
        ],
    }


def build_graph(llm: LLMClient, executor: ToolExecutor, max_steps: int = 3):
    def agent(state: AgentState) -> dict:
        allow_tools = state.get("steps", 0) < max_steps
        tools = executor.schemas() if allow_tools else None
        result = llm.chat(state["messages"], tools=tools or None)
        update = {"model": result.model, "latency_ms": result.latency_ms}
        if result.tool_calls and allow_tools:
            update["messages"] = [_assistant_with_calls(result.content, result.tool_calls)]
        else:
            update["messages"] = [{"role": "assistant", "content": result.content}]
            update["reply"] = result.content
        return update

    def tools(state: AgentState) -> dict:
        last = state["messages"][-1]
        messages, trace = [], []
        for index, raw in enumerate(last["tool_calls"]):
            if index >= MAX_CALLS_PER_STEP:
                # chaque tool_call_id reçoit une réponse (format OpenAI), mais les appels en trop ne sont pas exécutés
                messages.append({"role": "tool", "tool_call_id": raw["id"],
                                 "content": f"Erreur : {MAX_CALLS_PER_STEP} outils au plus par étape, appel ignoré."})
                continue
            call = ToolCall(raw["id"], raw["function"]["name"], json.loads(raw["function"]["arguments"]))
            outcome = executor.execute(call)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": outcome.content})
            trace.append({"name": call.name, "arguments": call.arguments, "result": outcome.content})
            if outcome.needs_confirmation:
                # l'agent s'arrête : la question de confirmation est la réponse au candidat
                return {"messages": messages, "tool_calls": trace, "steps": state.get("steps", 0) + 1,
                        "pending_action": {"name": call.name, "arguments": call.arguments},
                        "reply": outcome.content}
        return {"messages": messages, "tool_calls": trace, "steps": state.get("steps", 0) + 1}

    def after_agent(state: AgentState) -> str:
        return "tools" if state["messages"][-1].get("tool_calls") else END

    def after_tools(state: AgentState) -> str:
        return END if state.get("pending_action") else "agent"

    graph = StateGraph(AgentState)
    graph.add_node("agent", agent)
    graph.add_node("tools", tools)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", after_agent, {"tools": "tools", END: END})
    graph.add_conditional_edges("tools", after_tools, {"agent": "agent", END: END})
    return graph.compile()


def run_agent(llm: LLMClient, messages: list[dict], executor: ToolExecutor | None = None,
              max_steps: int = 3) -> AgentResult:
    """Lance l'agent sur une conversation (system + historique + message). LLMUnavailable remonte à l'appelant."""
    graph = build_graph(llm, executor or NoTools(), max_steps)
    # chaque tour = agent + tools : 2 nœuds par étape, plus la réponse finale
    state = graph.invoke({"messages": messages, "steps": 0, "pending_action": None, "latency_ms": 0},
                         config={"recursion_limit": 2 * max_steps + 4})
    return AgentResult(
        reply=state.get("reply", ""), model=state.get("model", ""), latency_ms=state.get("latency_ms", 0),
        tool_calls=state.get("tool_calls", []), pending_action=state.get("pending_action"),
        messages=state["messages"],
    )
