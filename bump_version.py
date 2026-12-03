"""The coach publishes a new version of a skill (used for the version-bump demo).

    python bump_version.py            # build-workout-plan 1.0.0 -> 1.1.0 + new rule (gym bought a hack squat? no: a core rule)
    python bump_version.py --undo     # back to 1.0.0

Only the skill file changes. The server is not restarted: it serves the new bytes on the next request.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent / "skills" / "build-workout-plan" / "SKILL.md"
NEW_RULE = ("5. **Every session** starts with a 10-minute warm-up on `bike` or `treadmill`, ends with 3 x 30 s of "
            "`plank` (new coach rule, Dec 2026) and then 5 minutes of stretching.")
OLD_RULE = ("5. **Every session** starts with a 10-minute warm-up on `bike` or `treadmill` and ends with 5 minutes of "
            "stretching.")


def set_version(text: str, version: str, updated: str) -> str:
    text = re.sub(r"(\n  version: )\S+", rf"\g<1>{version}", text, count=1)
    return re.sub(r'(\n  updated: )"[^"]*"', rf'\g<1>"{updated}"', text, count=1)


def main() -> None:
    text = SKILL.read_text("utf-8")
    if "--undo" in sys.argv:
        text = set_version(text.replace(NEW_RULE, OLD_RULE), "1.0.0", "2026-12-01")
        print("build-workout-plan restored to 1.0.0")
    else:
        if NEW_RULE in text:
            print("Already at 1.1.0")
            return
        text = set_version(text.replace(OLD_RULE, NEW_RULE), "1.1.0", "2026-12-04")
        print("build-workout-plan: metadata.version 1.0.0 -> 1.1.0 (new rule: plank at the end of every session)")
    SKILL.write_text(text, "utf-8", newline="\n")  # keep LF on Windows so size/digest stay the same


if __name__ == "__main__":
    main()
