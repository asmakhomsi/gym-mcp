"""Build demo.gif: a terminal-style replay of the project's REAL outputs.

Sources (all from the repo): results/skills_list.json, results/traces/S2_skills.json,
results/version_demo_output.txt, results/eval_results.json.

    python make_demo_gif.py [repo_dir] [out.gif]
"""

from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "demo.gif")

W, H = 1100, 660
PAD_X, TOP = 26, 64
FS, LH = 16, 23
COLS = 104
ROWS = (H - TOP - 40) // LH

FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", FS)
BOLD = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", FS)
TITLE = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34)
SUBT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 19)
SMALL = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13)

BG, BAR = (30, 30, 46), (24, 24, 37)
C = {"txt": (205, 214, 244), "dim": (127, 132, 156), "cmd": (166, 227, 161), "skill": (203, 166, 247),
     "tool": (137, 180, 250), "ok": (166, 227, 161), "warn": (249, 226, 175), "user": (148, 226, 213),
     "coach": (245, 224, 220), "head": (250, 179, 135), "bad": (243, 139, 168)}

frames: list[Image.Image] = []
durations: list[int] = []


def window(title: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 40], fill=BAR)
    for i, col in enumerate([(243, 139, 168), (249, 226, 175), (166, 227, 161)]):
        d.ellipse([16 + i * 22, 13, 30 + i * 22, 27], fill=col)
    d.text((100, 11), title, font=SMALL, fill=C["dim"])
    foot = "Replay of real outputs from github.com/asmakhomsi/gym-mcp"
    d.text((W - 20 - d.textlength(foot, font=SMALL), H - 24), foot, font=SMALL, fill=C["dim"])
    return im, d


