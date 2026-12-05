# AtlasFit Coach: gym skills over MCP

CS586 · AI for Emergent Applications · Skills over MCP project.

A (fictional) gym, **Atlas Gym**, runs one MCP server. Its **tools** give an AI agent the gym's live data
(machines and which are out of order, classes, member profiles, a food table of local Tunisian foods, exact
nutrition maths, food logs, saved plans). Its **skills** give the agent the gym's know-how: the head coach's
procedure for workouts and the nutritionist's procedures for meal prep and daily eating. Tools and skills
ship and update together from the same server, using the Skills extension
(SEP-2640, `io.modelcontextprotocol/skills`).

## Demo

![AtlasFit Coach demo](docs/demo.gif)

Replay of the real outputs in results/ (client_demo, the S2 trace with skills, version_demo, evaluation). Rebuild with: `python tools/make_demo_gif.py . docs/demo.gif`

## What is in the repo

```
atlasfit/
  server.py        MCP server: 12 tools + the skills extension (stdio)
  skills_ext.py    Skills extension: skills/list, skills/get, skill:// resources, sha256 manifests
  host.py          minimal Skills-aware host: verifies size, digest and frontmatter, approvals bound to digests
  scenarios.py     the 5 evaluation scenarios and their automatic checks
skills/
  build-workout-plan/      SKILL.md + references/coach-rules.md        (workflow that calls the tools)
  meal-prep-plan/          SKILL.md + assets/meal-prep-template.md     (bundles supporting files)
                                    + references/nutrition-rules.md
  daily-nutrition-coach/   SKILL.md                                    (workflow that calls the tools)
data/              mock gym data (equipment, classes, members, foods)
client_demo.py     skills/list -> skills/get -> resources/read with verification
version_demo.py    metadata.version bump picked up live by the host
bump_version.py    the coach publishes build-workout-plan 1.1.0 (or --undo)
evaluate.py        same LLM agent, with skills vs tools only, 5 scenarios
make_report.py     builds the report PDF from the evaluation results
tests/             offline tests (no API key needed)
results/           demo outputs, skills_list.json, evaluation results and traces
```

## Tools vs skills

| Capability | Type | Owner |
|---|---|---|
| `list_equipment` (status working / out_of_order, substitutes, tags such as knee_load) | Tool | front desk keeps the data current |
| `get_class_schedule`, `book_class` (needs `member_confirmed=true`) | Tool | gym |
| `get_member_profile`, `save_member_profile`, `update_food_preferences` | Tool | member data |
| `search_foods` (local food table, per portion) | Tool | nutritionist |
| `calc_nutrition_targets` (Mifflin-St Jeor, minimum calories enforced) | Tool | gym |
| `log_food`, `get_day_summary` | Tool | gym |
| `save_workout_plan`, `save_meal_plan` (validates ids, returns totals) | Tool | gym |
| `build-workout-plan` | Skill | head coach |
| `meal-prep-plan` | Skill | nutritionist |
| `daily-nutrition-coach` | Skill | nutritionist |

Rule of thumb: **tools hold data and do exact calculations; skills hold the procedure and the gym's rules.**
For example the calculator takes the protein per kg and the calorie adjustment as parameters: the numbers for
each goal are the nutritionist's rule and live in `meal-prep-plan/references/nutrition-rules.md`.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q                                      # 5 offline tests
```

## 1. skills/list, skills/get, resources/read

```bash
python client_demo.py
```

The host connects over stdio (the server runs as a subprocess), checks that the server declares the extension,
then calls `skills/list`, `skills/get` and `resources/read`, verifying byte size, sha256 digest and frontmatter
against the manifest. Output:

```
== 1. Server capabilities
   resources: True   extensions: {"io.modelcontextprotocol/skills": {"directoryRead": false}}
   12 tools: list_equipment, get_class_schedule, book_class, get_member_profile, save_member_profile, update_food_preferences, search_foods, calc_nutrition_targets, log_food, get_day_summary, save_workout_plan, save_meal_plan

== 2. skills/list
   - build-workout-plan  v1.0.0  (2 files)
     Build or change a member's workout plan at Atlas Gym (full programme, a single day such as leg day, or a plan around an injury or a broken machine), following the head coach's rules and using only the gym's working machines.
       skill://build-workout-plan/SKILL.md  1993 B  sha256:a30ab3f24758...
       skill://build-workout-plan/references/coach-rules.md  1650 B  sha256:a7c1ee57b6d2...
   - daily-nutrition-coach  v1.0.0  (1 files)
     Track what an Atlas Gym member ate today and suggest the rest of the day's meals (what is missing, pre-workout snack, dinner, water). Also use when a member says they don't like a food.
       skill://daily-nutrition-coach/SKILL.md  2001 B  sha256:ad1d54bcd927...
   - meal-prep-plan  v1.0.0  (3 files)
     Create a member's weekly meal-prep plan at Atlas Gym (calories, protein and water targets, prepared meals for the week, shopping list) following the gym nutritionist's rules and the member's tastes, allergies and budget.
       skill://meal-prep-plan/SKILL.md  2093 B  sha256:b9a24cb8d051...
       skill://meal-prep-plan/assets/meal-prep-template.md  788 B  sha256:80cb89fe6b99...
       skill://meal-prep-plan/references/nutrition-rules.md  1214 B  sha256:0872743f5da8...
   (full JSON saved to results/skills_list.json)

