"""Bonus features around Genie: Hinglish confirmations, and time-of-day and weather hints."""

from datetime import datetime

from genie.agent import NO, YES, system_prompt
from genie.context import describe, meal_time, parse_current

PROFILE = {"name": "Asha", "city": "Bengaluru", "diet": "veg", "allergens": [], "budget": None}


def test_hinglish_yes_and_no():
    for said in ["yes", "haan", "haan ji kar do", "theek hai, order kar do", "chalo", "ok please"]:
        assert YES.match(said), said
    for said in ["yes but make it two", "haan, paneer bhi add karo"]:
        assert not YES.match(said), said  # a yes with a change is not a yes to this preview
    for said in ["nahi", "rehne do", "ruko", "no thanks"]:
        assert NO.match(said), said


def test_meal_time():
    assert meal_time(datetime(2026, 12, 25, 8)) == "breakfast time"
    assert meal_time(datetime(2026, 12, 25, 13)) == "lunch time"
    assert meal_time(datetime(2026, 12, 25, 21)) == "dinner time"
    assert meal_time(datetime(2026, 12, 25, 2)) == "late night"


def test_weather_codes():
    assert parse_current({"temperature_2m": 21.4, "weather_code": 61}) == {"temp_c": 21.4, "raining": True}
    assert describe({"temp_c": 35, "raining": False}) == "35°C, hot"
    assert describe({"temp_c": 21, "raining": True}) == "21°C, raining"


def test_prompt_mentions_weather_and_hinglish():
    prompt = system_prompt(PROFILE, {}, None, None, {"temp_c": 21, "raining": True})
    assert "21°C, raining" in prompt and "Hinglish" in prompt
    assert "Bengaluru" in system_prompt(PROFILE, {}, None, None, None)
