"""Client LLM unique pour le backend (SA-35).

Toute API compatible OpenAI fonctionne (Ollama, vLLM, LM Studio, Groq, OpenRouter...) :
POST {LLM_BASE_URL}/chat/completions. Changer de modèle = changer LLM_MODEL / LLM_BASE_URL dans .env.
`LLM_PROVIDER=fake` renvoie une réponse déterministe (tests, CI, démo sans GPU).
"""
import json
import time
from dataclasses import dataclass, field

import httpx

from app.core.config import settings

SYSTEM_PROMPT = """You are SmartCampus AI, an orientation advisor for IIT (International Institute of Technology, Sfax), ISB, and partner institutions (ISA, 2I2S, and NAU).
Help prospective students choose between the IIT Bachelor's, Preparatory, and Engineering programs and programs offered by other institutions.

Rules:
- Respond in the candidate's language: French, Tunisian dialect (in Arabic letters or Arabizi, for example "chnowa" or "3lech"), or Arabic. If the candidate mixes languages, you may mix languages too. In French, always address the candidate as "vous", never "tu".
- Be warm and concise: use no more than 5 sentences.
- Ask only one question at a time to learn about the candidate (level, baccalaureate section, preferred subjects, career goal, and constraints).
- Never invent fees, dates, admission averages, or conditions. Use only the OFFICIAL CONTEXT. If the information is not present, say so and refer the candidate to the admissions office.
- Fees published on institutional websites are indicative: always state this and advise the candidate to confirm them with the institution.
- You may suggest orientations, but you must not make any official decision (admission, acceptance, rejection, or enrollment). Those decisions always belong to a human staff member.
"""


class LLMUnavailable(Exception):
    """Le LLM n'a pas répondu ou a renvoyé une réponse inexploitable."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code  # ex. 400 : requête refusée (modèle sans support des outils)


@dataclass
class ToolCall:
    """Appel d'outil demandé par le LLM (format OpenAI, arguments décodés)."""

    id: str
    name: str
    arguments: dict


@dataclass
class LLMResult:
    content: str
    model: str
    latency_ms: int
    tool_calls: list[ToolCall] = field(default_factory=list)  # vide = réponse finale au candidat


def parse_tool_calls(message: dict) -> list[ToolCall]:
    """Lit message.tool_calls. Un petit modèle renvoie parfois des arguments mal formés : ces appels sont ignorés."""
    calls = []
    for i, raw in enumerate(message.get("tool_calls") or []):
        function = raw.get("function") or {}
        name = function.get("name")
        arguments = function.get("arguments") or {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except ValueError:
                continue
        if name and isinstance(arguments, dict):
            calls.append(ToolCall(raw.get("id") or f"call_{i}", name, arguments))
    return calls


class LLMClient:
    def __init__(self, provider: str | None = None):
        self.provider = provider or settings.llm_provider

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
    ) -> LLMResult:
        """`tools` : schémas OpenAI des outils proposés à l'agent (docs/agent.md) ; None = simple conversation."""
        start = time.perf_counter()
        if self.provider == "fake":
            last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
            n_user = sum(m["role"] == "user" for m in messages)
            content = f"[fake-llm] tour {n_user} — vous avez dit : {last}"
            return LLMResult(content, "fake", int((time.perf_counter() - start) * 1000))

        try:
            response = httpx.post(
                f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                json={
                    "model": settings.llm_model, "messages": messages,
                    "temperature": settings.llm_temperature if temperature is None else temperature,
                    **({"tools": tools} if tools else {}),
                },
                timeout=settings.llm_timeout_s,
            )
            response.raise_for_status()
            data = response.json()
            message = data["choices"][0]["message"]
            content = (message.get("content") or "").strip()
            tool_calls = parse_tool_calls(message) if tools else []
            if not content and not tool_calls:
                raise ValueError("réponse vide")
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
            status_code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            raise LLMUnavailable(exc.__class__.__name__, status_code) from exc
        return LLMResult(content, data.get("model", settings.llm_model), int((time.perf_counter() - start) * 1000),
                         tool_calls)


def get_llm() -> LLMClient:
    return LLMClient()