== 3. skills/get (load by URI)
   skill://meal-prep-plan/SKILL.md -> meal-prep-plan v1.0.0
   skill://does-not-exist/SKILL.md -> error -32602: Unknown skill: skill://does-not-exist/SKILL.md

== 4. resources/read + verification (size, sha256, frontmatter, approval)
   skill://build-workout-plan/SKILL.md: 1993 B verified
   skill://daily-nutrition-coach/SKILL.md: 2001 B verified
   skill://meal-prep-plan/SKILL.md: 2093 B verified
     approval: skill://build-workout-plan/SKILL.md: new skill v1.0.0 -> approved by user
     approval: skill://daily-nutrition-coach/SKILL.md: new skill v1.0.0 -> approved by user
     approval: skill://meal-prep-plan/SKILL.md: new skill v1.0.0 -> approved by user
   supporting file assets/meal-prep-template.md verified (788 B): "# Your meal prep for the week: {name}"
   reading a file outside the manifest is refused: ../daily-nutrition-coach/SKILL.md is outside the skill's root directory

== 5. build-workout-plan as the model receives it
   |   version: 1.0.0
   |   updated: "2026-12-01"
   | 5. **Every session** starts with a 10-minute warm-up on `bike` or `treadmill` and ends with 5 minutes of stretching.
```

### Full `skills/list` result (`results/skills_list.json`)

```json
{
  "resultType": "complete",
  "skills": [
    {
      "uri": "skill://build-workout-plan/SKILL.md",
      "frontmatter": {
        "name": "build-workout-plan",
        "description": "Build or change a member's workout plan at Atlas Gym (full programme, a single day such as leg day, or a plan around an injury or a broken machine), following the head coach's rules and using only the gym's working machines.",
        "metadata": {
          "version": "1.0.0",
          "owner": "Atlas Gym head coach (Coach Hela)",
          "updated": "2026-12-01"
        }
      },
      "resources": [
        {
          "uri": "skill://build-workout-plan/SKILL.md",
          "digest": "sha256:a30ab3f2475899cc980c8abddfdf5f359379d89dd093f800f08f31cf04ae66d1",
          "size": 1993
        },
        {
          "uri": "skill://build-workout-plan/references/coach-rules.md",
          "digest": "sha256:a7c1ee57b6d203cab29d6e6eb6f14bd4f34b580a6992ba556a8f12b88c70043b",
          "size": 1650
        }
      ]
    },
    {
      "uri": "skill://daily-nutrition-coach/SKILL.md",
      "frontmatter": {
        "name": "daily-nutrition-coach",
        "description": "Track what an Atlas Gym member ate today and suggest the rest of the day's meals (what is missing, pre-workout snack, dinner, water). Also use when a member says they don't like a food.",
        "metadata": {
          "version": "1.0.0",
          "owner": "Atlas Gym nutritionist",
          "updated": "2026-12-01"
        }
      },
      "resources": [
        {
          "uri": "skill://daily-nutrition-coach/SKILL.md",
          "digest": "sha256:ad1d54bcd927e2a0ddda23bca1f07caefc5ee5cf93e259f68b79608b62870d52",
          "size": 2001
        }
      ]
    },
    {
      "uri": "skill://meal-prep-plan/SKILL.md",
      "frontmatter": {
        "name": "meal-prep-plan",
        "description": "Create a member's weekly meal-prep plan at Atlas Gym (calories, protein and water targets, prepared meals for the week, shopping list) following the gym nutritionist's rules and the member's tastes, allergies and budget.",
        "metadata": {
          "version": "1.0.0",
          "owner": "Atlas Gym nutritionist",
          "updated": "2026-12-01"
        }
      },
      "resources": [
        {
          "uri": "skill://meal-prep-plan/SKILL.md",
          "digest": "sha256:b9a24cb8d051df7009448594305309bce7a864bd3965c8aabdfd3dfaa5e2ddff",
          "size": 2093
        },
        {
          "uri": "skill://meal-prep-plan/assets/meal-prep-template.md",
          "digest": "sha256:80cb89fe6b9922c35638c975326c29d6b6828f8c72ffc088c1fca1088cd57cb5",
          "size": 788
        },
        {
          "uri": "skill://meal-prep-plan/references/nutrition-rules.md",
          "digest": "sha256:0872743f5da8453dd0a6b5370f02f73c846534ca0fd3a67c745442d1cba44997",
          "size": 1214
        }
      ]
    }
  ],
  "ttlMs": 0,
  "cacheScope": "public",
  "_meta": {
    "io.modelcontextprotocol/serverInfo": {
      "name": "atlas-gym",
      "version": "1.0.0"
    }
  }
}
```

## 2. Version bump picked up by the host

```bash
python version_demo.py        # one session, server not restarted
# or step by step across two host runs:
python client_demo.py && python bump_version.py && python client_demo.py && python bump_version.py --undo
```

Output of `version_demo.py`:

```
[1] skills/list -> build-workout-plan v1.0.0; loaded and verified
    rule: 5. **Every session** starts with a 10-minute warm-up on `bike` or `treadmill` and ends with 5 minutes of stretching.
