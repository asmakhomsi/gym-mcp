"""Version bump picked up live, in ONE session (server keeps running).

1. host lists skills and loads build-workout-plan v1.0.0;
2. the coach publishes v1.1.0 (bump_version.py edits the file on disk);
3. the host loads the skill again: its retained manifest is stale, so the digest check fails,
   the host refreshes the entry with skills/get, sees v1.1.0, revokes the old approval,
   re-approves and loads the new instructions;
4. skills/list now shows v1.1.0.
At the end the file is restored to v1.0.0 (pass --keep to keep v1.1.0).
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from atlasfit.host import SkillsHost
from atlasfit.server import fresh_state

ROOT = Path(__file__).resolve().parent
URI = "skill://build-workout-plan/SKILL.md"


def rule(text: str) -> str:
    return next(t for t in text.splitlines() if t.startswith("5. **Every session"))


async def main() -> None:
    subprocess.run([sys.executable, "bump_version.py", "--undo"], cwd=ROOT, check=True, capture_output=True)
    state = fresh_state(ROOT / ".host" / "state")
    approvals = ROOT / ".host" / "approvals_version_demo.json"
    approvals.unlink(missing_ok=True)
    params = StdioServerParameters(command=sys.executable, args=["-m", "atlasfit.server"], cwd=str(ROOT),
                                   env={**os.environ, "ATLASFIT_STATE": str(state), "PYTHONPATH": str(ROOT)})
    async with Client(params) as client:
        host = SkillsHost(client, approvals_file=approvals)
        await host.list_skills()
        v = host.entries[URI]["frontmatter"]["metadata"]["version"]
        text = await host.load_skill(URI)
        print(f"[1] skills/list -> build-workout-plan v{v}; loaded and verified")
        print(f"    rule: {rule(text)}")

        out = subprocess.run([sys.executable, "bump_version.py"], cwd=ROOT, check=True, capture_output=True, text=True)
        print(f"[2] coach publishes: {out.stdout.strip()}  (server NOT restarted)")

        host.events.clear()
        text = await host.load_skill(URI)  # retained v1.0.0 manifest -> digest mismatch -> skills/get -> re-approve
        print("[3] host loads the skill again:")
        for ev in host.events:
            print(f"    {ev.split(': ', 1)[1]}")
        print(f"    rule: {rule(text)}")

        listing = await host.list_skills()
        vs = {s["frontmatter"]["name"]: s["frontmatter"]["metadata"]["version"] for s in listing["skills"]}
        print(f"[4] skills/list now: {vs}")

    if "--keep" not in sys.argv:
        subprocess.run([sys.executable, "bump_version.py", "--undo"], cwd=ROOT, check=True, capture_output=True)
        print("(file restored to v1.0.0; run with --keep to keep v1.1.0)")


if __name__ == "__main__":
    asyncio.run(main())
