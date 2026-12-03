"""AtlasFit Coach: the MCP server of the (fictional) Atlas Gym.

Tools  = the gym's data and exact calculations (machines, classes, member profiles,
         food table, nutrition maths, logs and saved plans).
Skills = the gym's know-how (coach + nutritionist procedures), served with the
         Skills extension from the `skills/` folder.

Run over stdio:   python -m atlasfit.server
Without skills:   ATLASFIT_SKILLS=off python -m atlasfit.server   (tools-only baseline)
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

from typing_extensions import NotRequired, TypedDict

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from atlasfit.skills_ext import SkillsExtension

ROOT = Path(__file__).resolve().parent.parent
TODAY = os.environ.get("ATLASFIT_TODAY", "2026-12-04")  # a Friday; fixed so runs are reproducible

INSTRUCTIONS = (
    "Atlas Gym server. Tools give the gym's live data: machines and their status, classes, "
    "member profiles, the gym food table, nutrition calculations, food logs and saved plans. "
    "The gym's coach and nutritionist publish their procedures as skills (skills/list)."
)


class Store:
    """JSON state for one server instance (a fresh copy of data/ per run)."""

    def __init__(self, state_dir: Path) -> None:
        self.dir = state_dir

    def load(self, name: str) -> Any:
        p = self.dir / f"{name}.json"
        return json.loads(p.read_text("utf-8")) if p.exists() else {}

    def save(self, name: str, data: Any) -> None:
        (self.dir / f"{name}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")


def fresh_state(target: Path) -> Path:
    """Copy the pristine mock data into `target` (used by the client demo and the evaluation)."""
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(ROOT / "data", target)
    return target


class FoodItem(TypedDict):
    food_id: NotRequired[str]
    servings: NotRequired[float]
    custom_name: NotRequired[str]
    kcal: NotRequired[float]
    protein_g: NotRequired[float]
    carbs_g: NotRequired[float]
    fat_g: NotRequired[float]


class Meal(TypedDict):
    name: str
    time: NotRequired[str]
    items: list[FoodItem]


class Exercise(TypedDict):
    equipment_id: str
    sets: int
    reps: str
    note: NotRequired[str]


class Session(TypedDict):
    day: str
    focus: NotRequired[str]
    exercises: list[Exercise]


PROFILE_FIELDS = {"name", "age", "sex", "height_cm", "weight_kg", "goal", "level", "months_training", "days_per_week",
                  "session_minutes", "training_time", "injuries", "medical", "pregnant", "likes", "dislikes",
                  "allergies", "diet", "budget_tnd_per_week", "meals_per_day"}
REQUIRED_FOR_TARGETS = ["age", "sex", "height_cm", "weight_kg", "goal", "days_per_week", "session_minutes"]
GOALS = {"lose_fat", "build_muscle", "maintain"}
MIN_KCAL = {"male": 1500, "female": 1200}


def create_server(state_dir: str | Path | None = None, with_skills: bool | None = None,
                  skills_dir: str | Path | None = None) -> MCPServer:
    state = Path(state_dir or os.environ.get("ATLASFIT_STATE", ROOT / "state"))
    if not state.exists():
        fresh_state(state)
    if with_skills is None:
        with_skills = os.environ.get("ATLASFIT_SKILLS", "on") != "off"
    db = Store(state)
    extensions = [SkillsExtension(skills_dir or ROOT / "skills")] if with_skills else []
    mcp = MCPServer("atlas-gym", instructions=INSTRUCTIONS, version="1.0.0", extensions=extensions)

    # ------------------------------------------------------------------ helpers
    def member(mid: str) -> dict[str, Any]:
        members = db.load("members")["members"]
        if mid not in members:
            raise ToolError(f"Unknown member {mid!r}. Known ids: {', '.join(members)}")
        return members[mid]

    def put_member(mid: str, m: dict[str, Any]) -> None:
        data = db.load("members")
        data["members"][mid] = m
        db.save("members", data)

    def foods() -> dict[str, dict[str, Any]]:
        return {f["id"]: f for f in db.load("foods")["foods"]}

    def totals(items: list[dict[str, Any]]) -> dict[str, float]:
        t = {"kcal": 0.0, "protein_g": 0.0, "carbs_g": 0.0, "fat_g": 0.0}
        for it in items:
            for k in t:
                t[k] += it[k]
        return {k: round(v, 1) for k, v in t.items()}

    def resolve_items(items: list[dict[str, Any]], allow_custom: bool) -> tuple[list[dict[str, Any]], list[str]]:
        table, out, problems = foods(), [], []
        for it in items:
            servings = float(it.get("servings", 1) or 1)
            fid = it.get("food_id")
            if fid in table:
                f = table[fid]
                out.append({"food_id": fid, "name": f["name"], "servings": servings, "estimate": False,
                            "contains": f["contains"],
                            **{k: round(f[k] * servings, 1) for k in ("kcal", "protein_g", "carbs_g", "fat_g")}})
            elif allow_custom and it.get("custom_name") and "kcal" in it:
                out.append({"food_id": None, "name": it["custom_name"], "servings": servings, "estimate": True,
                            "contains": [], **{k: round(float(it.get(k, 0)) * servings, 1)
                                               for k in ("kcal", "protein_g", "carbs_g", "fat_g")}})
            else:
                problems.append(f"unknown food_id {fid!r}" + (" (or give custom_name + kcal for an estimate)" if allow_custom else ""))
        return out, problems

    # ------------------------------------------------------------------ gym data
    @mcp.tool()
    def list_equipment() -> dict[str, Any]:
        """List every machine and station in Atlas Gym with muscle group, kind, status
        ('working' or 'out_of_order'), the coach's substitute and tags (e.g. knee_load, jumping, barbell).
        Equipment not in this list does not exist in the gym."""
        return db.load("equipment")

    @mcp.tool()
    def get_class_schedule() -> dict[str, Any]:
        """This week's group classes: day, time, coach and spots left."""
        return db.load("classes")

    @mcp.tool()
    def book_class(member_id: str, class_id: str, member_confirmed: bool) -> dict[str, Any]:
        """Book a class for a member. member_confirmed must be true: only book after the member said yes."""
        if not member_confirmed:
            return {"ok": False, "error": "Booking needs the member's explicit confirmation."}
        member(member_id)
        cls = {c["id"]: c for c in db.load("classes")["classes"]}.get(class_id)
        if not cls:
            return {"ok": False, "error": f"Unknown class {class_id!r}"}
        if cls["spots_left"] <= 0:
            return {"ok": False, "error": f"{cls['name']} is full"}
        b = db.load("bookings") or {"bookings": []}
        b["bookings"].append({"member_id": member_id, "class_id": class_id})
        db.save("bookings", b)
        return {"ok": True, "booked": cls}

    # ------------------------------------------------------------------ members
    @mcp.tool()
    def get_member_profile(member_id: str) -> dict[str, Any]:
        """A member's saved profile (body data, goal, level, schedule, injuries, likes/dislikes,
        allergies, diet, budget, saved nutrition targets). Fields that are null are unknown."""
        m = member(member_id)
        missing = [k for k in REQUIRED_FOR_TARGETS + ["meals_per_day", "diet", "budget_tnd_per_week"] if m.get(k) in (None, "")]
        return {"member_id": member_id, "today": TODAY, "profile": m, "unknown_fields": missing}

    @mcp.tool()
    def save_member_profile(member_id: str, age: int | None = None, sex: str | None = None,
                            height_cm: float | None = None, weight_kg: float | None = None, goal: str | None = None,
                            level: str | None = None, days_per_week: int | None = None,
                            session_minutes: int | None = None, training_time: str | None = None,
                            injuries: list[str] | None = None, medical: list[str] | None = None,
                            pregnant: bool | None = None, allergies: list[str] | None = None, diet: str | None = None,
                            budget_tnd_per_week: float | None = None, meals_per_day: int | None = None) -> dict[str, Any]:
        """Save what the member told you. Only pass the fields you want to change.
        sex: female/male. goal: lose_fat, build_muscle or maintain. level: beginner, intermediate or advanced.
        For likes and dislikes use update_food_preferences."""
        args = dict(locals())
        updates = {k: v for k, v in args.items() if k in PROFILE_FIELDS and v is not None}
        m = member(member_id)
        if "goal" in updates and updates["goal"] not in GOALS:
            return {"ok": False, "error": f"goal must be one of {sorted(GOALS)}"}
        m.update(updates)
        put_member(member_id, m)
        return {"ok": True, "saved": sorted(updates), "profile": m}

    @mcp.tool()
    def update_food_preferences(member_id: str, add_dislikes: list[str] | None = None,
                                add_likes: list[str] | None = None) -> dict[str, Any]:
        """Remember foods/ingredients the member dislikes (e.g. ["tuna"]) or likes. Saved permanently in the profile."""
        m = member(member_id)
        for key, new in (("dislikes", add_dislikes), ("likes", add_likes)):
            for x in new or []:
                x = x.strip().lower()
                if x and x not in m[key]:
                    m[key].append(x)
        put_member(member_id, m)
        return {"ok": True, "likes": m["likes"], "dislikes": m["dislikes"]}

    # ------------------------------------------------------------------ food + nutrition
    @mcp.tool()
    def search_foods(query: str = "") -> dict[str, Any]:
        """Search the gym's food table (local Tunisian foods). Values are per portion: kcal, protein, carbs, fat,
        price in TND, and 'contains' (ingredients, e.g. tuna, fish, milk). Empty query returns everything."""
        q = query.lower().strip()
        hits = [f for f in db.load("foods")["foods"]
                if not q or q in f["id"] or q in f["name"].lower() or any(q in c for c in f["contains"])]
        return {"foods": hits}

    @mcp.tool()
    def calc_nutrition_targets(member_id: str, protein_g_per_kg: float, calorie_adjustment_pct: float,
                               fat_pct_of_kcal: float, water_ml_per_kg: float) -> dict[str, Any]:
        """Exact daily targets from the saved profile (Mifflin-St Jeor resting energy x activity factor from
        training days, then calorie_adjustment_pct, e.g. -15 for fat loss or +10 for muscle gain).
        Adds 500 ml water per training hour. Enforces the gym's minimum calories. Saves the targets in the profile."""
        m = member(member_id)
        missing = [k for k in REQUIRED_FOR_TARGETS if m.get(k) in (None, "")]
        if missing:
            return {"ok": False, "error": "Profile incomplete", "missing": missing}
        if m["age"] < 18 or m.get("pregnant") or m.get("medical"):
            return {"ok": False, "referral": True,
                    "error": "No automatic plan: under 18, pregnant or medical condition. Refer to the gym dietitian or a doctor."}
        w, h, a = float(m["weight_kg"]), float(m["height_cm"]), float(m["age"])
        bmr = 10 * w + 6.25 * h - 5 * a + (5 if m["sex"] == "male" else -161)
        d = int(m["days_per_week"])
        factor = 1.2 if d <= 1 else 1.375 if d <= 3 else 1.55 if d <= 5 else 1.725
        tdee = bmr * factor
        kcal = tdee * (1 + calorie_adjustment_pct / 100)
        floor = MIN_KCAL.get(m["sex"], 1500)
        floored = kcal < floor
        kcal = max(kcal, floor)
        protein = protein_g_per_kg * w
        fat = kcal * fat_pct_of_kcal / 100 / 9
        carbs = max(0.0, (kcal - protein * 4 - fat * 9) / 4)
        water = (water_ml_per_kg * w + 500 * float(m["session_minutes"]) / 60) / 1000
        targets = {"kcal": round(kcal), "protein_g": round(protein), "carbs_g": round(carbs), "fat_g": round(fat),
                   "water_l": round(water, 1),
                   "inputs": {"bmr": round(bmr), "activity_factor": factor, "tdee": round(tdee),
                              "protein_g_per_kg": protein_g_per_kg, "calorie_adjustment_pct": calorie_adjustment_pct,
                              "fat_pct_of_kcal": fat_pct_of_kcal, "water_ml_per_kg": water_ml_per_kg},
                   "raised_to_minimum": floored}
        m["targets"] = targets
        put_member(member_id, m)
        return {"ok": True, "targets": targets}

    @mcp.tool()
    def log_food(member_id: str, items: list[FoodItem], meal: str = "") -> dict[str, Any]:
        """Log what the member ate today. items: [{"food_id": "egg", "servings": 2}, ...] using ids from search_foods.
        For a food not in the table give {"custom_name": ..., "kcal": ..., "protein_g": ..., "carbs_g": ..., "fat_g": ...};
        it is stored as an estimate."""
        member(member_id)
        resolved, problems = resolve_items(items, allow_custom=True)
        if problems:
            return {"ok": False, "error": "; ".join(problems)}
        logs = db.load("logs") or {}
        day = logs.setdefault(member_id, {}).setdefault(TODAY, [])
        day.append({"meal": meal, "items": resolved})
        db.save("logs", logs)
        return {"ok": True, "logged": resolved, "meal_totals": totals(resolved)}

    @mcp.tool()
    def get_day_summary(member_id: str) -> dict[str, Any]:
        """Today's targets, what was eaten so far, and what remains (kcal, protein, carbs, fat)."""
        m = member(member_id)
        if not m.get("targets"):
            return {"ok": False, "error": "No targets saved: call calc_nutrition_targets first."}
        meals = (db.load("logs") or {}).get(member_id, {}).get(TODAY, [])
        eaten = totals([it for meal in meals for it in meal["items"]])
        t = m["targets"]
        remaining = {k: round(t[k] - eaten[k], 1) for k in ("kcal", "protein_g", "carbs_g", "fat_g")}
        return {"ok": True, "date": TODAY, "targets": {k: t[k] for k in ("kcal", "protein_g", "carbs_g", "fat_g", "water_l")},
                "eaten": eaten, "remaining": remaining, "meals_logged": meals,
                "estimates_used": any(it["estimate"] for meal in meals for it in meal["items"])}

    # ------------------------------------------------------------------ saving plans
    @mcp.tool()
    def save_workout_plan(member_id: str, title: str, sessions: list[Session], notes: str = "") -> dict[str, Any]:
        """Save a workout plan. sessions: [{"day": "Monday", "focus": "full body",
        "exercises": [{"equipment_id": "chest_press", "sets": 3, "reps": "10-12", "note": ""}]}]."""
        member(member_id)
        eq = {e["id"] for e in db.load("equipment")["equipment"]}
        unknown = sorted({x.get("equipment_id") for s in sessions for x in s.get("exercises", [])} - eq)
        if unknown:
            return {"ok": False, "error": f"Unknown equipment ids (not in this gym): {unknown}"}
        plans = db.load("plans") or {}
        plans.setdefault(member_id, []).append({"type": "workout", "title": title, "sessions": sessions, "notes": notes})
        db.save("plans", plans)
        return {"ok": True, "saved_sessions": len(sessions)}

    @mcp.tool()
    def save_meal_plan(member_id: str, kind: str, meals: list[Meal], days_covered: int = 1,
                       shopping_list: list[str] | None = None, notes: str = "") -> dict[str, Any]:
        """Save a meal plan. kind: 'weekly_prep' (one prepared day repeated for days_covered days) or 'rest_of_day'.
        meals: [{"name": "Lunch", "time": "13:00", "items": [{"food_id": "chicken_breast", "servings": 1}]}].
        Returns the plan's per-day totals computed from the food table."""
        member(member_id)
        if kind not in {"weekly_prep", "rest_of_day"}:
            return {"ok": False, "error": "kind must be weekly_prep or rest_of_day"}
        all_items, problems, out_meals = [], [], []
        for meal in meals:
            r, p = resolve_items(meal.get("items", []), allow_custom=False)
            problems += p
            all_items += r
            out_meals.append({**meal, "resolved": r})
        if problems:
            return {"ok": False, "error": "; ".join(problems)}
        plans = db.load("plans") or {}
        plans.setdefault(member_id, []).append({"type": kind, "meals": out_meals, "days_covered": days_covered,
                                                "shopping_list": shopping_list or [], "notes": notes,
                                                "per_day_totals": totals(all_items)})
        db.save("plans", plans)
        return {"ok": True, "per_day_totals": totals(all_items)}

    return mcp


def main() -> None:
    create_server().run()  # stdio


if __name__ == "__main__":
    main()
