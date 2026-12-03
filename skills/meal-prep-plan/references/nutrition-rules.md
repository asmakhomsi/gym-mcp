# Atlas Gym nutrition rules (nutritionist)

These are the gym's house rules, based on common sports-nutrition guidance.

## Parameters for `calc_nutrition_targets`

| Goal | calorie_adjustment_pct | protein_g_per_kg | fat_pct_of_kcal | water_ml_per_kg |
|---|---|---|---|---|
| lose_fat | -15 (the tool never goes below the minimum) | 2.0 | 25 | 35 |
| build_muscle | +10 | 1.8 | 25 | 35 |
| maintain | 0 | 1.6 | 30 | 35 |

The tool adds 500 ml of water per training hour and never returns less than 1,500 kcal (men) or 1,200 kcal (women).

## Building meals

- Protein first: every meal has a protein source (eggs, chicken, beef, turkey, fish, yogurt, ricotta, lentils, chickpeas, whey).
- Carbs around training: more rice, oats, couscous, sweet potato or dates in the meal before and after training.
- Vegetables or salad at lunch and dinner.
- No sugary drinks in plans.

## Safety (always)

- Under 18, pregnant, or a medical condition (diabetes, kidney disease, eating disorder): no plan. Refer to the gym dietitian or a doctor.
- No extreme diets, no meal skipping, no "detox".
- If the member ate more than planned: suggest normal light meals. Never suggest skipping meals or extra cardio to "burn it off".
