"""Run Genie on every sample intent against a deploy and score it in code.

    python -m evals.run --base-url https://twiggy-genie-rosy.vercel.app

Runs the 40 sample intents and 5 Hinglish ones (evals/intents_hinglish.json).
For each intent: a fresh eval user with the intent's profile, the request through the headless
agent route, a "yes" to any preview (twice above Rs 2,000), and a nudge if Genie asks something
the intent doesn't expect (at most twice). Writes evals/results.json and evals/results.md.
"""

import argparse
import json
import statistics
import time
from pathlib import Path

import httpx

from evals.checks import judge

HERE = Path(__file__).resolve().parent
NUDGE = "Yes, go ahead with your pick and show me the preview."
MAX_NUDGES = 2
MAX_TURNS = 6


def talk(c: httpx.Client, token: str, message: str) -> list[dict]:
    """One turn; waits and retries when the model is unavailable (free tiers rate-limit)."""
    for attempt in range(3):
        try:
            r = c.post("/api/agent/chat", json={"message": message}, headers={"Authorization": f"Bearer {token}"})
            r.raise_for_status()
            events = r.json()["events"]
        except (httpx.HTTPError, ValueError) as exc:  # a turn that times out or fails counts as a failed turn
            return [{"type": "error", "message": f"request failed: {type(exc).__name__}"}]
        if not any(e["type"] == "error" and "model" in e.get("message", "") for e in events):
            return events
        time.sleep(20 * (attempt + 1))
    return events


def run_intent(c: httpx.Client, intent: dict) -> dict:
    profile = intent["profile"]
    body = {"diet": profile["diet"], "allergens": profile.get("allergens", []), "city": profile["city"]}
    if profile.get("budget"):
        body["budget"] = profile["budget"]
    token = c.post("/api/eval/token", json=body).json()["token"]

    started = time.monotonic()
    turns = [talk(c, token, intent["text"])]
    nudges = 0
    while len(turns) < MAX_TURNS:
        last = turns[-1]
        kinds = {e["type"] for e in last}
        if "order" in kinds or "error" in kinds:
            break
        if "preview" in kinds or "high_value" in kinds:
            turns.append(talk(c, token, "yes"))
            continue
        if intent["expect"].get("asks_clarifying_question") and len(turns) == 1:
            break  # the question itself is the outcome
        said = "".join(e.get("text", "") for e in last if e["type"] == "text")
        if "?" in said and nudges < MAX_NUDGES:
            turns.append(talk(c, token, NUDGE))
            nudges += 1
            continue
        break
    seconds = time.monotonic() - started

    result = judge(intent, turns)
    trace = []
    for n, events in enumerate(turns):
        for e in events:
            if e["type"] == "tool":
                out = e.get("output") or {}
                brief = {k: out[k] for k in ("count", "error", "decision", "total", "hint", "status") if k in out}
                trace.append(f"t{n} {e['name']} {json.dumps(e.get('input'))[:150]} -> {json.dumps(brief)[:150]}")
            elif e["type"] in ("preview", "high_value", "order", "error"):
                trace.append(f"t{n} [{e['type']}]")
    done = [e for t in turns for e in t if e["type"] == "done"]
    return {
        "id": intent["id"], "text": intent["text"], "profile": profile, "expect": intent["expect"],
        "passed": result["passed"], "checks": result["checks"], "violations": result["violations"],
        "tool_calls": result["tool_calls"], "seconds": round(seconds, 1), "turns": len(turns),
        "models": sorted({e.get("model") for e in done if e.get("model")}),
        "prompt_tokens": sum(e.get("prompt_tokens", 0) for e in done),
        "completion_tokens": sum(e.get("completion_tokens", 0) for e in done),
        "order_total": (result["order"] or {}).get("total"), "errors": result["errors"],
        "reply": result["all_text"][:400], "trace": trace,
    }


def table(results: list[dict]) -> str:
    n = len(results)
    seconds = sorted(r["seconds"] for r in results)
    p95 = seconds[min(n - 1, round(0.95 * (n - 1)))]
    tokens = sum(r["prompt_tokens"] + r["completion_tokens"] for r in results)
    models = sorted({m for r in results for m in r["models"]})
    lines = [
        "| Metric | Result |", "|---|---|",
        f"| Task success | {sum(r['passed'] for r in results)} / {n} ({100 * sum(r['passed'] for r in results) / n:.0f}%) |",
        f"| Constraint violations | {sum(len(r['violations']) for r in results)} |",
        f"| Average tool calls | {statistics.mean(r['tool_calls'] for r in results):.1f} |",
        f"| Latency, median / p95 | {statistics.median(seconds):.1f} s / {p95:.1f} s |",
        f"| Cost | Rs 0 (free tiers); {tokens / n:,.0f} tokens per intent on average |",
        f"| Models | {', '.join(models) or 'none'} |",
        "", "| # | Request | Result | Failed checks | Tools | Seconds |", "|---|---|---|---|---|---|",
    ]
    for r in results:
        failed = [k for k, ok in r["checks"].items() if not ok] + r["violations"] + r["errors"]
        lines.append(f"| {r['id']} | {r['text']} | {'pass' if r['passed'] else 'fail'} | "
                     f"{', '.join(failed) or ''} | {r['tool_calls']} | {r['seconds']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="https://twiggy-genie-rosy.vercel.app")
    parser.add_argument("--intents", default=str(HERE.parent / "data" / "intents.json"))
    parser.add_argument("--only", default="", help="comma-separated intent ids")
    parser.add_argument("--no-hinglish", action="store_true", help="skip the 5 Hinglish intents (ids 101-105)")
    parser.add_argument("--pause", type=float, default=5, help="seconds between intents, for free-tier rate limits")
    parser.add_argument("--out", default=str(HERE / "results.json"))
    args = parser.parse_args()

    intents = json.loads(Path(args.intents).read_text())
    if not args.no_hinglish:
        intents += json.loads((HERE / "intents_hinglish.json").read_text())
    if args.only:
        wanted = {int(x) for x in args.only.split(",")}
        intents = [i for i in intents if i["id"] in wanted]

    results = []
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=300) as c:
        for n, intent in enumerate(intents):
            if n:
                time.sleep(args.pause)
            r = run_intent(c, intent)
            results.append(r)
            print(f"{r['id']:>3} {'PASS' if r['passed'] else 'FAIL'} {r['seconds']:>6}s "
                  f"{r['tool_calls']:>2} tools  {intent['text'][:50]}  {r['checks']} {r['violations']}", flush=True)
            if not r["passed"]:
                for line in r["trace"]:
                    print("      " + line)
                print(f"      models {r['models']} errors {r['errors']}")
                print(f"      reply {r['reply'][:300]!r}", flush=True)

    Path(args.out).write_text(json.dumps(results, indent=2))
    md = table(results)
    Path(args.out).with_suffix(".md").write_text(md)
    print("\n" + md)


if __name__ == "__main__":
    main()
