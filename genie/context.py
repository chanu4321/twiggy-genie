"""Time-of-day and weather hints for Genie's suggestions (a bonus feature).

Weather comes from Open-Meteo, which is free and needs no key. It is fetched for the city centre,
kept for 30 minutes, and simply left out when the service is slow or down: it only shapes a
suggestion, so it must never hold up an order.
"""

import os
import time
from datetime import datetime

import httpx

from cities import CITY_CENTRES

CACHE_SECONDS = 30 * 60
_cache: dict[str, tuple[float, dict | None]] = {}

# WMO weather codes, grouped the way a food suggestion cares about them.
RAIN = set(range(51, 68)) | set(range(80, 83)) | set(range(95, 100))


def meal_time(now: datetime) -> str:
    h = now.hour
    if 5 <= h < 11:
        return "breakfast time"
    if 11 <= h < 16:
        return "lunch time"
    if 16 <= h < 19:
        return "snack time"
    if 19 <= h < 23:
        return "dinner time"
    return "late night"


def describe(weather: dict) -> str:
    feel = "raining" if weather["raining"] else "hot" if weather["temp_c"] >= 32 else \
        "cold" if weather["temp_c"] <= 15 else "pleasant"
    return f"{weather['temp_c']:.0f}°C, {feel}"


def parse_current(current: dict) -> dict:
    """Open-Meteo's 'current' block to what Genie needs."""
    return {"temp_c": float(current["temperature_2m"]), "raining": int(current["weather_code"]) in RAIN}


async def weather(city: str) -> dict | None:
    """Current temperature and whether it's raining in the city, or None if unknown."""
    if os.environ.get("GENIE_WEATHER") == "off":  # tests, or if the service misbehaves
        return None
    hit = _cache.get(city)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    lat, lng = CITY_CENTRES.get(city, (None, None))
    result = None
    if lat is not None:
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                r = await client.get("https://api.open-meteo.com/v1/forecast", params={
                    "latitude": lat, "longitude": lng, "current": "temperature_2m,weather_code"})
                result = parse_current(r.json()["current"])
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            result = None
    _cache[city] = (time.monotonic(), result)
    return result
