from fastapi.testclient import TestClient

from main import app


def test_signup_logs_in_and_shows_profile(make_user):
    c, email = make_user()
    r = c.get("/profile")
    assert r.status_code == 200
    assert email in r.text


def test_profile_needs_login():
    r = TestClient(app).get("/profile", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/login"


def test_api_me_needs_login():
    assert TestClient(app).get("/api/me").status_code == 401


def test_duplicate_email_is_refused(make_user):
    _, email = make_user()
    r = TestClient(app).post("/signup", data={"email": email, "password": "another-pass", "city": "Delhi"})
    assert r.status_code == 400


def test_short_password_is_refused():
    r = TestClient(app).post("/signup", data={"email": "short@example.com", "password": "abc", "city": "Delhi"})
    assert r.status_code == 400


def test_password_over_72_bytes_is_refused_not_a_crash():
    r = TestClient(app).post("/signup", data={"email": "long@example.com", "password": "a" * 73, "city": "Delhi"})
    assert r.status_code == 400
    assert "72" in r.text


def test_login_with_a_very_long_password_is_just_wrong(make_user):
    _, email = make_user()
    r = TestClient(app).post("/login", data={"email": email, "password": "a" * 100})
    assert r.status_code == 401


def test_login_with_wrong_password_fails(make_user):
    _, email = make_user()
    r = TestClient(app).post("/login", data={"email": email, "password": "wrong-password"})
    assert r.status_code == 401


def test_login_and_logout(make_user):
    _, email = make_user()
    c = TestClient(app)
    r = c.post("/login", data={"email": email, "password": "correct-horse"}, follow_redirects=False)
    assert r.status_code == 303
    assert c.get("/api/me").json()["email"] == email
    c.post("/logout")
    assert c.get("/api/me").status_code == 401


def test_session_cookie_is_httponly(make_user):
    c = TestClient(app)
    _, email = make_user()
    r = c.post("/login", data={"email": email, "password": "correct-horse"}, follow_redirects=False)
    assert "httponly" in r.headers["set-cookie"].lower()


def test_profile_update(make_user):
    c, _ = make_user()
    r = c.post(
        "/profile",
        data={
            "name": "Asha",
            "city": "Mumbai",
            "address": "12 Marine Drive",
            "diet": "eggetarian",
            "allergens": ["peanut", "shellfish"],
            "default_budget": "600",
        },
    )
    assert r.status_code == 200
    profile = c.get("/api/me").json()["profile"]
    assert profile["diet"] == "eggetarian"
    assert profile["allergens"] == ["peanut", "shellfish"]
    assert profile["city"] == "Mumbai"
    assert profile["default_budget"] == 600


def test_profile_rejects_bad_diet(make_user):
    c, _ = make_user()
    r = c.post("/profile", data={"city": "Delhi", "diet": "carnivore"})
    assert r.status_code == 400


def test_token_issue_and_revoke_stay_with_owner(make_user):
    alice, _ = make_user()
    bob, _ = make_user()
    r = alice.post("/profile/tokens", data={"label": "cursor"})
    assert "tg_" in r.text
    token_id = int(r.text.split("/profile/tokens/")[1].split("/revoke")[0])

    # Bob can't see or revoke Alice's token
    assert "cursor" not in bob.get("/profile").text
    bob.post(f"/profile/tokens/{token_id}/revoke")
    assert "cursor" in alice.get("/profile").text

    alice.post(f"/profile/tokens/{token_id}/revoke")
    assert "cursor" not in alice.get("/profile").text


def test_health_reports_seeded_database(client):
    body = client.get("/health").json()
    assert body["database"] == "ok"
    assert body["restaurants"] == 120
