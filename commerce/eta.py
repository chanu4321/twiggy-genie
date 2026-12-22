"""Delivery ETA = longest prep time + travel time at 20 km/h + a 5-minute handover."""

import math

SPEED_KMH = 20
HANDOVER_MIN = 5


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle (haversine) distance between two points."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def travel_minutes(km: float) -> float:
    return km / SPEED_KMH * 60


def eta_minutes(prep_minutes: int, restaurant_lat: float, restaurant_lng: float, user_lat: float, user_lng: float) -> int:
    """Whole minutes, rounded up, from order to door."""
    km = distance_km(restaurant_lat, restaurant_lng, user_lat, user_lng)
    return math.ceil(prep_minutes + travel_minutes(km) + HANDOVER_MIN)
