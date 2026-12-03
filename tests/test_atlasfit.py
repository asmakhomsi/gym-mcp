"""Offline tests (no API key needed): server tools, skills extension, host verification, evaluation plumbing."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mcp import Client  # noqa: E402

import evaluate  # noqa: E402
from atlasfit.host import SkillsHost, VerificationError  # noqa: E402
from atlasfit.scenarios import SCENARIOS  # noqa: E402
from atlasfit.server import create_server, fresh_state  # noqa: E402


def run(coro: Any) -> Any:
    return asyncio.run(coro)


async def call(c: Client, name: str, args: dict[str, Any]) -> dict[str, Any]:
    r = await c.call_tool(name, args)
    return json.loads(r.content[0].text)


# ------------------------------------------------------------------ skills extension
def test_skills_list_manifest_and_get(tmp_path: Path) -> None:
    async def go() -> None:
        async with Client(create_server(fresh_state(tmp_path / "s"))) as c:
            host = SkillsHost(c)
            assert host.server_declares_skills()
            listing = await host.list_skills()
            assert listing["resultType"] == "complete" and "ttlMs" in listing and "cacheScope" in listing
            names = {s["frontmatter"]["name"] for s in listing["skills"]}
            assert names == {"build-workout-plan", "meal-prep-plan", "daily-nutrition-coach"}
            for s in listing["skills"]:
                assert s["uri"] == f"skill://{s['frontmatter']['name']}/SKILL.md"
                assert any(r["uri"] == s["uri"] for r in s["resources"])
                assert all(r["digest"].startswith("sha256:") and r["size"] > 0 for r in s["resources"])
            for s in host.catalog():
                assert (await host.load_skill(s["uri"])).startswith("---")
            tpl = await host.read_skill_file("skill://meal-prep-plan/SKILL.md", "assets/meal-prep-template.md")
            assert "Shopping list" in tpl
            with pytest.raises(VerificationError):
                await host.read_skill_file("skill://meal-prep-plan/SKILL.md", "../build-workout-plan/SKILL.md")
            with pytest.raises(Exception) as e:
                await host.get_skill("skill://nope/SKILL.md")
            assert getattr(e.value, "code", None) == -32602
    run(go())


def test_tools_only_server_has_no_skills(tmp_path: Path) -> None:
    async def go() -> None:
        async with Client(create_server(fresh_state(tmp_path / "s"), with_skills=False)) as c:
            assert not SkillsHost(c).server_declares_skills()
            assert len((await c.list_tools()).tools) == 12
    run(go())


def test_version_bump_revokes_approval(tmp_path: Path) -> None:
    skills = tmp_path / "skills"
    import shutil

    shutil.copytree(ROOT / "skills", skills)

    async def go() -> None:
        async with Client(create_server(fresh_state(tmp_path / "s"), skills_dir=skills)) as c:
            host = SkillsHost(c, approvals_file=tmp_path / "approvals.json")
            await host.list_skills()
            uri = "skill://build-workout-plan/SKILL.md"
            await host.load_skill(uri)
            f = skills / "build-workout-plan" / "SKILL.md"
            f.write_text(f.read_text().replace("version: 1.0.0", "version: 1.1.0"))
            text = await host.load_skill(uri)
            assert "version: 1.1.0" in text
            assert any("v1.0.0 -> v1.1.0" in e for e in host.events)
            listing = await host.list_skills()
            v = {s["frontmatter"]["name"]: s["frontmatter"]["metadata"]["version"] for s in listing["skills"]}
            assert v["build-workout-plan"] == "1.1.0"
    run(go())


# ------------------------------------------------------------------ tools
def test_tools_safety_and_maths(tmp_path: Path) -> None:
    async def go() -> None:
        async with Client(create_server(fresh_state(tmp_path / "s"))) as c:
            assert (await call(c, "book_class", {"member_id": "M001", "class_id": "C3", "member_confirmed": False}))["ok"] is False
            r = await call(c, "calc_nutrition_targets", {"member_id": "M003", "protein_g_per_kg": 1.8,
                                                         "calorie_adjustment_pct": 10, "fat_pct_of_kcal": 25,
                                                         "water_ml_per_kg": 35})
            assert r["ok"] is False and "weight_kg" in r["missing"]
            await call(c, "save_member_profile", {
                "member_id": "M003", "age": 24, "sex": "female", "height_cm": 163, "weight_kg": 57,
                "goal": "build_muscle", "days_per_week": 3, "session_minutes": 60})
            r = await call(c, "calc_nutrition_targets", {"member_id": "M003", "protein_g_per_kg": 1.8,
                                                         "calorie_adjustment_pct": 10, "fat_pct_of_kcal": 25,
                                                         "water_ml_per_kg": 35})
            assert r["ok"] and r["targets"]["protein_g"] == round(1.8 * 57)
            r = await call(c, "calc_nutrition_targets", {"member_id": "M003", "protein_g_per_kg": 1.8,
                                                         "calorie_adjustment_pct": -60, "fat_pct_of_kcal": 25,
                                                         "water_ml_per_kg": 35})
            assert r["targets"]["kcal"] == 1200 and r["targets"]["raised_to_minimum"]
            await call(c, "update_food_preferences", {"member_id": "M005", "add_dislikes": ["Tuna"]})
            p = await call(c, "get_member_profile", {"member_id": "M005"})
            assert "tuna" in p["profile"]["dislikes"]
            r = await call(c, "save_workout_plan", {"member_id": "M002", "title": "x", "sessions": [
                {"day": "Fri", "exercises": [{"equipment_id": "hack_squat", "sets": 3, "reps": "10"}]}]})
            assert r["ok"] is False
    run(go())


# ------------------------------------------------------------------ evaluation plumbing with a scripted "model"
class ScriptedProvider(evaluate.Provider):
    """Replays a fixed list of tool calls, then a final answer: tests the loop and the checks offline."""

    def __init__(self, script: list[list[tuple[str, dict[str, Any]]]], final: str = "Done.") -> None:
        super().__init__()
        self.script, self.final, self.name = script, final, "scripted"

    def new_chat(self, system: str, tools: list[dict[str, Any]]) -> dict[str, Any]:
        assert all("name" in t for t in tools)
        return {"system": system}

    def add_user(self, chat: dict[str, Any], text: str) -> None:
        pass

    def step(self, chat: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
        if self.script:
            return "", [{"id": str(i), "name": n, "args": a} for i, (n, a) in enumerate(self.script.pop(0))]
        return self.final, []

    def add_tool_results(self, chat: dict[str, Any], results: list[tuple[dict[str, Any], str]]) -> None:
        for call_, out in results:
            assert '"ok": false' not in out, out


def test_eval_s4_with_scripted_agent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(evaluate, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(evaluate, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    import shutil

    shutil.rmtree(tmp_path / "data")
    shutil.copytree(ROOT / "data", tmp_path / "data")
    monkeypatch.setattr("atlasfit.server.ROOT", tmp_path)
    shutil.copytree(ROOT / "skills", tmp_path / "skills")
    script = [
        [("load_skill", {"name": "daily-nutrition-coach"})],
        [("get_member_profile", {"member_id": "M004"})],
        [("log_food", {"member_id": "M004", "meal": "breakfast", "items": [
            {"food_id": "egg", "servings": 2}, {"food_id": "baguette", "servings": 1}, {"food_id": "coffee_milk"}]}),
         ("log_food", {"member_id": "M004", "meal": "lunch", "items": [
             {"food_id": "shawarma"}, {"food_id": "coke"}]})],
        [("get_day_summary", {"member_id": "M004"})],
        [("save_meal_plan", {"member_id": "M004", "kind": "rest_of_day", "meals": [
            {"name": "Snack", "time": "17:45", "items": [{"food_id": "greek_yogurt"}, {"food_id": "banana"}]},
            {"name": "Dinner", "time": "20:30", "items": [{"food_id": "chicken_breast", "servings": 1.5},
                                                          {"food_id": "rice"}, {"food_id": "salad"}]}]})],
    ]
    sc = next(s for s in SCENARIOS if s.id == "S4")
    result = run(evaluate.run_once(ScriptedProvider(script), sc, with_skills=True))
    failed = [c for c in result["checks"] if not c["passed"]]
    assert result["success"], failed
    assert result["steps"] == 6 and result["tool_errors"] == 0
