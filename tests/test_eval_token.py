from sqlmodel import Session, select

from auth import hash_token
from database import get_engine
from models import ApiToken, Profile, User


def test_eval_token_creates_fresh_user_with_profile(client):
    r = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["Peanuts", "milk"], "city": "bangalore", "budget": 400},
    )
    assert r.status_code == 200
    token = r.json()["token"]
    assert token.startswith("tg_")

    with Session(get_engine()) as s:
        row = s.exec(select(ApiToken).where(ApiToken.token_hash == hash_token(token))).one()
        user = s.get(User, row.user_id)
        profile = s.get(Profile, user.id)
    assert user.is_eval
    assert profile.diet == "jain"
    assert profile.allergens == ["peanut", "dairy"]
    assert profile.city == "Bengaluru"
    assert profile.default_budget == 400


def test_each_call_makes_a_new_user(client):
    body = {"diet": "veg", "allergens": [], "city": "Delhi", "budget": 500}
    a = client.post("/api/eval/token", json=body).json()["token"]
    b = client.post("/api/eval/token", json=body).json()["token"]
    assert a != b
    with Session(get_engine()) as s:
        ua = s.exec(select(ApiToken).where(ApiToken.token_hash == hash_token(a))).one().user_id
        ub = s.exec(select(ApiToken).where(ApiToken.token_hash == hash_token(b))).one().user_id
    assert ua != ub


def test_token_is_stored_only_as_a_hash(client):
    token = client.post("/api/eval/token", json={"diet": "veg", "city": "Pune"}).json()["token"]
    with Session(get_engine()) as s:
        assert s.exec(select(ApiToken).where(ApiToken.token_hash == token)).first() is None


def test_bad_diet_is_400(client):
    r = client.post("/api/eval/token", json={"diet": "vegan", "allergens": [], "city": "Delhi"})
    assert r.status_code == 400


def test_unknown_city_is_400(client):
    r = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Atlantis"})
    assert r.status_code == 400
    assert r.json()["detail"]["error"] == "UNKNOWN_CITY"


def test_negative_budget_is_400(client):
    r = client.post("/api/eval/token", json={"diet": "veg", "city": "Delhi", "budget": -5})
    assert r.status_code == 400
