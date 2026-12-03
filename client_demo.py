"""Demo host for the Atlas Gym server: skills/list -> skills/get -> resources/read (+ verification).

    python client_demo.py            # list, get, load and verify the skills (stdio, server as a subprocess)
    python bump_version.py ...       # the coach publishes a new version of a skill
    python client_demo.py            # run again: the host sees the new version and re-approves it

Approvals are remembered in .host/approvals.json (bound to every file digest).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from atlasfit.host import SkillsHost
from atlasfit.server import fresh_state

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results"


def line(t: str = "") -> None:
    print(t, flush=True)


async def main() -> None:
    state = fresh_state(ROOT / ".host" / "state")
    params = StdioServerParameters(command=sys.executable, args=["-m", "atlasfit.server"], cwd=str(ROOT),
                                   env={**os.environ, "ATLASFIT_STATE": str(state), "PYTHONPATH": str(ROOT)})
    async with Client(params) as client:
        host = SkillsHost(client, approvals_file=ROOT / ".host" / "approvals.json")
        info = client.session.server_capabilities
        line("== 1. Server capabilities")
        line(f"   resources: {info.resources is not None}   extensions: {json.dumps(info.extensions)}")
        tools = await client.list_tools()
        line(f"   {len(tools.tools)} tools: {', '.join(t.name for t in tools.tools)}")

        line("\n== 2. skills/list")
        listing = await host.list_skills()
        OUT.mkdir(exist_ok=True)
        (OUT / "skills_list.json").write_text(json.dumps(listing, indent=2, ensure_ascii=False), "utf-8")
        for s in host.catalog():
            entry = host.entries[s["uri"]]
            line(f"   - {s['name']}  v{s['version']}  ({len(entry['resources'])} files)")
            line(f"     {s['description']}")
            for r in entry["resources"]:
                line(f"       {r['uri']}  {r['size']} B  {r['digest'][:19]}...")
        line(f"   (full JSON saved to results/skills_list.json)")

        line("\n== 3. skills/get (load by URI)")
        got = await host.get_skill("skill://meal-prep-plan/SKILL.md")
        line(f"   skill://meal-prep-plan/SKILL.md -> {got['skill']['frontmatter']['name']} "
             f"v{got['skill']['frontmatter']['metadata']['version']}")
        try:
            await host.get_skill("skill://does-not-exist/SKILL.md")
        except Exception as e:  # unknown skill -> -32602
            line(f"   skill://does-not-exist/SKILL.md -> error {getattr(e, 'code', '')}: {e}")

        line("\n== 4. resources/read + verification (size, sha256, frontmatter, approval)")
        for s in host.catalog():
            text = await host.load_skill(s["uri"])
            line(f"   {s['uri']}: {len(text.encode())} B verified")
        for ev in host.events:
            line(f"     approval: {ev}")
        tpl = await host.read_skill_file("skill://meal-prep-plan/SKILL.md", "assets/meal-prep-template.md")
        line(f"   supporting file assets/meal-prep-template.md verified ({len(tpl.encode())} B): "
             f"\"{tpl.splitlines()[0]}\"")
        try:
            await host.read_skill_file("skill://meal-prep-plan/SKILL.md", "../daily-nutrition-coach/SKILL.md")
        except Exception as e:
            line(f"   reading a file outside the manifest is refused: {e}")

        wk = await host.load_skill("skill://build-workout-plan/SKILL.md")
        line("\n== 5. build-workout-plan as the model receives it")
        for t in wk.splitlines():
            if t.strip().startswith(("version:", "updated:", "5. **Every session")):
                line("   | " + t)


if __name__ == "__main__":
    asyncio.run(main())
