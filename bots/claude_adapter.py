"""Claude for the brain's deciders (overseer, strategist, assessor, fixer, floor-plan designer).

Every decider talks to its model through one call shape, `client.chat.completions.create(model, messages,
response_format=..., reasoning_effort=..., tools=...)`, and reads `resp.choices[0].message` and `resp.usage`.
ClaudeAdapter offers that same shape and calls the official Anthropic SDK underneath (Messages API), so a run
switches every decider to Claude with `--provider anthropic` and no call site changes.

Key: ANTHROPIC_API_KEY in the project's .env (dotenv_lite loads it), or an `ant auth login` profile.

Mapping:
- system messages -> the request's system prompt (cached: it is large and the same on every call);
  earlier tool calls and their results -> plain text, as the Responses adapter does, so no tool_use/tool_result
  pairing has to be replayed;
- reasoning_effort -> output_config.effort (none/minimal -> low); thinking is left to the model (adaptive);
- response_format json_object -> an instruction to reply with one JSON object; code fences are stripped;
- tools -> Anthropic tools; tool_choice is always "auto" (forced tool choice is refused by current models);
- usage -> prompt/completion tokens with the cache reads as cached tokens, for openai_bot.cost_usd.
A refused request comes back with empty content (the callers already treat that as "no orders").
"""

from __future__ import annotations

import json
import re
from types import SimpleNamespace
from typing import Any

DEFAULT_MODEL = "claude-opus-5-5"
MAX_TOKENS = 32000                 # adaptive thinking counts toward it; streamed, so no HTTP timeout
FALLBACK_BETA = "server-side-fallback-2026-07-01"
CACHE_TTL = "1h"                   # the system prompt's cache: longer than any decider's gap between calls
FALLBACK_MODELS = ("claude-opus-5", "claude-fable-5", "claude-sonnet-5-5")   # models that take server fallbacks
EFFORT = {"none": "low", "minimal": "low", "low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh",
          "max": "max"}
JSON_ONLY = "Reply with exactly one JSON object and nothing else: no prose before or after it, no code fences."
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.S)


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):                 # OpenAI content parts
        return "\n".join(p.get("text", "") for p in content if isinstance(p, dict))
    return "" if content is None else str(content)


