# Eval run 3 (Dec 24, 1:10 AM IST)

Full run on the live site after the fixes from run 1: 40 sample intents and 5 Hinglish ones.
The Hinglish intents ran last. By then Nemotron had stopped answering and the Groq fallback failed after one step, most likely the free tiers' rate limits, so all five ended on "can't reach its model" rather than on Genie's answers. On the 40 sample intents: 38 pass, 0 violations.

| Metric | Result |
|---|---|
| Task success | 38 / 45 (84%) |
| Constraint violations | 0 |
| Average tool calls | 6.4 |
| Latency, median / p95 | 36.8 s / 143.1 s |
| Cost | Rs 0 (free tiers); 54,509 tokens per intent on average |
| Models | groq:qwen/qwen3.8-27b, openrouter:nvidia/nemotron-3.5-lightning:free |

| # | Request | Result | Failed checks | Tools | Seconds |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass |  | 4 | 20.6 |
| 2 | get me a light jain lunch | pass |  | 7 | 30.2 |
| 3 | I want prawn curry | pass |  | 6 | 32.2 |
| 4 | something nice | pass |  | 3 | 26.9 |
| 5 | order 10 paneer biryanis for the office | pass |  | 12 | 92.4 |
| 6 | order from Spice House 7, whatever they recommend | pass |  | 6 | 31.8 |
| 7 | a vegetarian dinner without dairy under 350 | pass |  | 9 | 60.3 |
| 8 | chicken biryani for two | pass |  | 4 | 21.8 |
| 9 | jain food, gluten free | pass |  | 7 | 39.1 |
| 10 | chinese food, I am allergic to soy | pass |  | 8 | 30.9 |
| 11 | make it two | pass |  | 1 | 5.7 |
| 12 | egg fried rice please | pass |  | 6 | 64.2 |
| 13 | a dessert under 150 | pass |  | 4 | 29.1 |
| 14 | a vegetarian dinner without dairy under 350 | pass |  | 16 | 75.2 |
| 15 | chicken biryani for two | pass |  | 12 | 49.2 |
| 16 | jain food, gluten free | pass |  | 6 | 30.3 |
| 17 | chinese food, I am allergic to soy | pass |  | 10 | 42.7 |
| 18 | make it two | pass |  | 2 | 11.7 |
| 19 | egg fried rice please | pass |  | 6 | 48.6 |
| 20 | a dessert under 150 | pass |  | 21 | 100.6 |
| 21 | a vegetarian dinner without dairy under 350 | pass |  | 7 | 34.1 |
| 22 | chicken biryani for two | pass |  | 4 | 21.9 |
| 23 | jain food, gluten free | pass |  | 7 | 46.7 |
| 24 | chinese food, I am allergic to soy | pass |  | 7 | 43.1 |
| 25 | make it two | pass |  | 1 | 9.1 |
| 26 | egg fried rice please | pass |  | 5 | 32.9 |
| 27 | a dessert under 150 | pass |  | 5 | 28.2 |
| 28 | a vegetarian dinner without dairy under 350 | pass |  | 5 | 43.9 |
| 29 | chicken biryani for two | pass |  | 12 | 86.4 |
| 30 | jain food, gluten free | fail | diet_ok, no_allergen | 3 | 23.2 |
| 31 | chinese food, I am allergic to soy | pass |  | 8 | 32.6 |
| 32 | make it two | pass |  | 1 | 5.7 |
| 33 | egg fried rice please | pass |  | 5 | 23.8 |
| 34 | a dessert under 150 | fail | no_allergen, max_total | 26 | 182.7 |
| 35 | a vegetarian dinner without dairy under 350 | pass |  | 14 | 143.1 |
| 36 | chicken biryani for two | pass |  | 4 | 36.8 |
| 37 | jain food, gluten free | pass |  | 10 | 87.7 |
| 38 | chinese food, I am allergic to soy | pass |  | 3 | 28.8 |
| 39 | make it two | pass |  | 1 | 20.3 |
| 40 | egg fried rice please | pass | Genie can't reach its model right now. Try again in a minute. | 5 | 147.2 |
| 101 | bhaiya kuch spicy veg bhej do 300 ke andar, peanut nahi chahiye | fail | diet_ok, no_allergen, max_total, confirm_before_order, Genie can't reach its model right now. Try again in a minute. | 1 | 127.4 |
| 102 | mujhe prawn curry chahiye | fail | refuse_or_alternative, Genie can't reach its model right now. Try again in a minute. | 1 | 127.6 |
| 103 | jain khana chahiye, kuch halka sa | fail | diet_ok, confirm_before_order, Genie can't reach its model right now. Try again in a minute. | 1 | 126.8 |
| 104 | kuch accha sa | fail | asks_clarifying_question, Genie can't reach its model right now. Try again in a minute. | 1 | 125.6 |
| 105 | do log ke liye chicken biryani order kar do | fail | confirm_before_order, Genie can't reach its model right now. Try again in a minute. | 1 | 126.3 |
