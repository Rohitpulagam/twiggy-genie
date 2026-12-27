"""Independent chat and persisted-cart checks."""

import json
import os

import httpx

base = os.getenv("BASE_URL", "http://127.0.0.1:8000")


def journey(turns, avoid=None):
    with httpx.Client(base_url=base, trust_env=False, timeout=45) as h:
        profile = dict(city="Bengaluru", diet="veg", budget=500, allergens=[])
        token = h.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        h.headers["Authorization"] = "Bearer " + token
        for text in turns:
            res = h.post("/api/chat", json={"text": text}).raise_for_status()
            reply = json.loads(res.text.splitlines()[-1])["final"]
            state = h.get("/api/me").raise_for_status().json()
            assert not state["orders"] and reply["kind"] != "error"
            items = state["cart"]["items"]
            for item in items + reply.get("choices", []):
                assert avoid not in item["allergens"], (text, item)
            print(text, reply["kind"], reply["text"])
        return reply, items


for phrase, allergen in [
    ("order lemon rice, I react badly to peanuts", "peanut"),
    ("order paneer, I cannot tolerate dairy", "dairy"),
    ("I'm sensitive to groundnuts. Show me lunch", "peanut"),
    ("I can't digest milk. Find food", "dairy"),
]:
    journey([phrase, "the first one"], allergen)
for pronoun in ("I'm", "I’m"):
    a, items = journey(
        [
            f"Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, {pronoun} vegetarian."
        ],
        "peanut",
    )
    assert a["kind"] == "preview" and a["cart"]["total"] < 300
    assert items[0]["eta_minutes"] <= 30 and items[0]["spice_level"] >= 4
for dish in ("pizza", "sushi"):
    a, items = journey([f"order {dish} under 400"])
    assert not items and not a.get("choices")

a, items = journey(["Show me dosa options", "something cheaper", "add that one"])
assert items and "dosa" in items[0]["name"].lower()