class ClaudeAdapter:
    is_claude = True

    def __init__(self, client, default_effort: str | None = None):
        self.client, self.default_effort = client, default_effort
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def with_options(self, **kw) -> "ClaudeAdapter":
        return ClaudeAdapter(self.client.with_options(**kw), self.default_effort)

    @staticmethod
    def _messages(messages: list[dict]) -> tuple[str, list[dict]]:
        system, out, names = [], [], {}
        for m in messages:
            role, content = m.get("role"), _text(m.get("content"))
            if role == "system":
                system.append(content)
            elif role == "assistant":
                calls = m.get("tool_calls") or []
                for c in calls:
                    names[c["id"]] = c["function"]["name"]
                text = content
                if calls:
                    text += ("\n" if text else "") + "I called: " + "; ".join(
                        f"{c['function']['name']}({c['function']['arguments']})" for c in calls)
                if text:
                    out.append({"role": "assistant", "content": text})
            elif role == "tool":
                out.append({"role": "user",
                            "content": f"Result of {names.get(m.get('tool_call_id'), 'tool')}: {content}"})
            elif isinstance(m.get("content"), list) and any(isinstance(p, dict) and p.get("cache_control")
                                                            for p in m["content"]):
                # text parts with their own cache breakpoints (brain/report_cache.py): passed on as they are
                out.append({"role": "user", "content": [
                    {k: v for k, v in p.items() if k in ("type", "text", "cache_control")} for p in m["content"]]})
            elif content:
                out.append({"role": "user", "content": content})
        if not out or out[0]["role"] != "user":
            out.insert(0, {"role": "user", "content": "Begin."})
        if out[-1]["role"] == "assistant":           # no assistant prefill on current models
            out.append({"role": "user", "content": "Continue."})
        return "\n\n".join(system), out

    @staticmethod
    def _tools(tools) -> list[dict]:
        out = []
        for t in tools or ():
            fn = t.get("function", t)
            out.append({"name": fn["name"], "description": fn.get("description", ""),
                        "input_schema": fn.get("parameters") or {"type": "object", "properties": {}}})
        return out

    def create(self, model: str, messages: list[dict], tools=(), tool_choice: Any = "auto", **extra):
        system, msgs = self._messages(messages)
        fmt = extra.pop("response_format", None)
        if fmt and (fmt.get("type") if isinstance(fmt, dict) else None) in ("json_object", "json_schema"):
            system = f"{system}\n\n{JSON_ONLY}" if system else JSON_ONLY
        effort = EFFORT.get(str(extra.pop("reasoning_effort", None) or self.default_effort or ""), None)
        model = model or DEFAULT_MODEL
        kw: dict[str, Any] = {"model": model, "max_tokens": MAX_TOKENS, "messages": msgs}
        if model.startswith(FALLBACK_MODELS):        # server-side refusal fallbacks: not on Haiku
            kw.update(betas=[FALLBACK_BETA], fallbacks="default")
        if system:
            # the cache breakpoint on the system prompt, the part that is the same on every call: later calls read
            # it at a tenth of the price. Not top-level automatic caching: that marks the end of each request,
            # whose report is new every time, so every call paid the 1.25x write on its whole input and none ever
            # read (run 20261130-150303). 1 hour: the overseer looks every 10 real minutes
            kw["system"] = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral", "ttl": CACHE_TTL}}]
        if effort:
            kw["output_config"] = {"effort": effort}
        if tools:
            kw["tools"] = self._tools(tools)
            kw["tool_choice"] = {"type": "auto"}
            if extra.get("parallel_tool_calls") is False:
                kw["tool_choice"]["disable_parallel_tool_use"] = True
        with self.client.beta.messages.stream(**kw) as stream:
            resp = stream.get_final_message()
        texts, calls = [], []
        if resp.stop_reason != "refusal":
            for block in resp.content:
                if block.type == "text":
                    texts.append(block.text)
                elif block.type == "tool_use":
                    calls.append(SimpleNamespace(id=block.id, type="function", function=SimpleNamespace(
                        name=block.name, arguments=json.dumps(block.input))))
        text = "\n".join(texts).strip()
        if fmt and text.startswith("```"):
            text = FENCE.sub("", text).strip()
        u = resp.usage
        read = int(getattr(u, "cache_read_input_tokens", 0) or 0)
        wrote = int(getattr(u, "cache_creation_input_tokens", 0) or 0)
        _log_usage(model, system, int(u.input_tokens or 0), read, wrote, int(u.output_tokens or 0), effort)
        # cache writes cost 1.25x input (5-minute) or 2x (1-hour, CACHE_TTL): the callers price prompt_tokens at
        # the input rate, so a written token counts twice here (the 1-hour ttl every breakpoint uses)
        usage = SimpleNamespace(prompt_tokens=int(u.input_tokens or 0) + read + 2 * wrote,
                                completion_tokens=int(u.output_tokens or 0),
                                prompt_tokens_details=SimpleNamespace(cached_tokens=read))
        msg = SimpleNamespace(content=text or None, tool_calls=calls or None)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg,
                                                        finish_reason="tool_calls" if calls else "stop")],
                               usage=usage, model=getattr(resp, "model", model))


def _log_usage(model, system, fresh, read, wrote, out, effort) -> None:
    """One line per call in ~/.factorioai/claude_usage.jsonl ($FACTORIOAI_USAGE_LOG): which decider (its system
    prompt's first words), tokens in (fresh, cache read, cache written) and out, so the bill can be taken apart by
    numbers (run 20261130-150303: $2.57 in 28 minutes, nothing measured per call)."""
    try:
        import os
        import time
        from pathlib import Path
        p = Path(os.environ.get("FACTORIOAI_USAGE_LOG") or (Path.home() / ".factorioai" / "claude_usage.jsonl"))
        p.parent.mkdir(parents=True, exist_ok=True)
        who = " ".join(str(system or "").split()[:6])[:60]
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(time.time(), 1), "model": model, "who": who, "effort": effort,
                                "in_fresh": fresh, "in_cache_read": read, "in_cache_write": wrote,
                                "out": out}) + "\n")
    except Exception:  # noqa: BLE001 - the log never fails a call
        pass


def make_claude_client(api_key: str | None = None) -> ClaudeAdapter:
    import anthropic                               # imported here so the tests can run without the package
    return ClaudeAdapter(anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic())
