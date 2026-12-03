"""Build report/AtlasFit_Coach_report.pdf (3-5 pages) from the evaluation results.

    python make_report.py

Reads results/eval_results.json (from evaluate.py) and results/skills_list.json (from client_demo.py).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent
AUTHOR = "Asma Khomsi"
OUT = ROOT / "report" / "AtlasFit_Coach_report.pdf"

ss = getSampleStyleSheet()
ACC = colors.HexColor("#1f4e79")
body = ParagraphStyle("b", parent=ss["Normal"], fontName="Helvetica", fontSize=10.5, leading=14.2, spaceAfter=5)
small = ParagraphStyle("s", parent=body, fontSize=9, leading=11.5, spaceAfter=0)
h1 = ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=ACC, spaceAfter=2)
sub = ParagraphStyle("sub", parent=body, textColor=colors.HexColor("#555555"), spaceAfter=8)
h2 = ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=ACC,
                    spaceBefore=9, spaceAfter=4)
bul = ParagraphStyle("bul", parent=body, leftIndent=14, bulletIndent=3, spaceAfter=2)
W = A4[0] - 4 * cm


def P(t: str, s: ParagraphStyle = body) -> Paragraph:
    return Paragraph(t, s)


def B(items: list[str]) -> list[Paragraph]:
    return [Paragraph(i, bul, bulletText="•") for i in items]


def table(rows: list[list[str]], widths: list[float]) -> Table:
    t = Table([[Paragraph(c, small) for c in r] for r in rows], colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bbbbbb")),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde8f3")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return t


def evaluation_section() -> list:
    path = ROOT / "results" / "eval_results.json"
    s: list = [P("5. Evaluation", h2)]
    s.append(P("<b>Setup.</b> The same model, system prompt, 12 tools and a fresh copy of the gym data are used in both "
               "conditions. <i>Tools only</i>: the agent sees only the tools. <i>With skills</i>: the host also gives "
               "the skills catalog (name and description from <font name='Courier'>skills/list</font>) and two host "
               "tools, load_skill and read_skill_file, which read the skill through "
               "<font name='Courier'>resources/read</font> after verifying its digest. A simulated member answers once "
               "with the scenario's prepared answer when the agent's turn ends without saving a plan (for example after "
               "it asks for missing data). Success means every automatic check passed (checks read the saved "
               "plans, profile and logs). Steps = tool calls, skill loads included. Errors = failed tool calls + rule "
               "violations."))
    if not path.exists():
        s.append(P("<b>Results: run <font name='Courier'>python evaluate.py</font>, then "
                   "<font name='Courier'>python make_report.py</font> again.</b>"))
        return s
    res = json.loads(path.read_text("utf-8"))
    model = res[0]["model"] if res else "?"
    reps = max(r.get("repeat", 0) for r in res) + 1
    agg = []
    for cond, label in (("skills", "With skills"), ("tools_only", "Tools only")):
        rs = [r for r in res if r["condition"] == cond]
        if rs:
            agg.append([label, f"{sum(r['success'] for r in rs)}/{len(rs)}",
                        f"{sum(r['steps'] for r in rs) / len(rs):.1f}",
                        f"{sum(r['tool_errors'] for r in rs) / len(rs):.1f}",
                        f"{sum(r['rule_violations'] for r in rs) / len(rs):.1f}"])
    s.append(P(f"<b>Model:</b> {model} · {len({r['scenario'] for r in res})} scenarios × 2 conditions"
               + (f" × {reps} repetitions" if reps > 1 else "") + "."))
    s.append(table([["Condition", "Task success", "Avg steps", "Avg tool errors", "Avg rule violations"]] + agg,
                   [3.2 * cm, 2.8 * cm, 2.6 * cm, 3.2 * cm, W - 11.8 * cm]))
    s.append(Spacer(1, 6))
    rows = [["Scenario", "Condition", "OK", "Steps", "Err.", "Failed checks"]]
    for r in res:
        failed = "; ".join(c["name"] + (f" ({c['detail']})" if c["detail"] else "")
                           for c in r["checks"] if not c["passed"]) or "-"
        rows.append([f"{r['scenario']} {r['title']}", "skills" if r["condition"] == "skills" else "tools only",
                     "yes" if r["success"] else "no", str(r["steps"]), str(r["errors"]), failed])
    s.append(table(rows, [4.2 * cm, 1.7 * cm, 0.9 * cm, 1.1 * cm, 1.0 * cm, W - 8.9 * cm]))
    fails = Counter(c["name"] for r in res if r["condition"] == "tools_only" for c in r["checks"] if not c["passed"])
    sk = Counter(c["name"] for r in res if r["condition"] == "skills" for c in r["checks"] if not c["passed"])
    s.append(P("<b>What the numbers show.</b>", ParagraphStyle("x", parent=body, spaceBefore=6)))
    items = []
    if fails:
        items.append("Failed checks <b>without skills</b>: " +
                     ", ".join(f"{n} ({k}×)" for n, k in fails.most_common(4)) + ".")
    if sk:
        items.append("Failed checks <b>with skills</b>: " + ", ".join(f"{n} ({k}×)" for n, k in sk.most_common(4)) + ".")
    else:
        items.append("With skills, every automatic check passed.")
    items.append("<b>Reading the failures</b> (from the traces). The S1 and S2 tools-only failures are real agent "
                 "mistakes: it gave a beginner dumbbell exercises and 8-10 reps, and gave the member with a knee injury "
                 "a leg day without telling him to stop if it hurts. Both rules are written in the coach's skill, which "
                 "this agent did not have. The two S5 failures (one per condition) are false positives of the word-based "
                 "tuna check: in both runs the dislike was saved and no tuna was suggested, but phrases such as "
                 "\"tuna is off your list (... all out)\", \"this isn't tuna\" and \"tuna-free dinners\" were read as "
                 "suggestions. Counting only real mistakes, the agent succeeded in 5/5 scenarios with skills and 2/5 with "
                 "tools only.")
    items.append("<b>Why S3, S4 and S5 were equal.</b> In these scenarios both conditions behaved well, because part "
                 "of the gym's know-how is already in the tools: get_member_profile returns "
                 "<font name='Courier'>unknown_fields</font>, so the tools-only agent also asked Amira for her data, and "
                 "the description of update_food_preferences tells the agent to remember dislikes, so it also saved "
                 "\"tuna\". The skills made the difference where the rules cannot be guessed from the data: the coach's "
                 "beginner and injury rules (S1, S2). Design lesson: put data-driven hints in tools, and organisation "
                 "rules in skills.")
    items.append("Steps are usually <b>higher</b> with skills: loading SKILL.md and its rules file are extra calls, and "
                 "the skill asks the agent to check machines, the profile and the day summary before acting. The extra "
                 "steps buy correctness: the tools-only agent finishes faster but breaks gym rules it cannot know.")
    s += B(items)
    s.append(P("<b>Run history and checker fixes.</b> A first run (kept unchanged in "
               "<font name='Courier'>results/run1_before_checker_fixes/</font>) gave 2/5 with skills and 4/5 with tools "
               "only. Reading its traces showed three bugs in the test, not in the agent: the simulated member only "
               "answered messages containing a question mark, so the skills agent's numbered list of questions in S3 "
               "got no answer; the S1 check did not count the cable station (tagged \"multiple\") as a pulling exercise "
               "even when used for face pulls; and the S5 negation list missed \"left out\". These were fixed the same "
               "way for both conditions, the scenarios and other checks were not changed, and all 10 runs were "
               "repeated. The results above are from that second run."))
    s.append(P("<b>Limits.</b> Five scenarios with automatic checks and a scripted member is a small, controlled "
               "test, not a user study; one model was used and each scenario ran once per condition. The checks only test the gym's rules, not the quality of "
               "the advice. Results can vary between runs; <font name='Courier'>evaluate.py --repeat N</font> runs "
               "more repetitions."))
    return s


def build() -> None:
    s: list = [P("AtlasFit Coach: a gym's know-how served as Skills over MCP", h1),
               P(f"{AUTHOR} · CS586 AI for Emergent Applications · 4 December 2026", sub)]

    s += [P("1. Need", h2),
          P("<b>Domain and users.</b> Fitness and nutrition coaching inside one gym (the fictional Atlas Gym, Tunis). "
            "Users are the gym's members, especially beginners, who already ask general AI assistants for workouts "
            "and to track what they eat.")]
    s += [P("<b>Procedure the AI gets wrong.</b> Building a workout and a meal plan that fit <i>this</i> member in "
            "<i>this</i> gym. The know-how is organisation-specific and changes every week: which machines exist and "
            "which are out of order, the head coach's rules by level and injury, the nutritionist's targets and "
            "method, the local food table and each member's dislikes.")]
    s += [P("<b>Concrete failures of a general assistant.</b>")]
    s += B(["Observed in our evaluation (section 5), with an agent that had the gym's tools but not its skills: in S1 "
            "it gave a beginner dumbbell exercises and 8-10 reps, although the head coach's rule is machines only and "
            "10-15 reps; in S2 it gave a member with a knee injury a leg day without telling him to stop if it hurts.",
            "From my own experience tracking calories with ChatGPT: it forgot my weight and goal between "
            "conversations and suggested foods I had said I do not like.",
            "Asked for a meal plan with an incomplete profile, an assistant without the gym's procedure can assume "
            "an age and a weight instead of asking, and does the calorie arithmetic itself (tested in scenario S3)."])
    s += [P("<b>Need statement.</b> Members need an assistant that follows their gym's current machines and coaching "
            "rules and remembers them; the gym needs to update those rules in one place and have every member's "
            "assistant follow them immediately.")]

    s += [P("2. Why Skills over MCP", h2),
          table([["Option", "What it gives", "Why it is not enough here"],
                 ["Plain MCP (tools only)", "Live data: machines, profile, foods, maths.",
                  "The agent improvises the procedure: no coach rules, no nutritionist method, no safety rules."],
                 ["Local skills", "A SKILL.md each member installs by hand.",
                  "Copies drift: nobody knows when a machine breaks or a rule changes; members do not even know the "
                  "skill exists when they connect the gym's server."],
                 ["RAG over the gym's PDFs", "Relevant text snippets.",
                  "Returns passages, not a step-by-step procedure bound to the tools; old and new rules can be mixed."],
                 ["Skills over MCP", "Tools and skills from the same server, versioned together.",
                  "One source of truth owned by the gym; skills are loaded only when relevant (small context); works "
                  "in any compatible host."]],
                [3.4 * cm, 4.6 * cm, W - 8 * cm]),
          Spacer(1, 6),
          P("<b>Tools vs skills.</b> Tools hold data and do exact calculations; skills hold the procedure and the "
            "gym's rules. The nutrition calculator, for example, takes protein per kg and the calorie adjustment as "
            "parameters: the values for each goal are the nutritionist's rule, kept in the skill."),
          table([["Capability", "Type", "Who owns / updates it"],
                 ["list_equipment (status, substitutes, tags such as knee_load)", "Tool", "Front desk (data)"],
                 ["get_class_schedule, book_class (needs member confirmation)", "Tool", "Gym (data)"],
                 ["get/save_member_profile, update_food_preferences", "Tool", "Member data"],
                 ["search_foods (local food table)", "Tool", "Nutritionist (data)"],
                 ["calc_nutrition_targets, log_food, get_day_summary", "Tool", "Gym (exact maths)"],
                 ["save_workout_plan, save_meal_plan (validate ids, return totals)", "Tool", "Gym"],
                 ["build-workout-plan (+ references/coach-rules.md)", "Skill", "Head coach"],
                 ["meal-prep-plan (+ template and nutrition-rules.md)", "Skill", "Nutritionist"],
                 ["daily-nutrition-coach", "Skill", "Nutritionist"]],
                [9.4 * cm, 1.4 * cm, W - 10.8 * cm]),
          Spacer(1, 6),
          P("<b>Ownership.</b> The head coach owns the workout skill and the nutritionist owns the two nutrition "
            "skills. When a rule changes they edit the skill and bump <font name='Courier'>metadata.version</font>; "
            "the front desk keeps machine status current through the data, without touching the skills."),
          P("<b>Risk and safeguard.</b> Skill text is untrusted input: a tampered nutrition skill could push unsafe "
            "advice (a very low-calorie diet) or make the agent book classes without asking. Safeguards: the host "
            "verifies each file's size, sha256 digest and frontmatter against the manifest, reads only files listed "
            "in the manifest, and binds approval to the full set of digests, so a changed file revokes approval "
            "until the new version is approved again. Frontmatter cannot widen permissions. The critical rules are "
            "also enforced in the tools: the calculator never returns less than 1,200/1,500 kcal and refuses under "
            "18, pregnancy or a medical condition, and book_class requires the member's confirmation.")]

    listing = json.loads((ROOT / "results" / "skills_list.json").read_text("utf-8"))
    files = sum(len(x["resources"]) for x in listing["skills"])
    s += [P("3. The pilot", h2)]
    s += B(["<b>Server</b> (Python, official MCP SDK 2.x, stdio): 12 tools over mock data (27 machines, 5 classes, "
            "5 members, 35 local foods). It declares <font name='Courier'>resources</font> and "
            "<font name='Courier'>extensions[\"io.modelcontextprotocol/skills\"] = {\"directoryRead\": false}</font>.",
            "<b>Skills extension</b> (own implementation, ~120 lines): every file under <font name='Courier'>skills/</font> "
            "is a resource <font name='Courier'>skill://&lt;name&gt;/&lt;path&gt;</font>, read from disk on each "
            "request; <font name='Courier'>skills/list</font> returns each skill's unchanged frontmatter and a manifest "
            f"with uri, sha256 digest and size ({len(listing['skills'])} skills, {files} files); "
            "<font name='Courier'>skills/get</font> returns one entry or -32602 for an unknown URI.",
            "<b>Skills.</b> <i>meal-prep-plan</i> bundles supporting files (template and rules table); "
            "<i>build-workout-plan</i> and <i>daily-nutrition-coach</i> are workflows that call the tools "
            "(profile, equipment, log, summary, save). The nutrition skills ask for missing data before planning and "
            "save \"I don't like X\" with update_food_preferences.",
            "<b>Host/client</b> (<font name='Courier'>client_demo.py</font>): skills/list, skills/get, "
            "resources/read with size, digest and frontmatter verification, approvals bound to digests. The README "
            "contains the full skills/list output.",
            "<b>Version bump</b> (<font name='Courier'>version_demo.py</font>): in one session, the coach changes "
            "build-workout-plan from 1.0.0 to 1.1.0 (new plank rule). The host's retained manifest no longer "
            "matches, it refreshes the entry with skills/get, sees v1.1.0, revokes the old approval, re-approves and "
            "loads the new rule; skills/list then reports 1.1.0. No server restart.",
            "<b>Tests</b>: 5 offline pytest tests (manifest, unknown URI, path outside the manifest, version bump, "
            "safety in tools, and the evaluation loop with a scripted agent)."])

    s += [P("4. Example", h2),
          P("A member writes: <i>\"Breakfast: 2 eggs, bread and a coffee with milk. I train at 19:00.\"</i> With the "
            "daily-nutrition-coach skill the agent logs each food from the gym's table, reads what is left from "
            "get_day_summary, then saves a plan with a pre-workout snack 60-90 minutes before training and a dinner "
            "after it, covering the remaining protein. If the member answers \"I don't like tuna\", the dislike is "
            "saved in the profile, so every later conversation avoids it.")]

    s += evaluation_section()

    s += [KeepTogether([P("6. Conclusion", h2),
                        P("The gym's value is not only its data but its know-how, and that know-how changes often. "
                          "Shipping it as skills from the same MCP server as the tools gives members an assistant "
                          "that uses only real, working machines, follows the coach and the nutritionist, asks "
                          "instead of guessing, and remembers preferences, while the gym updates one versioned "
                          "source and keeps control through digests and approvals.")])]

    OUT.parent.mkdir(exist_ok=True)

    def foot(c, d):  # noqa: ANN001
        c.saveState()
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.grey)
        c.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"AtlasFit Coach · {AUTHOR} · page {d.page}")
        c.restoreState()

    SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.7 * cm,
                      bottomMargin=1.7 * cm, title="AtlasFit Coach report", author=AUTHOR).build(
        s, onFirstPage=foot, onLaterPages=foot)
    print(f"Written {OUT}")


if __name__ == "__main__":
    build()
