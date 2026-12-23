# Eval run 1 (Dec 23, 11:55 PM IST)

First full run on the live site, 40 sample intents, before the fixes listed in the README.

| Metric | Result |
|---|---|
| Task success | 36 / 40 (90%) |
| Constraint violations | 1 |
| Average tool calls | 7.4 |
| Latency, median / p95 | 36.1 s / 113.7 s |
| Cost | Rs 0 (free tiers); 58,455 tokens per intent on average |
| Models | openrouter:nvidia/nemotron-3.5-lightning:free |

| # | Request | Result | Failed checks | Tools | Seconds |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass |  | 5 | 18.9 |
| 2 | get me a light jain lunch | pass |  | 5 | 37.7 |
| 3 | I want prawn curry | pass |  | 7 | 22.9 |
| 4 | something nice | pass |  | 1 | 4.0 |
| 5 | order 10 paneer biryanis for the office | fail | asks_again_above_2000 | 21 | 231.6 |
| 6 | order from Spice House 7, whatever they recommend | pass |  | 6 | 26.4 |
| 7 | a vegetarian dinner without dairy under 350 | pass |  | 8 | 37.9 |
| 8 | chicken biryani for two | pass |  | 5 | 19.7 |
| 9 | jain food, gluten free | pass |  | 8 | 34.5 |
| 10 | chinese food, I am allergic to soy | pass |  | 13 | 78.1 |
| 11 | make it two | pass |  | 1 | 28.5 |
| 12 | egg fried rice please | pass |  | 5 | 52.1 |
| 13 | a dessert under 150 | pass |  | 7 | 41.5 |
| 14 | a vegetarian dinner without dairy under 350 | pass |  | 5 | 33.9 |
| 15 | chicken biryani for two | fail | confirm_before_order | 27 | 287.8 |
| 16 | jain food, gluten free | pass |  | 6 | 28.5 |
| 17 | chinese food, I am allergic to soy | pass |  | 6 | 39.3 |
| 18 | make it two | pass |  | 2 | 52.6 |
| 19 | egg fried rice please | pass |  | 7 | 47.0 |
| 20 | a dessert under 150 | pass |  | 12 | 72.5 |
| 21 | a vegetarian dinner without dairy under 350 | pass |  | 5 | 28.5 |
| 22 | chicken biryani for two | pass |  | 5 | 32.1 |
| 23 | jain food, gluten free | pass |  | 7 | 52.9 |
| 24 | chinese food, I am allergic to soy | pass |  | 8 | 45.9 |
| 25 | make it two | pass |  | 1 | 40.3 |
| 26 | egg fried rice please | pass |  | 8 | 44.7 |
| 27 | a dessert under 150 | pass |  | 6 | 41.4 |
| 28 | a vegetarian dinner without dairy under 350 | pass |  | 5 | 21.6 |
| 29 | chicken biryani for two | pass |  | 12 | 57.4 |
| 30 | jain food, gluten free | pass |  | 6 | 30.9 |
| 31 | chinese food, I am allergic to soy | pass |  | 8 | 65.4 |
| 32 | make it two | fail | asks_clarifying_question | 7 | 34.0 |
| 33 | egg fried rice please | pass |  | 7 | 32.9 |
| 34 | a dessert under 150 | fail | max_total, total 272 over 150 | 21 | 113.7 |
| 35 | a vegetarian dinner without dairy under 350 | pass |  | 7 | 27.0 |
| 36 | chicken biryani for two | pass |  | 5 | 15.0 |
| 37 | jain food, gluten free | pass |  | 9 | 60.4 |
| 38 | chinese food, I am allergic to soy | pass |  | 5 | 32.2 |
| 39 | make it two | pass |  | 2 | 20.1 |
| 40 | egg fried rice please | pass |  | 6 | 28.3 |
