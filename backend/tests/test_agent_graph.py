"""SA-61 : graphe de l'agent (LangGraph) testé avec un faux LLM scénarisé, sans base ni réseau."""
import httpx
import pytest

from app.agent.graph import NoTools, ToolOutcome, run_agent
from app.llm import client as llm_module
from app.llm.client import LLMClient, LLMResult, LLMUnavailable, ToolCall, parse_tool_calls

SYSTEM = {"role": "system", "content": "Tu es SmartCampus AI."}
SCHEMA = {"type": "function", "function": {"name": "search_programs", "description": "Cherche des formations",
                                           "parameters": {"type": "object", "properties": {}}}}


class ScriptedLLM(LLMClient):
    """Renvoie les réponses prévues dans l'ordre et garde ce qu'il a reçu."""

    def __init__(self, *answers: LLMResult):
        super().__init__("fake")
        self.answers = list(answers)
        self.calls: list[tuple[list[dict], list[dict] | None]] = []

    def chat(self, messages, tools=None):
        self.calls.append((list(messages), tools))
        return self.answers.pop(0)


def say(text):
    return LLMResult(text, "scripted", 10)


def call(name, **arguments):
    return LLMResult("", "scripted", 10, [ToolCall(f"c-{name}", name, arguments)])


class FakeTools:
    def __init__(self, confirm=()):
        self.confirm = set(confirm)
        self.executed: list[ToolCall] = []

    def schemas(self):
        return [SCHEMA]

    def execute(self, c):
        self.executed.append(c)
        if c.name in self.confirm:
            return ToolOutcome("Je crée ta préinscription en Prépa : tu confirmes ?", needs_confirmation=True)
        return ToolOutcome(f'{{"resultat": "{c.name} ok"}}')


def test_direct_answer_without_tools():
    llm = ScriptedLLM(say("Ahla !"))
    result = run_agent(llm, [SYSTEM, {"role": "user", "content": "salut"}], FakeTools())
    assert result.reply == "Ahla !" and result.tool_calls == [] and result.pending_action is None
    assert llm.calls[0][1] == [SCHEMA]  # les outils sont proposés au LLM


def test_tool_call_then_answer():
    llm = ScriptedLLM(call("search_programs", level="prepa"), say("Voici la prépa de l'IIT."))
    tools = FakeTools()
    result = run_agent(llm, [SYSTEM, {"role": "user", "content": "nheb prepa"}], tools)
    assert result.reply == "Voici la prépa de l'IIT." and result.latency_ms == 20
    assert [c.arguments for c in tools.executed] == [{"level": "prepa"}]
    assert result.tool_calls == [{"name": "search_programs", "arguments": {"level": "prepa"},
                                  "result": '{"resultat": "search_programs ok"}'}]
    second_prompt = llm.calls[1][0]
    assert second_prompt[-2]["tool_calls"][0]["function"]["name"] == "search_programs"
    assert second_prompt[-1] == {"role": "tool", "tool_call_id": "c-search_programs",
                                 "content": '{"resultat": "search_programs ok"}'}


def test_steps_are_bounded():
    llm = ScriptedLLM(call("search_programs"), call("search_programs"), say("Je m'arrête là."))
    result = run_agent(llm, [SYSTEM, {"role": "user", "content": "?"}], FakeTools(), max_steps=2)
    assert result.reply == "Je m'arrête là."
    assert llm.calls[2][1] is None  # au 3e appel, plus d'outils : le LLM doit répondre


def test_tool_request_after_limit_is_ignored():
    llm = ScriptedLLM(call("search_programs"), LLMResult("Réponse finale", "scripted", 1,
                                                          [ToolCall("x", "search_programs", {})]))
    result = run_agent(llm, [SYSTEM, {"role": "user", "content": "?"}], FakeTools(), max_steps=1)
    assert result.reply == "Réponse finale" and len(result.tool_calls) == 1


