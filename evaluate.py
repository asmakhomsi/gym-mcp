"""Evaluation: the same LLM agent runs 5 scenarios twice: with skills, and with tools only.

    python evaluate.py                      # all scenarios, both conditions
    python evaluate.py --scenarios S1 S3    # a subset
    python evaluate.py --repeat 2           # run every pair twice

Configuration comes from .env (never commit it):
    PROVIDER=gemini            # gemini | anthropic | openai | deepseek (default: deepseek if DEEPSEEK_API_KEY is set)
    GEMINI_API_KEY=...         # or ANTHROPIC_API_KEY / OPENAI_API_KEY / DEEPSEEK_API_KEY
                               # deepseek also reads DEEPSEEK_BASE_URL and DEEPSEEK_MODEL
    MODEL=gemini-2.5-flash     # optional, provider default otherwise
    REQUEST_DELAY=4            # optional, seconds between model calls (free tiers)

Outputs (results/): eval_results.json, eval_table.md, traces/<scenario>_<condition>.json
Each run uses a fresh copy of the gym data and a fresh in-process server.
Metrics per run:
  success = every automatic check passed
  steps   = tool calls made by the agent (gym tools + skill loads)
  errors  = tool calls that failed + rule violations (failed checks)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from mcp import Client

from atlasfit.host import SkillsHost
from atlasfit.scenarios import SCENARIOS, Scenario
from atlasfit.server import create_server, fresh_state

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
MAX_MODEL_CALLS_PER_TURN = 20

SYSTEM = (
    "You are the AI assistant that Atlas Gym gives to its members. You are talking with member {member_id}. "
    "Today is Friday 4 December 2026. Use the gym's tools to get data and to save plans. "
    "Reply in English, clearly and briefly. If you need information from the member, ask and wait for the answer."
)
SKILLS_PROMPT = (
    "\n\nThe gym publishes skills: procedures written by its head coach and nutritionist. When a request matches a "
    "skill, first call load_skill with its name and follow its steps; use read_skill_file for the files it mentions.\n"
    "Available skills:\n{catalog}"
)


# ====================================================================== model providers
def _clean_schema(s: Any, defs: dict[str, Any] | None = None) -> Any:
    """Make MCP/pydantic JSON schemas acceptable to every provider (Gemini included):
    inline $ref/$defs, collapse Optional (anyOf with null), drop titles/defaults/additionalProperties."""
    if isinstance(s, dict):
        if defs is None:
            defs = s.get("$defs", {})
        if "$ref" in s:
            return _clean_schema(defs[s["$ref"].split("/")[-1]], defs)
        if "anyOf" in s:
            non_null = [x for x in s["anyOf"] if x.get("type") != "null"]
            if len(non_null) == 1:
                merged = {**{k: v for k, v in s.items() if k != "anyOf"}, **non_null[0]}
                return _clean_schema(merged, defs)
        out = {}
        for k, v in s.items():
            if k in ("title", "$schema", "additionalProperties", "default", "$defs"):
                continue
            out[k] = _clean_schema(v, defs)
        return out
    if isinstance(s, list):
        return [_clean_schema(x, defs) for x in s]
    return s


class Provider:
    def __init__(self) -> None:
        self.delay = float(os.environ.get("REQUEST_DELAY", "0"))
        self.calls = 0

    def _pause(self) -> None:
        if self.calls and self.delay:
            time.sleep(self.delay)
        self.calls += 1

    @staticmethod
    def _retry(fn: Any) -> Any:
        for attempt in range(6):
            try:
                return fn()
            except Exception as e:  # rate limits / transient errors
                msg = str(e)
                if attempt < 5 and any(x in msg for x in ("429", "rate", "RESOURCE_EXHAUSTED", "overloaded", "503", "500")):
                    wait = 15 * (attempt + 1)
                    print(f"      (provider busy, retrying in {wait}s)", flush=True)
                    time.sleep(wait)
                    continue
                raise


class OpenAICompatProvider(Provider):
    """Gemini (OpenAI-compatible endpoint) or any OpenAI-compatible API."""

    def __init__(self, kind: str) -> None:
        super().__init__()
        from openai import OpenAI

        if kind == "gemini":
            key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            base = "https://generativelanguage.googleapis.com/v1beta/openai/"
            self.model = os.environ.get("MODEL", "gemini-2.5-flash")
            if not self.delay:
                self.delay = 4.0
        elif kind == "deepseek":
            key = os.environ.get("DEEPSEEK_API_KEY")
            base = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
            self.model = os.environ.get("DEEPSEEK_MODEL") or os.environ.get("MODEL", "deepseek-flash")
        else:
            key = os.environ.get("OPENAI_API_KEY")
            base = os.environ.get("OPENAI_BASE_URL")
            self.model = os.environ.get("MODEL", "gpt-4.1-mini")
        if not key:
            sys.exit(f"Missing API key for {kind} in .env")
        self.client = OpenAI(api_key=key, base_url=base)
        self.name = f"{kind}:{self.model}"

    def new_chat(self, system: str, tools: list[dict[str, Any]]) -> dict[str, Any]:
        return {"messages": [{"role": "system", "content": system}],
                "tools": [{"type": "function", "function": self._fn(t)} for t in tools]}

    @staticmethod
    def _fn(t: dict[str, Any]) -> dict[str, Any]:
        fn = {"name": t["name"], "description": t["description"]}
        schema = _clean_schema(t["schema"])
        if schema.get("properties"):  # tools without arguments: no parameters object (Gemini dislikes empty objects)
            fn["parameters"] = schema
        return fn

    def add_user(self, chat: dict[str, Any], text: str) -> None:
        chat["messages"].append({"role": "user", "content": text})

    def step(self, chat: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
        self._pause()
        r = self._retry(lambda: self.client.chat.completions.create(
            model=self.model, messages=chat["messages"], tools=chat["tools"], temperature=0))
        msg = r.choices[0].message
        calls = [{"id": c.id or f"call_{i}", "name": c.function.name, "args": json.loads(c.function.arguments or "{}")}
                 for i, c in enumerate(msg.tool_calls or [])]
        entry: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
        reasoning = getattr(msg, "reasoning_content", None)
        if reasoning:  # DeepSeek thinking mode: must be sent back with tool calls
            entry["reasoning_content"] = reasoning
        if msg.tool_calls:
            # keep every field the provider sent (Gemini puts its thought signature in extra fields)
            entry["tool_calls"] = []
            for tc, c in zip(msg.tool_calls, calls):
                d = tc.model_dump(exclude_none=True)
                d["id"] = c["id"]
                entry["tool_calls"].append(d)
        chat["messages"].append(entry)
        return msg.content or "", calls

    def add_tool_results(self, chat: dict[str, Any], results: list[tuple[dict[str, Any], str]]) -> None:
        for call, out in results:
            chat["messages"].append({"role": "tool", "tool_call_id": call["id"], "content": out})


class AnthropicProvider(Provider):
    def __init__(self) -> None:
        super().__init__()
        import anthropic

        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            sys.exit("Missing ANTHROPIC_API_KEY in .env")
        self.client = anthropic.Anthropic(api_key=key)
        self.model = os.environ.get("MODEL", "claude-haiku-5-5")
        self.name = f"anthropic:{self.model}"

    def new_chat(self, system: str, tools: list[dict[str, Any]]) -> dict[str, Any]:
        return {"system": system, "messages": [],
                "tools": [{"name": t["name"], "description": t["description"],
                           "input_schema": _clean_schema(t["schema"])} for t in tools]}

    def add_user(self, chat: dict[str, Any], text: str) -> None:
        chat["messages"].append({"role": "user", "content": text})

    def step(self, chat: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
        self._pause()
        r = self._retry(lambda: self.client.messages.create(
            model=self.model, max_tokens=4000, system=chat["system"], messages=chat["messages"],
            tools=chat["tools"], temperature=0))
        chat["messages"].append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in r.content]})
        text = "".join(b.text for b in r.content if b.type == "text")
        calls = [{"id": b.id, "name": b.name, "args": b.input} for b in r.content if b.type == "tool_use"]
        return text, calls

    def add_tool_results(self, chat: dict[str, Any], results: list[tuple[dict[str, Any], str]]) -> None:
        chat["messages"].append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c["id"], "content": out} for c, out in results]})


def make_provider() -> Provider:
    default = "deepseek" if os.environ.get("DEEPSEEK_API_KEY") else "gemini"
    kind = os.environ.get("PROVIDER", default).lower()
    if kind == "anthropic":
        return AnthropicProvider()
    if kind in ("gemini", "openai", "deepseek"):
        return OpenAICompatProvider(kind)
    sys.exit(f"Unknown PROVIDER {kind!r}")


# ====================================================================== one run
SKILL_TOOLS = [
    {"name": "load_skill", "description": "Load one of the gym's skills (its SKILL.md instructions) by name.",
     "schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "read_skill_file", "description": "Read a supporting file of a loaded skill, e.g. references/coach-rules.md.",
     "schema": {"type": "object", "properties": {"skill": {"type": "string"}, "path": {"type": "string"}},
                "required": ["skill", "path"]}},
]


def _is_error(text: str) -> bool:
    try:
        data = json.loads(text)
        return isinstance(data, dict) and data.get("ok") is False
    except (json.JSONDecodeError, TypeError):
        return False


async def run_once(provider: Provider, sc: Scenario, with_skills: bool) -> dict[str, Any]:
    cond = "skills" if with_skills else "tools_only"
    state = fresh_state(ROOT / ".eval_state" / f"{sc.id}_{cond}")
    server = create_server(state, with_skills=with_skills)
    trace: dict[str, Any] = {"scenario": sc.id, "condition": cond, "model": provider.name, "conversations": []}
    calls_log: list[dict[str, Any]] = []
    async with Client(server) as client:
        host = SkillsHost(client, approvals_file=None) if with_skills else None
        tools = [{"name": t.name, "description": t.description or "", "schema": t.input_schema}
                 for t in (await client.list_tools()).tools]
        system = SYSTEM.format(member_id=sc.member_id)
        if host:
            await host.list_skills()
            catalog = "\n".join(f"- {s['name']}: {s['description']}" for s in host.catalog())
            system += SKILLS_PROMPT.format(catalog=catalog)
            tools = tools + SKILL_TOOLS
        by_name = {s["name"]: s["uri"] for s in host.catalog()} if host else {}

        async def execute(call: dict[str, Any]) -> str:
            name, args = call["name"], call["args"] or {}
            try:
                if name == "load_skill":
                    uri = by_name.get(args.get("name", ""))
                    out = await host.load_skill(uri) if uri else json.dumps({"ok": False, "error": "unknown skill"})
                elif name == "read_skill_file":
                    uri = by_name.get(args.get("skill", ""))
                    out = (await host.read_skill_file(uri, args.get("path", ""))) if uri else \
                        json.dumps({"ok": False, "error": "unknown skill"})
                else:
                    r = await client.call_tool(name, args)
                    out = "\n".join(getattr(c, "text", "") for c in r.content)
                    if r.is_error:
                        out = json.dumps({"ok": False, "error": out})
            except Exception as e:
                out = json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"})
            calls_log.append({"name": name, "args": args, "error": _is_error(out), "output": out[:1500]})
            return out

        for conv in sc.conversations:
            chat = provider.new_chat(system, tools)
            transcript: list[dict[str, str]] = []
            pending = list(conv["turns"])
            answer_if_asked = conv.get("answer_if_asked")
            while pending:
                user_msg = pending.pop(0)
                provider.add_user(chat, user_msg)
                transcript.append({"role": "user", "text": user_msg})
                final = ""
                turn_start = len(calls_log)
                for _ in range(MAX_MODEL_CALLS_PER_TURN):
                    text, calls = provider.step(chat)
                    if not calls:
                        final = text
                        break
                    results = [(c, await execute(c)) for c in calls]
                    provider.add_tool_results(chat, results)
                transcript.append({"role": "assistant", "text": final})
                # simulated member: answers once if the scenario provides an answer and the agent's turn
                # ended without saving a plan (no save_workout_plan / save_meal_plan call in this turn)
                saved_plan = any(c["name"] in ("save_workout_plan", "save_meal_plan") for c in calls_log[turn_start:])
                if not pending and answer_if_asked and not saved_plan:
                    pending.append(answer_if_asked)
                    answer_if_asked = None
            trace["conversations"].append(transcript)
    trace["tool_calls"] = calls_log
    checks = sc.check(state, trace)
    tool_errors = sum(c["error"] for c in calls_log)
    failed = [c for c in checks if not c["passed"]]
    result = {"scenario": sc.id, "title": sc.title, "condition": cond, "model": provider.name,
              "success": not failed, "steps": len(calls_log), "tool_errors": tool_errors,
              "rule_violations": len(failed), "errors": tool_errors + len(failed), "checks": checks}
    trace["result"] = result
    (RESULTS / "traces").mkdir(parents=True, exist_ok=True)
    (RESULTS / "traces" / f"{sc.id}_{cond}.json").write_text(json.dumps(trace, indent=1, ensure_ascii=False), "utf-8")
    return result


def write_table(results: list[dict[str, Any]], model: str) -> str:
    rows = ["| Scenario | Condition | Success | Steps | Tool errors | Rule violations | Failed checks |",
            "|---|---|---|---|---|---|---|"]
    for r in results:
        failed = "; ".join(c["name"] for c in r["checks"] if not c["passed"]) or "-"
        rows.append(f"| {r['scenario']} {r['title']} | {r['condition']} | {'yes' if r['success'] else 'no'} | "
                    f"{r['steps']} | {r['tool_errors']} | {r['rule_violations']} | {failed} |")
    summary = []
    for cond in ("skills", "tools_only"):
        rs = [r for r in results if r["condition"] == cond]
        if rs:
            summary.append(f"| {cond} | {sum(r['success'] for r in rs)}/{len(rs)} | "
                           f"{sum(r['steps'] for r in rs) / len(rs):.1f} | {sum(r['errors'] for r in rs) / len(rs):.1f} |")
    md = (f"# Evaluation results\n\nModel: `{model}` · date: {time.strftime('%Y-%m-%d %H:%M')}\n\n"
          "| Condition | Task success | Avg steps | Avg errors |\n|---|---|---|---|\n" + "\n".join(summary) +
          "\n\n" + "\n".join(rows) + "\n")
    (RESULTS / "eval_table.md").write_text(md, "utf-8")
    return md


async def main() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", nargs="*", default=[s.id for s in SCENARIOS])
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args()
    provider = make_provider()
    RESULTS.mkdir(exist_ok=True)
    results = []
    for rep in range(args.repeat):
        for sc in [s for s in SCENARIOS if s.id in args.scenarios]:
            for with_skills in (True, False):
                cond = "skills" if with_skills else "tools_only"
                print(f"[{sc.id}] {sc.title} — {cond} ...", flush=True)
                r = await run_once(provider, sc, with_skills)
                r["repeat"] = rep
                results.append(r)
                print(f"      success={r['success']} steps={r['steps']} errors={r['errors']}"
                      + ("" if r["success"] else "  failed: " + ", ".join(c["name"] for c in r["checks"] if not c["passed"])),
                      flush=True)
    (RESULTS / "eval_results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), "utf-8")
    print("\n" + write_table(results, provider.name))


if __name__ == "__main__":
    asyncio.run(main())
