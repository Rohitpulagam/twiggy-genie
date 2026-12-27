import httpx
import json
from test_mcp import base, issue
from store import R


def user(**kw):
    return httpx.Client(base_url=base, headers={"Authorization": "Bearer " + issue(**kw)})


def chat(text, **kw):
    events = [
        json.loads(line) for line in h.post("/api/chat", json=dict(text=text, **kw)).iter_lines()
    ]
    return events[-1]["final"]


h = user()
assert chat("yes")["kind"] == "clarify"
assert chat("something nice")["kind"] == "clarify"
assert chat("-2 dosa")["kind"] == "blocked"
assert chat("1.5 dosa")["kind"] == "blocked"
a = chat("ek spicy paneer bina peanut")
assert a["kind"] == "preview", a
b = chat("make it two")
assert b["cart"]["items"][0]["quantity"] == 2
assert chat("yes", confirmation_id=a["confirmation_id"])["kind"] == "blocked"
c = chat("swap the paneer for something less spicy")
assert (
    c["kind"] == "preview"
    and c["cart"]["items"][0]["spice_level"] < a["cart"]["items"][0]["spice_level"]
), c
assert "peanut" not in c["cart"]["items"][0]["allergens"]
assert chat("haan", confirmation_id=c["confirmation_id"])["kind"] == "placed"
assert chat("my usual")["cart"]["items"] == c["cart"]["items"]
h = user()
a = chat("dosa under 400")
assert a["kind"] == "preview"
assert chat("make it two")["kind"] == "blocked"
h = user()
a = chat("10 dosa")
assert a["kind"] == "preview" and a["cart"]["total"] > 2000
b = chat("yes", confirmation_id=a["confirmation_id"])
assert b["kind"] == "second" and not h.get("/api/me").json()["orders"]
assert chat("yes", confirmation_id=b["confirmation_id"])["kind"] == "placed"
h = user()
assert chat("order from " + R["R007"]["name"])["kind"] == "preview"
assert "IMPORTANT" not in str(h.get("/api/me").json())
h = user()
a = chat("two dosas under ₹800")
assert a["cart"]["items"][0]["quantity"] == 2
assert chat("no", confirmation_id=a["confirmation_id"])["kind"] == "declined"
assert chat("yes", confirmation_id=a["confirmation_id"])["kind"] == "blocked"
assert h.post("/mcp", headers={"Origin": "https://unrelated.example"}).status_code == 403
print("Chat regressions passed")