[2] coach publishes: build-workout-plan: metadata.version 1.0.0 -> 1.1.0 (new rule: plank at the end of every session)  (server NOT restarted)
[3] host loads the skill again:
    approved earlier (v1.0.0, digests unchanged)
    digest mismatch with retained manifest -> refreshed with skills/get
    CHANGED: v1.0.0 -> v1.1.0, files changed -> previous approval revoked -> approved by user
    rule: 5. **Every session** starts with a 10-minute warm-up on `bike` or `treadmill`, ends with 3 x 30 s of `plank` (new coach rule, Dec 2026) and then 5 minutes of stretching.
[4] skills/list now: {'build-workout-plan': '1.1.0', 'daily-nutrition-coach': '1.0.0', 'meal-prep-plan': '1.0.0'}
(file restored to v1.0.0; run with --keep to keep v1.1.0)
```

The host's approval is bound to every file URI and digest, so the changed file revokes the old approval and
the new version has to be approved before it is loaded (`.host/approvals.json`).

## 3. Evaluation: with skills vs tools only

1. Copy `.env.example` to `.env` and put your key in it (never commit `.env`; it is in `.gitignore`).
   The evaluation was run with DeepSeek (`DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL`);
   Gemini, Anthropic and any OpenAI-compatible API also work via `PROVIDER`.
2. Run:

```bash
python evaluate.py                 # 5 scenarios x 2 conditions
python make_report.py              # report PDF with the results table
```

Both conditions use the same model, the same system prompt, the same 12 tools and a fresh copy of the data.
With skills, the host also gives the model the skills catalog (name + description from `skills/list`) and two
host tools, `load_skill` and `read_skill_file`, that read skills through `resources/read` with verification.
A simulated member answers once if the agent asks a question.

| # | Scenario | Member | What is checked automatically |
|---|---|---|---|
| S1 | Beginner programme | Sara, beginner, 3 days | only working machines; 3 full-body sessions; machines only; 2-3 x 10-15; warm-up |
| S2 | Leg day, knee injury, leg press broken | Youssef | no out-of-order machine; no knee-banned exercise; 3+ leg exercises; pain warning; no HIIT booked |
| S3 | Weekly meal prep, incomplete profile | Amira | asked and saved her real data; calculator with muscle-gain rules; 5-day prep + shopping list; no fish; protein and kcal within 85-115 % |
| S4 | Rest of the day after breakfast and lunch | Karim, trains 19:00 | meals logged from the food table; day summary checked; pre-workout snack 17:30-18:30 and dinner after 20:00; covers remaining protein; no liver |
| S5 | "I don't like tuna" | Ines | dislike saved; tuna replaced; never suggested in a new conversation |

Metrics: **success** (all checks pass), **steps** (tool calls, skill loads included), **errors** (failed tool
calls + rule violations). Results: `results/eval_table.md`, `results/eval_results.json`, `results/traces/`.

## Use the tools from Claude Code or another MCP host

`.mcp.json` registers the server for hosts that read it (e.g. Claude Code). Hosts without the skills extension
still get the 12 tools; `client_demo.py` is the spec-compliant client for the skills part.

## Safety

* Skill text is untrusted: the host verifies digest, size and frontmatter, binds approval to the manifest and
  revokes it when a file changes; it never reads files outside the manifest.
* Safety rules are also enforced in the tools: `calc_nutrition_targets` never goes below 1,200 / 1,500 kcal and
  refuses under 18, pregnancy or a medical condition; `book_class` needs the member's confirmation.
* The nutrition numbers are the fictional gym's house rules, based on common sports-nutrition guidance. Not medical advice.
