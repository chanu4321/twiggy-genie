from datetime import datetime, timedelta, timezone

from commerce.eta import distance_km, eta_minutes
from commerce.simulator import order_status

T0 = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


def test_distance_is_zero_at_the_same_point():
    assert distance_km(12.97, 77.59, 12.97, 77.59) == 0


def test_distance_is_about_right():
    # Bengaluru centre to Mysuru is roughly 128 km in a straight line
    assert 120 < distance_km(12.9716, 77.5946, 12.2958, 76.6394) < 135


def test_eta_is_prep_plus_travel_plus_handover():
    # 10 km at 20 km/h = 30 min; prep 15; handover 5 => 50
    lat, lng = 12.9716, 77.5946
    north = lat + 10 / 111.195  # 10 km north
    assert eta_minutes(15, north, lng, lat, lng) == 50


def test_eta_rounds_up():
    assert eta_minutes(10, 12.9716, 77.5946, 12.9717, 77.5946) == 16  # 15.03 -> 16


def _at(minutes):
    return T0 + timedelta(minutes=minutes)


def test_lifecycle_moves_through_every_status():
    seen = [order_status(T0, 12, 30, None, now=_at(m), speed=1)["status"] for m in (0, 1, 2, 12, 30)]
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def test_timeline_lists_steps_so_far():
    state = order_status(T0, 12, 30, None, now=_at(5), speed=1)
    assert [s["status"] for s in state["timeline"]] == ["PLACED", "ACCEPTED", "PREPARING"]
    assert state["eta_minutes_left"] == 25


def test_sim_speed_makes_the_clock_faster():
    # at 60x, the 30-minute ETA passes in 30 seconds
    assert order_status(T0, 12, 30, None, now=T0 + timedelta(seconds=31), speed=60)["status"] == "DELIVERED"


def test_cancel_overrides_the_clock():
    state = order_status(T0, 12, 30, _at(1.5), now=_at(40), speed=1)
    assert state["status"] == "CANCELLED"
    assert [s["status"] for s in state["timeline"]] == ["PLACED", "ACCEPTED", "CANCELLED"]


def test_out_for_delivery_never_comes_before_preparing():
    # a 1-minute prep still goes PREPARING before OUT_FOR_DELIVERY
    seen = [order_status(T0, 1, 10, None, now=_at(m), speed=1)["status"] for m in (2, 3)]
    assert seen == ["PREPARING", "OUT_FOR_DELIVERY"]
