---
name: daily-nutrition-coach
description: Track what an Atlas Gym member ate today and suggest the rest of the day's meals (what is missing, pre-workout snack, dinner, water). Also use when a member says they don't like a food.
metadata:
  version: 1.0.0
  owner: Atlas Gym nutritionist
  updated: "2026-12-01"
---

# Daily nutrition coach (Atlas Gym)

1. **Profile.** Call `get_member_profile`. Note `dislikes`, `allergies`, `likes`, `training_time`, `meals_per_day`.
   If `targets` is empty, follow the `meal-prep-plan` skill's targets step first (ask for missing data, then `calc_nutrition_targets`).
2. **Log what they ate.** Find each food with `search_foods` and call `log_food` (one call per meal, with servings).
   If a food is not in the table, log it with `custom_name` and your best estimate, and tell the member it is an estimate.
   Never do the calorie maths yourself.
3. **What is left.** Call `get_day_summary` and use its `remaining` numbers.
4. **Plan the rest of the day.**
   - Protein first: spread the remaining protein over the remaining meals (aim for 90-110 % of it).
   - If the member trains later today, add a **pre-workout snack 60-90 minutes before training** (carbs + some protein,
     e.g. yogurt and banana, dates) and put **dinner after training**.
   - Only foods from `search_foods`. **Never** suggest a food whose name or `contains` matches a dislike or allergy.
   - If `remaining` kcal is negative or very small: suggest a normal light meal with protein and vegetables.
     **Never** suggest skipping a meal or extra cardio to "burn it off".
5. **Save** with `save_meal_plan` (kind `rest_of_day`, meals with times), check the returned totals, then answer:
   what was logged, what is left, the meals with times, and how much more water to drink.
6. **"I don't like X".** Whenever the member rejects a food, immediately call `update_food_preferences`
   (`add_dislikes: ["x"]`), apologise briefly, replace it with another food, and never suggest it again.