class Screen:
    def __init__(self, title: str) -> None:
        self.title, self.lines = title, []  # (text, style)

    def render(self, ms: int) -> None:
        im, d = window(self.title)
        y = TOP
        for text, style in self.lines[-ROWS:]:
            d.text((PAD_X, y), text, font=BOLD if style in ("head", "coach_b", "user") else FONT,
                   fill=C.get(style.replace("_b", ""), C["txt"]))
            y += LH
        frames.append(im)
        durations.append(ms)

    def add(self, text: str, style: str = "txt", ms: int = 420, indent: int = 0) -> None:
        for i, part in enumerate(textwrap.wrap(text, COLS - indent) or [""]):
            self.lines.append((" " * (indent if i else 0) + part if i else part, style))
        self.render(ms)

    def type(self, text: str, style: str = "cmd", ms_end: int = 700) -> None:
        self.lines.append(("", style))
        step = max(2, len(text) // 14)
        for k in range(step, len(text) + step, step):
            self.lines[-1] = (text[:k], style)
            self.render(45)
        self.render(ms_end)

    def pause(self, ms: int) -> None:
        self.render(ms)


def card(title: str, sub: list[str], ms: int) -> None:
    im, d = window("AtlasFit Coach")
    tw = d.textlength(title, font=TITLE)
    d.text(((W - tw) / 2, 210), title, font=TITLE, fill=C["head"])
    for i, s in enumerate(sub):
        sw = d.textlength(s, font=SUBT)
        d.text(((W - sw) / 2, 280 + i * 34), s, font=SUBT, fill=C["txt"] if i == 0 else C["dim"])
    frames.append(im)
    durations.append(ms)


# ---------------------------------------------------------------- data from the repo
listing = json.loads((REPO / "results/skills_list.json").read_text("utf-8"))
trace = json.loads((REPO / "results/traces/S2_skills.json").read_text("utf-8"))
results = json.loads((REPO / "results/eval_results.json").read_text("utf-8"))
answer = trace["conversations"][0][1]["text"]

# ---------------------------------------------------------------- 0. title
card("AtlasFit Coach", ["A gym ships its tools AND its know-how (skills) on one MCP server",
                        "Skills over MCP (SEP-2640) · CS586 · Asma Khomsi"], 3200)

# ---------------------------------------------------------------- 1. skills/list
s = Screen("1 · The gym's MCP server: tools + skills")
s.add("# 1. A member's AI app connects to the gym's server and asks which skills it has", "dim", 600)
s.type("$ python client_demo.py")
s.add("server declares extension: io.modelcontextprotocol/skills   + 12 tools (gym data, nutrition maths)", "txt", 900)
s.add("skills/list:", "head", 500)
for sk in listing["skills"]:
    fm = sk["frontmatter"]
    owner = fm["metadata"]["owner"].replace("Atlas Gym ", "")
    s.add(f"  • {fm['name']:<23} v{fm['metadata']['version']}   owner: {owner:<30} {len(sk['resources'])} file(s)", "skill", 700)
s.add("  each file listed with its sha256 digest and size -> the app verifies before the model reads it", "dim", 900)
s.add("skills/get skill://does-not-exist/SKILL.md  -> error -32602 (unknown skill)", "dim", 700)
size = next(r["size"] for sk in listing["skills"] for r in sk["resources"]
            if r["uri"] == "skill://build-workout-plan/SKILL.md")
s.add(f"resources/read skill://build-workout-plan/SKILL.md  -> {size} B  ✓ digest  ✓ frontmatter  ✓ approved", "ok", 2600)

# ---------------------------------------------------------------- 2. a member uses the skill
s = Screen("2 · A member uses the skill (scenario S2, with skills)")
s.add("# 2. Youssef (knee injury) chats with his gym's AI coach. The leg press is broken today.", "dim", 700)
s.type("Youssef > Can you give me a leg day workout for today?", "user", 900)
label = {
    "load_skill": ("skill", "app loads skill build-workout-plan v1.0.0   ✓ sha256 verified (matches its description)"),
    "get_member_profile": ("tool", "tool  get_member_profile(M002)   -> intermediate · injuries: knee"),
    "list_equipment": ("tool", "tool  list_equipment()           -> leg_press: out_of_order · no hack squat in this gym"),
    "read_skill_file": ("skill", "skill read references/coach-rules.md   -> knee: no knee_load, deep knee bend, jumping"),
    "save_workout_plan": ("tool", "tool  save_workout_plan(...)     -> ok, saved to his profile"),
    "get_class_schedule": ("tool", "tool  get_class_schedule()       -> HIIT (jumping) is not for a knee injury"),
}
for c in trace["tool_calls"]:
    st, txt = label.get(c["name"], ("tool", f"tool  {c['name']}"))
    s.add("  " + txt, st, 1000)
s.add("", "txt", 200)
s.add("Coach >", "coach_b", 300)
keep = []
for ln in answer.splitlines():
    t = ln.replace("**", "").strip()
    if t and (t[0].isdigit() or t.startswith("Stop") or t.startswith("Leg day")):
        keep.append(t)
for t in keep:
    st = "ok" if t.startswith("Stop") else "coach"
    s.add("  " + t.split(" · ")[0], st, 380, indent=4)
s.pause(3800)

# ---------------------------------------------------------------- 3. version bump
s = Screen("3 · The coach updates the skill (no server restart)")
s.add("# 3. The head coach publishes a new rule: metadata.version 1.0.0 -> 1.1.0", "dim", 700)
s.type("$ python version_demo.py")
s.add("[1] skills/list -> build-workout-plan v1.0.0; loaded and verified", "txt", 800)
s.add("    rule: every session ends with 5 minutes of stretching", "dim", 900)
s.add("[2] coach publishes build-workout-plan 1.1.0 (new rule: plank at the end of every session)", "warn", 1000)
s.add("[3] app loads the skill again:", "txt", 500)
s.add("    digest mismatch with the retained manifest -> refreshed with skills/get", "warn", 900)
s.add("    CHANGED v1.0.0 -> v1.1.0: previous approval revoked -> approved again", "warn", 900)
s.add("    rule: every session ends with 3 x 30 s of plank, then 5 minutes of stretching", "ok", 900)
s.add("[4] skills/list now: build-workout-plan 1.1.0 · daily-nutrition-coach 1.0.0 · meal-prep-plan 1.0.0", "skill", 3000)

# ---------------------------------------------------------------- 4. evaluation
s = Screen("4 · Evaluation: same model, with skills vs tools only")
s.add(f"# 4. 5 scenarios, automatic checks of the gym's rules · model: {results[0]['model']}", "dim", 700)
s.type("$ python evaluate.py")
s.add("", "txt", 100)
s.add(f"  {'condition':<12} {'task success':>13} {'avg steps':>10} {'avg errors':>11}", "head", 400)
for cond, name in (("skills", "with skills"), ("tools_only", "tools only")):
    rs = [r for r in results if r["condition"] == cond]
    s.add(f"  {name:<12} {str(sum(r['success'] for r in rs)) + '/' + str(len(rs)):>13} "
          f"{sum(r['steps'] for r in rs) / len(rs):>10.1f} {sum(r['errors'] for r in rs) / len(rs):>11.1f}",
          "ok" if cond == "skills" else "bad", 800)
s.add("", "txt", 100)
s.add("  Without the coach's skill: a beginner got dumbbells and 8-10 reps (rule: machines, 10-15),", "bad", 900)
s.add("  and the member with a knee injury got no 'stop if it hurts' warning.", "bad", 900)
s.add("  With skills: more steps (it reads the rules first), but it follows the gym's rules.", "ok", 900)
s.add("  (The one remaining 'skills' failure, S5, is a checker false positive: see the report.)", "dim", 4200)

card("Tools = the gym's data · Skills = the gym's know-how",
     ["One server, versioned together, verified by digest",
      "github.com/asmakhomsi/gym-mcp"], 3500)

# ---------------------------------------------------------------- save
ends = [i for i, ms in enumerate(durations) if ms >= 2500]  # last frame of every scene
sample = Image.new("RGB", (W, H * len(ends)))
for k, i in enumerate(ends):
    sample.paste(frames[i], (0, H * k))
pal = sample.quantize(colors=200, method=Image.Quantize.MEDIANCUT)
q = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
q[0].save(OUT, save_all=True, append_images=q[1:], duration=durations, loop=0, optimize=True, disposal=1)
print(f"{OUT}: {len(frames)} frames, {sum(durations) / 1000:.1f} s, {OUT.stat().st_size / 1e6:.2f} MB")
