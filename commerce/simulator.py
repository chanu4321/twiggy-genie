"""Order status worked out from the clock, so no background job is needed on serverless.

PLACED at 0, ACCEPTED at 1 minute, PREPARING at 2, OUT_FOR_DELIVERY when prep is done,
DELIVERED at the ETA. SIM_SPEED speeds the clock up for demos and evals. A cancel overrides it.
"""

import os
from datetime import datetime, timedelta, timezone

STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE = {"PLACED", "ACCEPTED", "PREPARING"}


def sim_speed() -> float:
    try:
        return max(float(os.environ.get("SIM_SPEED", "1")), 0.01)
    except ValueError:
        return 1.0


def milestones(prep_min: int, eta_min: int) -> list[tuple[str, float]]:
    """(status, minutes after placing) for each step, always in order."""
    out_at = max(prep_min, 3)
    delivered_at = max(eta_min, out_at + 1)
    return [("PLACED", 0), ("ACCEPTED", 1), ("PREPARING", 2), ("OUT_FOR_DELIVERY", out_at), ("DELIVERED", delivered_at)]


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def order_status(placed_at: datetime, prep_min: int, eta_min: int, cancelled_at: datetime | None,
                 now: datetime | None = None, speed: float | None = None) -> dict:
    """Current status, the timeline so far, and minutes left until delivery."""
    now = _aware(now or datetime.now(timezone.utc))
    placed_at = _aware(placed_at)
    speed = speed or sim_speed()

    def at(minutes: float) -> datetime:
        return placed_at + timedelta(minutes=minutes / speed)

    steps = milestones(prep_min, eta_min)
    limit = _aware(cancelled_at) if cancelled_at else now
    timeline = [{"status": s, "at": at(m).isoformat()} for s, m in steps if at(m) <= limit]
    status = timeline[-1]["status"] if timeline else "PLACED"
    if cancelled_at:
        timeline.append({"status": "CANCELLED", "at": _aware(cancelled_at).isoformat()})
        status = "CANCELLED"

    delivered_at = at(steps[-1][1])
    minutes_left = 0 if status in ("DELIVERED", "CANCELLED") else max(0, round((delivered_at - now).total_seconds() / 60))
    return {
        "status": status,
        "timeline": timeline,
        "eta_minutes_left": minutes_left,
        "expected_delivery_at": delivered_at.isoformat(),
    }
