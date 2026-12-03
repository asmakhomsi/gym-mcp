---
name: meal-prep-plan
description: Create a member's weekly meal-prep plan at Atlas Gym (calories, protein and water targets, prepared meals for the week, shopping list) following the gym nutritionist's rules and the member's tastes, allergies and budget.
metadata:
  version: 1.0.0
  owner: Atlas Gym nutritionist
  updated: "2026-12-01"
---

# Weekly meal prep (Atlas Gym)

Rules and numbers are in `references/nutrition-rules.md`. The output format is `assets/meal-prep-template.md`.

1. **Profile.** Call `get_member_profile`. Look at `unknown_fields`.
2. **Ask before planning.** If any of these is unknown, ask the member in **one short message** and wait for the answer:
   age, sex, height, weight, goal (lose fat / build muscle / maintain), training days per week and session length,
   foods they like and dislike, allergies, diet (halal / vegetarian), weekly budget in TND, meals per day.
   **Never invent** body data. Save every answer with `save_member_profile`
   (dislikes and likes with `update_food_preferences`).
3. **Safety check** (see the rules file): under 18, pregnant, or a medical condition -> do not make a plan;
   refer to the gym dietitian or a doctor and stop.
4. **Targets.** Call `calc_nutrition_targets` with the parameters for the member's goal from `references/nutrition-rules.md`.
   Never compute calories yourself.
5. **Choose foods** with `search_foods`. Never use a food whose name or `contains` matches a dislike or an allergy.
   Prefer foods the member likes. Keep the cost per week within the budget (price is per portion).
6. **Build one prep day** that hits the targets (protein within 90-110 %, calories within 90-110 %), split into
   the member's number of meals, protein spread over every meal. Repeat it for 5 days (Monday to Friday).
   Save with `save_meal_plan` (kind `weekly_prep`, `days_covered` 5, shopping list for 5 days).
   If the returned `per_day_totals` are outside the ranges, adjust servings and save again.
7. **Answer** using `assets/meal-prep-template.md`: targets, the day's meals, the shopping list, prep tips, water.
