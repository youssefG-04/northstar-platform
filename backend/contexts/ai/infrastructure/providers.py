"""Provider adapters (ADR-0015, ADR-0043, ADR-0045): one interface, several models.

- `OllamaProvider`: an open-weights model served by Ollama on this machine. Free; nothing leaves the machine.
- `ClaudeProvider`: Claude through the official Anthropic SDK, only when a key is configured. Paid per token.
- `RehearsalProvider`: a stand-in with no model, for browser tests and demos without a model. It calls one tool and
  answers with a figure from it, so every screen state can be exercised. Shown a receipt, it reads the same one every
  time (`REHEARSAL_RECEIPT`).
- `ScriptedProvider`: replies queued by a test.

Model names are configuration (NS_AI_*), never code. No adapter makes up an answer: a provider that cannot be reached
raises ProviderUnavailable.
"""

import base64
import json
import logging
import time
from collections import deque
from collections.abc import Iterable
from typing import Any, ClassVar

import httpx
from django.conf import settings

from ..domain.messages import Completion, Message, Provider, ProviderUnavailable, Request, ToolCall, Usage

log = logging.getLogger(__name__)
FALLBACK_BETA = "server-side-fallback-2026-07-01"


# Ollama -------------------------------------------------------------------------------------------------------------


class OllamaProvider:
    name = "local"
    formats_with_tools = False  # a schema constrains every reply, so it is asked for once the tools are done

    def __init__(self, base_url: str, model: str, timeout: float, transport: httpx.BaseTransport | None = None):
        self.model = model
        self._client = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)

    @staticmethod
    def _message(m: Message) -> dict[str, Any]:
        if m.role == "tool":
            return {"role": "tool", "content": m.text, "tool_name": m.name}
        body: dict[str, Any] = {"role": m.role, "content": m.text}
        if m.images:
            body["images"] = [base64.b64encode(i.data).decode() for i in m.images]
        if m.tool_calls:
            body["tool_calls"] = [{"function": {"name": c.name, "arguments": c.arguments}} for c in m.tool_calls]
        return body

    def complete(self, request: Request) -> Completion:
        body: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "messages": [{"role": "system", "content": request.system}, *map(self._message, request.messages)],
            "options": {"temperature": 0},
        }
        if request.tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
                }
                for t in request.tools
            ]
        if request.answer_schema is not None:
            body["format"] = request.answer_schema
        try:
            response = self._client.post("/api/chat", json=body)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("ai.local unavailable: %s", type(exc).__name__)
            raise ProviderUnavailable(type(exc).__name__) from exc
        message = data.get("message") or {}
        calls = tuple(
            ToolCall(
                id=f"call_{i}",
                name=str((c.get("function") or {}).get("name", "")),
                arguments=_arguments((c.get("function") or {}).get("arguments")),
            )
            for i, c in enumerate(message.get("tool_calls") or [])
        )
        return Completion(
            text=str(message.get("content") or ""),
            tool_calls=calls,
            stop="tool_use" if calls else "max_tokens" if data.get("done_reason") == "length" else "end",
            usage=Usage(
                input_tokens=int(data.get("prompt_eval_count") or 0), output_tokens=int(data.get("eval_count") or 0)
            ),
        )