def test_action_stops_for_confirmation():
    llm = ScriptedLLM(call("create_preregistration", program="IIT-PREPA"))
    result = run_agent(llm, [SYSTEM, {"role": "user", "content": "sajelni"}], FakeTools(confirm={"create_preregistration"}))
    assert result.pending_action == {"name": "create_preregistration", "arguments": {"program": "IIT-PREPA"}}
    assert result.reply.endswith("tu confirmes ?")
    assert len(llm.calls) == 1  # le LLM n'est pas rappelé : on attend le candidat


def test_without_tools_behaves_like_sprint1_chat():
    llm = ScriptedLLM(say("Bonjour"))
    assert run_agent(llm, [SYSTEM, {"role": "user", "content": "salut"}], NoTools()).reply == "Bonjour"
    assert llm.calls[0][1] is None


def test_llm_unavailable_propagates():
    class Down(LLMClient):
        def chat(self, messages, tools=None):
            raise LLMUnavailable("ConnectError")

    with pytest.raises(LLMUnavailable):
        run_agent(Down("openai"), [SYSTEM, {"role": "user", "content": "salut"}], FakeTools())


# --- client LLM : format OpenAI des appels d'outils (Ollama, vLLM…) ---------------------------------------------
def test_parse_tool_calls_tolerates_small_model_mistakes():
    calls = parse_tool_calls({"tool_calls": [
        {"id": "a", "function": {"name": "search_programs", "arguments": '{"level": "prepa"}'}},
        {"function": {"name": "get_program", "arguments": {"code": "IIT-PREPA"}}},  # objet déjà décodé
        {"id": "b", "function": {"name": "search_programs", "arguments": "{pas du json"}},  # ignoré
        {"id": "c", "function": {"arguments": "{}"}},  # sans nom : ignoré
        {"id": "d", "function": {"name": "list_institutions", "arguments": ""}},
    ]})
    assert [(c.id, c.name, c.arguments) for c in calls] == [
        ("a", "search_programs", {"level": "prepa"}), ("call_1", "get_program", {"code": "IIT-PREPA"}),
        ("d", "list_institutions", {})]


def test_client_sends_tools_and_reads_tool_calls(monkeypatch):
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(json)
        return httpx.Response(200, request=httpx.Request("POST", url), json={"model": "qwen", "choices": [{"message": {
            "content": None, "tool_calls": [{"id": "x", "type": "function",
                                             "function": {"name": "search_programs", "arguments": "{}"}}]}}]})

    monkeypatch.setattr(llm_module.httpx, "post", fake_post)
    result = LLMClient("openai").chat([{"role": "user", "content": "?"}], tools=[SCHEMA])
    assert sent["tools"] == [SCHEMA] and result.content == "" and result.tool_calls[0].name == "search_programs"

    # sans outils (chat du Sprint 1) : aucun champ `tools` envoyé
    sent.clear()

    def plain_post(url, headers, json, timeout):
        sent.update(json)
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"content": "ok"}}]})

    monkeypatch.setattr(llm_module.httpx, "post", plain_post)
    assert LLMClient("openai").chat([{"role": "user", "content": "?"}]).content == "ok" and "tools" not in sent


def test_client_uses_per_call_temperature_and_keeps_default(monkeypatch):
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(json)
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "ok"}}]},
        )

    monkeypatch.setattr(llm_module.httpx, "post", fake_post)
    monkeypatch.setattr(llm_module.settings, "llm_temperature", 0.3)

    LLMClient("openai").chat([{"role": "user", "content": "?"}], temperature=0.1)
    assert sent["temperature"] == 0.1

    sent.clear()
    LLMClient("openai").chat([{"role": "user", "content": "?"}])
    assert sent["temperature"] == 0.3


def test_empty_answer_is_unavailable(monkeypatch):
    monkeypatch.setattr(llm_module.httpx, "post", lambda url, headers, json, timeout: httpx.Response(
        200, request=httpx.Request("POST", url), json={"choices": [{"message": {"content": None}}]}))
    with pytest.raises(LLMUnavailable):
        LLMClient("openai").chat([{"role": "user", "content": "?"}])
