import secrets
import httpx
from test_mcp import base

with httpx.Client(base_url=base) as h:
    credentials = dict(
        email=secrets.token_hex(12) + "@example.test",
        password=secrets.token_urlsafe(20),
    )
    profile = dict(city="Bengaluru", diet="veg", address="Test address", budget=500)
    original = (
        h.post("/api/signup", json=dict(**credentials, profile=profile))
        .raise_for_status()
        .json()["token"]
    )
    assert h.post("/api/signup", json=dict(**credentials, profile=profile)).status_code == 409

    def auth(t):
        return {"Authorization": "Bearer " + t}

    fresh = h.post("/api/login", json=credentials).raise_for_status().json()["token"]
    assert h.get("/api/me", headers=auth(original)).status_code == 401
    link = h.post("/api/share", headers=auth(fresh)).json()["link"]
    assert h.post("/api/logout", headers=auth(fresh)).is_success
    assert h.get("/api/me", headers=auth(fresh)).status_code == 401
    assert h.post("/api/join", json={"link": link}).status_code == 401
    for _ in range(6):
        assert (
            h.post(
                "/api/login",
                json={**credentials, "password": secrets.token_urlsafe(16)},
            ).status_code
            == 401
        )
    wait = h.post("/api/login", json=credentials)
    assert wait.status_code == 429 and 0 < int(wait.headers["Retry-After"]) <= 60
    assert h.post("/api/eval/token", json=profile).is_success
    print("Login throttling, duplication, session rotation and revocation passed")
