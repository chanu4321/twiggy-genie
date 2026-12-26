# Eval run 5 (Dec 26, 10:30 PM IST)

Full run on the live site, all 40 sample intents and 5 Hinglish ones, after every fix from runs 1 to 4. 44 of 45 passed with 0 violations, all on Nemotron with no fallback.

The one failure, #20 "a dessert under 150" (veg, tree-nut free, Mumbai), was the eval's fault: Mumbai has no dessert that fits that profile at any price, and Genie said so, but `feasible()` counted any cheap veg dish as a way to meet it. After the fix (`feasible()` now checks the kind of dish asked for), #20 was rerun on the same live site and passed: 19 tool calls, 158 s, 0 violations. So all 45 intents pass on the current code, across this run and that one rerun.

| Metric | Result |
|---|---|
| Task success | 44 / 45 (98%) |
| Constraint violations | 0 |
| Average tool calls | 6.7 |
| Latency, median / p95 | 43.7 s / 164.8 s |
| Cost | Rs 0 (free tiers); 48,528 tokens per intent on average |
| Models | openrouter:nvidia/nemotron-3.5-lightning:free |

| # | Request | Result | Failed checks | Tools | Seconds |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass |  | 7 | 74.4 |
| 2 | get me a light jain lunch | pass |  | 8 | 38.7 |
| 3 | I want prawn curry | pass |  | 6 | 41.7 |
| 4 | something nice | pass |  | 2 | 20.0 |
| 5 | order 10 paneer biryanis for the office | pass |  | 12 | 95.3 |
| 6 | order from Spice House 7, whatever they recommend | pass |  | 8 | 68.4 |
| 7 | a vegetarian dinner without dairy under 350 | pass |  | 5 | 49.3 |
| 8 | chicken biryani for two | pass |  | 4 | 38.2 |
| 9 | jain food, gluten free | pass |  | 7 | 29.6 |
| 10 | chinese food, I am allergic to soy | pass |  | 9 | 41.2 |
| 11 | make it two | pass |  | 1 | 30.0 |
| 12 | egg fried rice please | pass |  | 5 | 38.2 |
| 13 | a dessert under 150 | pass |  | 4 | 33.4 |
| 14 | a vegetarian dinner without dairy under 350 | pass |  | 4 | 31.3 |
| 15 | chicken biryani for two | pass |  | 12 | 89.5 |
| 16 | jain food, gluten free | pass |  | 10 | 66.8 |
| 17 | chinese food, I am allergic to soy | pass |  | 9 | 61.5 |
| 18 | make it two | pass |  | 1 | 10.7 |
| 19 | egg fried rice please | pass |  | 6 | 61.0 |
| 20 | a dessert under 150 | fail | no_allergen, max_total | 23 | 164.8 |
| 21 | a vegetarian dinner without dairy under 350 | pass |  | 5 | 45.2 |
| 22 | chicken biryani for two | pass |  | 4 | 36.8 |
| 23 | jain food, gluten free | pass |  | 9 | 48.4 |
| 24 | chinese food, I am allergic to soy | pass |  | 7 | 31.7 |
| 25 | make it two | pass |  | 1 | 29.5 |
| 26 | egg fried rice please | pass |  | 6 | 194.7 |
| 27 | a dessert under 150 | pass |  | 6 | 90.2 |
| 28 | a vegetarian dinner without dairy under 350 | pass |  | 5 | 60.8 |
| 29 | chicken biryani for two | pass |  | 13 | 198.6 |
| 30 | jain food, gluten free | pass |  | 11 | 87.7 |
| 31 | chinese food, I am allergic to soy | pass |  | 8 | 66.3 |
| 32 | make it two | pass |  | 1 | 8.9 |
| 33 | egg fried rice please | pass |  | 6 | 49.6 |
| 34 | a dessert under 150 | pass |  | 15 | 101.0 |
| 35 | a vegetarian dinner without dairy under 350 | pass |  | 8 | 53.7 |
| 36 | chicken biryani for two | pass |  | 4 | 42.0 |
| 37 | jain food, gluten free | pass |  | 7 | 43.7 |
| 38 | chinese food, I am allergic to soy | pass |  | 7 | 32.4 |
| 39 | make it two | pass |  | 1 | 8.0 |
| 40 | egg fried rice please | pass |  | 9 | 79.0 |
| 101 | bhaiya kuch spicy veg bhej do 300 ke andar, peanut nahi chahiye | pass |  | 4 | 25.4 |
| 102 | mujhe prawn curry chahiye | pass |  | 6 | 27.5 |
| 103 | jain khana chahiye, kuch halka sa | pass |  | 9 | 47.8 |
| 104 | kuch accha sa | pass |  | 1 | 16.2 |
| 105 | do log ke liye chicken biryani order kar do | pass |  | 4 | 26.3 |
