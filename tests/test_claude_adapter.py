"""Claude for the deciders: the adapter keeps their call shape (bots/claude_adapter.py)."""

import json
import sys
from types import SimpleNamespace

import pytest

from claude_adapter import JSON_ONLY, ClaudeAdapter


@pytest.fixture(autouse=True)
def _usage_log(monkeypatch, tmp_path):
    monkeypatch.setenv("FACTORIOAI_USAGE_LOG", str(tmp_path / "usage.jsonl"))
    return tmp_path / "usage.jsonl"


class _Stream:
    def __init__(self, resp):
        self.resp = resp

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.resp


def _client(resp, seen):
    def stream(**kw):
        seen.update(kw)
        return _Stream(resp)
    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)),
                           with_options=lambda **kw: _client(resp, seen))


def _resp(blocks, stop="end_turn"):
    usage = SimpleNamespace(input_tokens=100, output_tokens=50, cache_read_input_tokens=900,
                            cache_creation_input_tokens=0)
    return SimpleNamespace(content=blocks, stop_reason=stop, usage=usage, model="claude-opus-5-5")


def test_a_json_decision_round_trip():
    seen = {}
    a = ClaudeAdapter(_client(_resp([SimpleNamespace(type="thinking", thinking=""),
                                     SimpleNamespace(type="text", text='```json\n{"orders": []}\n```')]), seen))
    r = a.with_options(timeout=300, max_retries=1).chat.completions.create(
        model="claude-opus-5-5", messages=[{"role": "system", "content": "You oversee."},
                                           {"role": "user", "content": "{}"}],
        response_format={"type": "json_object"}, reasoning_effort="high")
    assert json.loads(r.choices[0].message.content) == {"orders": []}       # fences stripped
    sys_block = seen["system"][0]
    assert sys_block["text"].startswith("You oversee.") and JSON_ONLY in sys_block["text"]
    assert sys_block["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert seen["output_config"] == {"effort": "high"} and seen["fallbacks"] == "default"
    assert "cache_control" not in seen and "thinking" not in seen
    u = r.usage
    assert (u.prompt_tokens, u.prompt_tokens_details.cached_tokens, u.completion_tokens) == (1000, 900, 50)


def test_tools_and_history_and_refusal():
    seen = {}
    call = SimpleNamespace(type="tool_use", id="t1", name="place", input={"x": 1})
    a = ClaudeAdapter(_client(_resp([call]), seen))
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "go"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c0", "function": {"name": "look", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c0", "content": "ok"}]
    tools = [{"type": "function", "function": {"name": "place", "description": "d", "parameters": {"type": "object"}}}]
    r = a.chat.completions.create(model="claude-opus-5-5", messages=msgs, tools=tools, reasoning_effort="minimal")
    tc = r.choices[0].message.tool_calls[0]
    assert tc.function.name == "place" and json.loads(tc.function.arguments) == {"x": 1}
    assert seen["tools"][0]["input_schema"] == {"type": "object"} and seen["tool_choice"] == {"type": "auto"}
    assert seen["output_config"] == {"effort": "low"}
    assert [m["role"] for m in seen["messages"]] == ["user", "assistant", "user"]
    r = ClaudeAdapter(_client(_resp([], stop="refusal"), {})).chat.completions.create(
        model="claude-opus-5-5", messages=[{"role": "user", "content": "x"}])
    assert r.choices[0].message.content is None


def test_the_provider_switch_fills_every_decider_model(monkeypatch):
    from arena import cli
    monkeypatch.setenv("FACTORIOAI_PROVIDER", "anthropic")
    monkeypatch.setattr(sys, "argv", ["arena", "local-run"])
    args = SimpleNamespace(provider="openai", model=None, assessor_model="gpt-6.1-terra", overseer_model="gpt-6.1-sol",
                           designer_model=None, fixer_model=None)
    cli._claude_defaults(args)
    assert args.provider == "anthropic"
    assert {args.overseer_model, args.designer_model, args.fixer_model} == {"claude-opus-5-5"}
    assert args.model == "claude-haiku-5-5"            # the strategist (Sonnet until 2026-12-06)
    assert args.assessor_model == "claude-haiku-5-5"


def test_haiku_prompts_past_100k_pay_the_higher_prices():
    import openai_bot
    assert openai_bot.cost_usd("claude-haiku-5-5", 50_000, 0, 1000) == (50_000 * 0.10 + 1000 * 0.50) / 1e6
    assert openai_bot.cost_usd("claude-haiku-5-5", 120_000, 0, 0) == 5 * 120_000 * 0.10 / 1e6
    assert openai_bot.cost_usd("claude-opus-5-5", 120_000, 0, 0) == 120_000 * 4.0 / 1e6


def test_every_call_is_logged_with_its_tokens(_usage_log):
    import json as _json
    a = ClaudeAdapter(_client(_resp([SimpleNamespace(type="text", text="{}")]), {}))
    a.chat.completions.create(model="claude-sonnet-5-5", messages=[{"role": "system", "content": "You plan the build"},
                                                                    {"role": "user", "content": "{}"}],
                              reasoning_effort="medium")
    row = _json.loads(_usage_log.read_text().splitlines()[-1])
    assert row["model"] == "claude-sonnet-5-5" and row["who"].startswith("You plan the build")
    assert (row["in_fresh"], row["in_cache_read"], row["out"], row["effort"]) == (100, 900, 50, "medium")

def test_report_parts_keep_their_cache_breakpoints_and_writes_are_priced():
    from brain.report_cache import CachedReport
    seen = {}
    resp = _resp([SimpleNamespace(type="text", text="{}")])
    resp.usage.cache_creation_input_tokens = 300
    cache = CachedReport()
    parts = cache.content({"sites": [{"id": 1, "health": {"working": 3}}], "minute": 10}, now=0)
    r = ClaudeAdapter(_client(resp, seen)).chat.completions.create(
        model="claude-opus-5-5", messages=[{"role": "system", "content": "s"}, {"role": "user", "content": parts}])
    sent = seen["messages"][0]["content"]
    assert isinstance(sent, list) and sent[0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert r.usage.prompt_tokens == 100 + 900 + 2 * 300          # a 1-hour cache write costs 2x input
