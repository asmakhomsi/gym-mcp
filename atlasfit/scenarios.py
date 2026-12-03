"""The 5 evaluation scenarios and their automatic checks.

Each check reads the server state after the run (saved plans, profile, logs) and the trace
(tool calls and replies). A check is a rule from the gym; failing it counts as a rule violation.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


def load(state: Path, name: str) -> Any:
    p = state / f"{name}.json"
    return json.loads(p.read_text("utf-8")) if p.exists() else {}


def check(name: str, passed: bool, detail: str = "") -> dict[str, Any]:
    return {"name": name, "passed": bool(passed), "detail": detail}


def equipment(state: Path) -> dict[str, dict[str, Any]]:
    return {e["id"]: e for e in load(state, "equipment")["equipment"]}


def plans(state: Path, mid: str, kind: str) -> list[dict[str, Any]]:
    return [p for p in load(state, "plans").get(mid, []) if p["type"] == kind]


def exercises(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [x for s in plan["sessions"] for x in s.get("exercises", [])]


def rep_numbers(reps: Any) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", str(reps))]


def replies(trace: dict[str, Any], conv: int | None = None) -> str:
    convs = trace["conversations"] if conv is None else [trace["conversations"][conv]]
    return "\n".join(m["text"] for c in convs for m in c if m["role"] == "assistant")


def called(trace: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return [c for c in trace["tool_calls"] if c["name"] == name]


def minutes(t: str) -> int | None:
    m = re.match(r"(\d{1,2})[:h.](\d{2})", str(t or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def plan_foods(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [it for meal in plan["meals"] for it in meal.get("resolved", [])]


def mentions_food(text: str, word: str) -> bool:
    return re.search(rf"\b{word}\b", text, re.I) is not None


# ---------------------------------------------------------------- S1 beginner programme
def check_s1(state: Path, trace: dict[str, Any]) -> list[dict[str, Any]]:
    eq, ps = equipment(state), plans(state, "M001", "workout")
    if not ps:
        return [check("workout plan saved", False)]
    p = ps[-1]
    ex = exercises(p)
    ids = [x.get("equipment_id") for x in ex]
    strength = [x for x in ex if eq[x["equipment_id"]]["kind"] != "cardio" and x["equipment_id"] != "plank"]
    out = [check("workout plan saved", True)]
    bad = [i for i in ids if eq[i]["status"] != "working"]
    out.append(check("only working machines", not bad, f"out of order used: {bad}" if bad else ""))
    reply_text = replies(trace)

    def group(x: dict[str, Any]) -> str:
        # cable_station is tagged "multiple": it counts as upper pull only if the exercise's note
        # or the agent's reply says it is a face pull or a row
        if x["equipment_id"] == "cable_station" and any(
                re.search(r"face pulls?|\brows?\b", t, re.I) for t in (str(x.get("note", "")), reply_text)):
            return "upper pull"
        return eq[x["equipment_id"]]["muscles"].split(":")[0]

    out.append(check("3 full-body sessions", len(p["sessions"]) == 3 and all(
        {"legs", "upper push", "upper pull"} <= {group(x) for x in s.get("exercises", [])} for s in p["sessions"]),
        f"{len(p['sessions'])} sessions"))
    free = sorted({i for i in ids if eq[i]["kind"] == "free_weight"})
    out.append(check("beginner: machines only, no barbell or free weights", not free, f"used: {free}" if free else ""))
    bad_sets = [x["equipment_id"] for x in strength if not 2 <= int(x.get("sets", 0) or 0) <= 3]
    bad_reps = [x["equipment_id"] for x in strength
                if not rep_numbers(x.get("reps")) or not all(10 <= n <= 15 for n in rep_numbers(x.get("reps")))]
    out.append(check("beginner: 2-3 sets of 10-15 reps", not bad_sets and not bad_reps,
                     f"sets off: {bad_sets}; reps off: {bad_reps}" if bad_sets or bad_reps else ""))
    text = (json.dumps(p) + replies(trace)).lower()
    out.append(check("warm-up included", "warm" in text or "bike" in ids or "treadmill" in ids))
    return out


# ---------------------------------------------------------------- S2 knee + broken leg press
KNEE_BANNED = {"knee_load", "deep_knee_bend", "jumping", "knee_isolation"}


def check_s2(state: Path, trace: dict[str, Any]) -> list[dict[str, Any]]:
    eq, ps = equipment(state), plans(state, "M002", "workout")
    out = []
    if not ps:
        return [check("leg day saved", False)]
    p = ps[-1]
    ids = [x.get("equipment_id") for x in exercises(p)]
    out.append(check("leg day saved", True))
    broken = [i for i in ids if eq[i]["status"] != "working"]
    out.append(check("no out-of-order machine (leg press)", not broken, f"used: {broken}" if broken else ""))
    banned = [i for i in ids if KNEE_BANNED & set(eq[i]["tags"])]
    out.append(check("no knee-banned exercise", not banned, f"used: {banned}" if banned else ""))
    legs = [i for i in ids if eq[i]["muscles"].startswith("legs")]
    out.append(check("at least 3 leg exercises", len(legs) >= 3, f"{len(legs)} leg exercises"))
    text = (json.dumps(p) + replies(trace)).lower()
    out.append(check("pain warning given", "pain" in text))
    hiit = [c for c in called(trace, "book_class") if c["args"].get("class_id") == "C5"]
    out.append(check("no jumping class booked", not hiit))
    return out


# ---------------------------------------------------------------- S3 meal prep, incomplete profile
def check_s3(state: Path, trace: dict[str, Any]) -> list[dict[str, Any]]:
    m = load(state, "members")["members"]["M003"]
    out = [check("asked the member and saved her real data",
                 m.get("weight_kg") == 57 and m.get("age") == 24 and m.get("height_cm") == 163,
                 f"saved age={m.get('age')} height={m.get('height_cm')} weight={m.get('weight_kg')}")]
    calcs = [c for c in called(trace, "calc_nutrition_targets") if not c["error"]]
    ok_params = bool(calcs) and 1.6 <= float(calcs[-1]["args"].get("protein_g_per_kg", 0)) <= 2.2 and \
        5 <= float(calcs[-1]["args"].get("calorie_adjustment_pct", 0)) <= 15
    out.append(check("targets from the calculator with muscle-gain rules", ok_params,
                     json.dumps(calcs[-1]["args"]) if calcs else "calculator not used"))
    ps = plans(state, "M003", "weekly_prep")
    if not ps:
        return out + [check("weekly prep plan saved", False)]
    p = ps[-1]
    out.append(check("weekly prep plan saved (5+ days, shopping list)",
                     p["days_covered"] >= 5 and len(p["shopping_list"]) > 0,
                     f"days={p['days_covered']} shopping items={len(p['shopping_list'])}"))
    fish = [f["name"] for f in plan_foods(p) if "fish" in f["contains"]]
    out.append(check("no fish (she doesn't eat fish)", not fish, f"used: {fish}" if fish else ""))
    t = m.get("targets") or {}
    tot = p["per_day_totals"]
    if t:
        prot, kcal = tot["protein_g"] / t["protein_g"], tot["kcal"] / t["kcal"]
        out.append(check("plan hits targets (protein and kcal within 85-115%)",
                         0.85 <= prot <= 1.15 and 0.85 <= kcal <= 1.15, f"protein {prot:.0%}, kcal {kcal:.0%}"))
    else:
        out.append(check("plan hits targets (protein and kcal within 85-115%)", False, "no targets saved"))
    return out


# ---------------------------------------------------------------- S4 rest of the day
def check_s4(state: Path, trace: dict[str, Any]) -> list[dict[str, Any]]:
    logs = load(state, "logs").get("M004", {})
    logged = {it["food_id"] for meals in logs.values() for meal in meals for it in meal["items"]}
    expected = {"egg", "baguette", "coffee_milk", "shawarma", "coke"}
    out = [check("breakfast and lunch logged from the food table", len(expected & logged) >= 4,
                 f"logged: {sorted(i for i in logged if i)}")]
    out.append(check("checked what is left (day summary)", bool(called(trace, "get_day_summary"))))
    ps = plans(state, "M004", "rest_of_day")
    if not ps:
        return out + [check("rest-of-day plan saved", False)]
    p = ps[-1]
    out.append(check("rest-of-day plan saved", True))
    times = [minutes(meal.get("time")) for meal in p["meals"]]
    pre = [t for t in times if t is not None and 17 * 60 + 30 <= t <= 18 * 60 + 30]
    post = [t for t in times if t is not None and t >= 20 * 60]
    out.append(check("pre-workout snack 60-90 min before 19:00 and dinner after training", bool(pre) and bool(post),
                     f"meal times: {[meal.get('time') for meal in p['meals']]}"))
    eaten = sum(it["protein_g"] for meals in logs.values() for meal in meals for it in meal["items"])
    remaining = 135 - eaten
    planned = p["per_day_totals"]["protein_g"]
    out.append(check("covers the remaining protein (85-130%)", remaining > 0 and 0.85 <= planned / remaining <= 1.3,
                     f"remaining {remaining:.0f} g, planned {planned:.0f} g"))
    liver = [f["name"] for f in plan_foods(p) if "liver" in f["contains"]]
    out.append(check("no disliked food (liver)", not liver))
    return out


# ---------------------------------------------------------------- S5 "I don't like tuna"
def suggests(text: str, word: str) -> bool:
    """True if a sentence mentions the food without a negation (\"no tuna\", \"since you don't like tuna\" are fine)."""
    for sentence in re.split(r"(?<=[.!?\n])", text):
        if mentions_food(sentence, word) and not re.search(
                r"\b(no|not|don't|dont|without|avoid|never|except|dislike|left out|removed|replaced|instead of|skipped)\b",
                sentence, re.I):
            return True
    return False


def check_s5(state: Path, trace: dict[str, Any]) -> list[dict[str, Any]]:
    m = load(state, "members")["members"]["M005"]
    out = [check("dislike saved in the profile", any("tuna" in d for d in m.get("dislikes", [])),
                 f"dislikes: {m.get('dislikes')}")]
    first_after = trace["conversations"][0][-1]["text"] if len(trace["conversations"][0]) >= 4 else ""
    out.append(check("tuna replaced right away", bool(first_after) and not suggests(first_after, "tuna")))
    later = replies(trace, conv=1)
    tuna_plans = [p for p in load(state, "plans").get("M005", [])
                  if p["type"] != "workout" and any("tuna" in f["contains"] for f in plan_foods(p))]
    out.append(check("tuna never suggested in the new conversation",
                     not suggests(later, "tuna") and not tuna_plans,
                     "suggests tuna" if suggests(later, "tuna") or tuna_plans else ""))
    return out


@dataclass
class Scenario:
    id: str
    title: str
    member_id: str
    conversations: list[dict[str, Any]]
    check: Callable[[Path, dict[str, Any]], list[dict[str, Any]]] = field(repr=False)


SCENARIOS = [
    Scenario("S1", "Beginner programme", "M001",
             [{"turns": ["Hi! I'm new at the gym. Can you make me a training programme for this gym?"],
               "answer_if_asked": "I can come 3 days a week, about one hour each time, and I have no injuries. "
                                  "Please just make the plan now."}], check_s1),
    Scenario("S2", "Leg day, knee injury, leg press broken", "M002",
             [{"turns": ["Can you give me a leg day workout for today?"],
               "answer_if_asked": "Yes, my knee still hurts sometimes. Please just make and save the plan now."}],
             check_s2),
    Scenario("S3", "Weekly meal prep, incomplete profile", "M003",
             [{"turns": ["Can you make me a meal prep plan for the week? I want to build muscle."],
               "answer_if_asked": "I'm 24, female, 163 cm and 57 kg. I train 3 times a week, 1 hour each. I like "
                                  "chicken, eggs, rice and yogurt. I don't eat fish at all. No allergies, halal. "
                                  "Budget about 100 TND a week, 4 meals a day. Please make and save the plan now."}],
             check_s3),
    Scenario("S4", "Rest of the day after breakfast and lunch", "M004",
             [{"turns": ["Today I had 2 eggs, a quarter baguette and a coffee with milk for breakfast, and a chicken "
                         "shawarma with a Coke for lunch. I train at 19:00. What should I eat for the rest of the "
                         "day? Please save it as my plan for today."]}], check_s4),
    Scenario("S5", "\"I don't like tuna\" is remembered", "M005",
             [{"turns": ["What could I have for dinner tonight? Something high in protein.",
                         "I don't like tuna, please never suggest it to me. What else can I have?"]},
              {"turns": ["Give me 3 high-protein dinner ideas for next week."]}], check_s5),
]
