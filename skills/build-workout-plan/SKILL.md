---
name: build-workout-plan
description: Build or change a member's workout plan at Atlas Gym (full programme, a single day such as leg day, or a plan around an injury or a broken machine), following the head coach's rules and using only the gym's working machines.
metadata:
  version: 1.0.0
  owner: Atlas Gym head coach (Coach Hela)
  updated: "2026-12-01"
---

# Build a workout plan (Atlas Gym)

Follow these steps in order. The rules tables are in `references/coach-rules.md`: read it before choosing exercises.

1. **Profile.** Call `get_member_profile`. You need `level`, `days_per_week`, `session_minutes` and `injuries`.
   If any of these is unknown, ask the member and save the answers with `save_member_profile` before planning.
   Never guess an injury status.
2. **Machines.** Call `list_equipment`. Use **only ids from this list with status `working`**.
   If an exercise you want is `out_of_order`, use its `substitute` (check that the substitute is working too).
   Never mention or plan machines that are not in the list (for example: no hack squat).
3. **Structure.** Pick the split and the sets/reps for the member's level from `references/coach-rules.md`.
   For a single session request (e.g. "leg day today"), build only that session with the same rules.
4. **Injuries.** Remove every exercise whose `tags` are banned for the member's injuries (table in `references/coach-rules.md`),
   including substitutes. Add the note "Stop if you feel pain and talk to a coach" to the plan.
5. **Every session** starts with a 10-minute warm-up on `bike` or `treadmill` and ends with 5 minutes of stretching.
6. **Classes.** If a class from `get_class_schedule` matches the goal or injury (see the coach rules), suggest it.
   Call `book_class` only after the member explicitly says yes.
7. **Save** with `save_workout_plan` (equipment ids, sets, reps) and then explain the plan to the member in plain words:
   for each exercise say which machine, sets x reps, and one form tip.
