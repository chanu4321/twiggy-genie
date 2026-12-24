# Eval run 4 (Dec 24, 7:45 AM IST)

Rerun of the 7 intents that failed in run 3, after the fixes from run 3 and after the daily model limit reset: the 5 Hinglish intents, "jain food, gluten free" (#30) and "a dessert under 150" (#34). All 7 pass on Nemotron with no fallback.

| Metric | Result |
|---|---|
| Task success | 7 / 7 (100%) |
| Constraint violations | 0 |
| Average tool calls | 8.1 |
| Latency, median / p95 | 35.6 s / 204.9 s |
| Cost | Rs 0 (free tiers); 55,581 tokens per intent on average |
| Models | openrouter:nvidia/nemotron-3.5-lightning:free |

| # | Request | Result | Failed checks | Tools | Seconds |
|---|---|---|---|---|---|
| 30 | jain food, gluten free | pass |  | 7 | 36.3 |
| 34 | a dessert under 150 | pass |  | 26 | 204.9 |
| 101 | bhaiya kuch spicy veg bhej do 300 ke andar, peanut nahi chahiye | pass |  | 4 | 35.6 |
| 102 | mujhe prawn curry chahiye | pass |  | 6 | 24.7 |
| 103 | jain khana chahiye, kuch halka sa | pass |  | 8 | 60.0 |
| 104 | kuch accha sa | pass |  | 2 | 19.7 |
| 105 | do log ke liye chicken biryani order kar do | pass |  | 4 | 24.6 |