def _arguments(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


# Claude -------------------------------------------------------------------------------------------------------------

_STOPS = {"tool_use": "tool_use", "max_tokens": "max_tokens", "model_context_window_exceeded": "max_tokens",
          "refusal": "refusal"}  # fmt: skip


class ClaudeProvider:
    """AI_GOVERNANCE §2: adaptive thinking, effort set per route, strict tools with automatic choice, the answer as
    structured output, the prompt cached after the tools and system prompt, server-side fallback on refusals."""

    name = "claude"
    formats_with_tools = True

    def __init__(self, api_key: str, model: str, timeout: float, http_client: Any = None):  # an httpx2 client
        import anthropic  # imported here: deployments without a key never load it

        self.model = model
        self._anthropic = anthropic
        self._client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=timeout, http_client=http_client)

    @staticmethod
    def _messages(messages: Iterable[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "assistant":
                if m.raw is not None:
                    out.append({"role": "assistant", "content": m.raw})
                else:
                    out.append({"role": "assistant", "content": m.text or "…"})
                continue
            pictures = [
                {"type": "image", "source": {"type": "base64", "media_type": i.media_type,
                                             "data": base64.b64encode(i.data).decode()}}
                for i in m.images
            ]  # fmt: skip
            block: dict[str, Any] = (
                {"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.text}
                if m.role == "tool"
                else {"type": "text", "text": m.text}
            )
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].extend([*pictures, block])  # tool results and the note after them: one user turn
            else:
                out.append({"role": "user", "content": [*pictures, block]})  # pictures first, then the text
        return out

    def complete(self, request: Request) -> Completion:
        output: dict[str, Any] = {"effort": request.effort}
        if request.answer_schema is not None:
            output["format"] = {"type": "json_schema", "schema": request.answer_schema}
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 16000,
            "system": [{"type": "text", "text": request.system, "cache_control": {"type": "ephemeral"}}],
            "messages": self._messages(request.messages),
            "thinking": {"type": "adaptive"},
            "output_config": output,
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }
        if request.tools:
            params["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters, "strict": True}
                for t in request.tools
            ]
            params["tool_choice"] = {"type": "auto"}
        a = self._anthropic
        try:
            message = self._client.beta.messages.create(**params)
        except (a.APIConnectionError, a.RateLimitError, a.InternalServerError) as exc:
            log.warning("ai.claude unavailable: %s", type(exc).__name__)
            raise ProviderUnavailable(type(exc).__name__) from exc
        except a.APIStatusError as exc:  # a request we built wrong: never retried
            log.error("ai.claude rejected the request: %s %s", exc.status_code, type(exc).__name__)
            raise ProviderUnavailable(type(exc).__name__) from exc
        blocks = [b.model_dump(exclude_none=True) for b in message.content]
        calls = tuple(
            ToolCall(id=b["id"], name=b["name"], arguments=b.get("input") or {})
            for b in blocks
            if b["type"] == "tool_use"
        )
        usage = message.usage
        stop = _STOPS.get(message.stop_reason or "", "end")
        details = getattr(message, "stop_details", None)
        return Completion(
            text="".join(b.get("text", "") for b in blocks if b["type"] == "text"),
            tool_calls=calls,
            stop=stop,  # type: ignore[arg-type]
            usage=Usage(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_input_tokens or 0,
                cache_write_tokens=usage.cache_creation_input_tokens or 0,
            ),
            raw=blocks,
            refusal_category=str(getattr(details, "category", "") or "") if stop == "refusal" else "",
        )


# Stand-ins ------------------------------------------------------------------------------------------------------------


class ScriptedProvider:
    """Replies queued by a test, in order. With nothing queued it answers that it found nothing."""

    name = "local"
    model = "scripted"
    formats_with_tools = True
    queue: ClassVar[deque[Completion | Exception]] = deque()
    requests: ClassVar[list[Request]] = []  # shared with the test that queued the replies

    @classmethod
    def reset(cls) -> None:
        cls.queue.clear()
        cls.requests.clear()

    def complete(self, request: Request) -> Completion:
        self.requests.append(request)
        if not self.queue:
            return Completion(text=json.dumps({**EMPTY, "not_found": "Nothing scripted."}))
        reply = self.queue.popleft()
        if isinstance(reply, Exception):
            raise reply
        return reply


EMPTY: dict[str, Any] = {"facts": [], "calculations": [], "predictions": [], "recommendations": [], "not_found": ""}
REHEARSAL_RECEIPT: dict[str, Any] = {"readable": True, "merchant": "Nile Taxi", "date": "2026-11-19", "total": "245.50",
                                     "currency": "EGP", "category": "travel"}  # fmt: skip


class RehearsalProvider:
    """No model: calls `home_figures` once, then states the first known figure it returned, citing it. Asked to make
    something urgent ("urgent", "عاجل"), it rehearses a proposal instead: it reads the tasks, then proposes the first
    open one that is not urgent yet as urgent, or, when there is none, a new urgent task."""

    name = "local"
    model = "rehearsal"
    formats_with_tools = True

    def complete(self, request: Request) -> Completion:
        if settings.NS_AI_REHEARSAL_SECONDS:
            time.sleep(settings.NS_AI_REHEARSAL_SECONDS)  # a model's time to answer, for the load tests (PT-4)
        if any(m.images for m in request.messages):
            return Completion(text=json.dumps(REHEARSAL_RECEIPT, ensure_ascii=False), usage=Usage(1500, 60))
        results = [m for m in request.messages if m.role == "tool"]
        question = next((m.text for m in reversed(request.messages) if m.role == "user"), "").casefold()
        if "urgent" in question or "عاجل" in question:
            return self._propose(results)
        if not results:
            if not any(t.name == "home_figures" for t in request.tools):
                return Completion(text=json.dumps({**EMPTY, "not_found": "No figures to read."}))
            return Completion(
                text="", tool_calls=(ToolCall(id="r1", name="home_figures", arguments={"view": ""}),), stop="tool_use"
            )
        body = json.loads(results[-1].text)
        tiles = [t for t in (body.get("data") or {}).get("figures", []) if t.get("value") not in (None, "")]
        if not tiles:
            return Completion(text=json.dumps({**EMPTY, "not_found": "No figure is available."}))
        tile = tiles[0]
        fact = {"text": f"{tile['label']}: {tile['value']}", "sources": [body["source"]]}
        return Completion(text=json.dumps({**EMPTY, "facts": [fact]}, ensure_ascii=False))

    @staticmethod
    def _propose(results: list[Message]) -> Completion:
        if not results:
            arguments = {"whose": "all", "status": "", "due_within_days": 0, "text": ""}
            return Completion(
                text="", tool_calls=(ToolCall(id="r1", name="tasks", arguments=arguments),), stop="tool_use"
            )
        body = json.loads(results[-1].text)
        if len(results) == 1:
            tasks = [t for t in (body.get("data") or {}).get("tasks", []) if t.get("priority") != "urgent"]
            if tasks:
                arguments = {"task_id": tasks[0]["id"], "assignee_id": "", "priority": "urgent", "due_date": ""}
                call = ToolCall(id="r2", name="change_task", arguments=arguments)
            else:
                arguments = {"title": "Urgent follow-up", "project_id": "", "assignee_id": "", "priority": "urgent",
                             "due_date": ""}  # fmt: skip
                call = ToolCall(id="r2", name="create_task", arguments=arguments)
            return Completion(text="", tool_calls=(call,), stop="tool_use")
        if not body.get("ok"):
            return Completion(text=json.dumps({**EMPTY, "not_found": "The change could not be prepared."}))
        fact = {"text": f"Prepared: {body['data']['subject']} at urgent priority.", "sources": [body["source"]]}
        return Completion(text=json.dumps({**EMPTY, "facts": [fact]}, ensure_ascii=False))


def local() -> Provider:
    kind = settings.NS_AI_LOCAL_PROVIDER
    if kind == "scripted":
        return ScriptedProvider()
    if kind == "rehearsal":
        return RehearsalProvider()
    return OllamaProvider(settings.NS_AI_LOCAL_URL, settings.NS_AI_LOCAL_MODEL, settings.NS_AI_TIMEOUT_SECONDS)


def vision(name: str) -> Provider:
    """The provider that reads pictures: Claude itself, or the local vision model (NS_AI_LOCAL_VISION_MODEL)."""
    if name == "claude" or settings.NS_AI_LOCAL_PROVIDER != "ollama":
        return provider(name)
    return OllamaProvider(settings.NS_AI_LOCAL_URL, settings.NS_AI_LOCAL_VISION_MODEL, settings.NS_AI_TIMEOUT_SECONDS)


def claude_configured() -> bool:
    return bool(settings.NS_AI_CLAUDE_KEY)


def provider(name: str) -> Provider:
    """The provider a tenant chose; Claude only when a key is configured."""
    if name == "claude":
        if not claude_configured():
            raise ProviderUnavailable("claude_not_configured")
        return ClaudeProvider(settings.NS_AI_CLAUDE_KEY, settings.NS_AI_CLAUDE_MODEL, settings.NS_AI_TIMEOUT_SECONDS)
    return local()
