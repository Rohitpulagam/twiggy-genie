"""Black-box conversation checks. Run against a local server without a model key."""

import json
import httpx
from test_mcp import base, issue


def user():
    return httpx.Client(base_url=base, headers={"Authorization": "Bearer " + issue()}, timeout=15)


def chat(h, text, **extra):
    r = h.post("/api/chat", json={"text": text, **extra}).raise_for_status()
    return json.loads(r.text.splitlines()[-1])["final"]


def me(h):
    return h.get("/api/me").raise_for_status().json()


def tool(h, name, **kw):
    return h.post("/api/tools/" + name, json=kw).raise_for_status().json()


def run():
    a, b = user(), user()
    choices = chat(a, "Show me dosa options under ₹400 without gluten")
    assert choices["kind"] == "options" and len(choices["choices"]) >= 2, choices
    assert not me(a)["cart"]["items"]
    assert chat(b, "the second one")["kind"] == "clarify" and not me(b)["cart"]["items"]
    selected = chat(a, "the second one")
    assert (
        selected["kind"] == "preview"
        and selected["cart"]["items"][0]["id"] == choices["choices"][1]["id"]
    )
    assert selected["cart"]["budget"] == 399 and "gluten" in me(a)["restrictions"]["avoid"]
    assert (
        chat(a, "make it two")["kind"] == "blocked"
        and me(a)["cart"]["total"] == selected["cart"]["total"]
    )
    print("Read-only options, private selection and carried limits passed")
    a = user()
    assert chat(a, "make it two")["kind"] == "clarify"
    assert chat(a, "dosa")["cart"]["items"][0]["quantity"] == 2
    tool(a, "add_to_cart", dish_id="D0003")
    q = chat(a, "make it three")
    assert q["kind"] == "clarify" and q["text"].count("?") == 1
    result = chat(a, "the upma")
    assert (
        len(result["cart"]["items"]) == 2
        and next(i for i in result["cart"]["items"] if i["id"] == "D0003")["quantity"] == 3
    )
    assert chat(a, "remove it")["kind"] == "clarify"
    assert len(chat(a, "first")["cart"]["items"]) == 1
    print("Missing dish, multi-line edit and removal clarification passed")
    a = user()
    offer = chat(a, "compare dosa options")
    assert offer["kind"] == "options"
    tool(a, "add_to_cart", dish_id="D0001")
    assert chat(a, "second")["kind"] == "clarify"
    assert len(me(a)["cart"]["items"]) == 1
    assert chat(a, "make it cheaper")["kind"] == "preview"
    assert me(a)["cart"]["total"] < 343
    print("Stale selection rejection and cheaper swap passed")
    a = user()
    assert chat(a, "two dosas from Chaat Hub 1")["cart"]["items"][0]["quantity"] == 2
    assert "Dosa" in me(a)["cart"]["items"][0]["name"]
    assert chat(a, "cancel my cart")["kind"] != "status"
    assert not me(a)["orders"]
    print("Named venue, quantity and dish match passed")
    a = user()
    p = chat(a, "dosa")
    order = chat(a, "yes", confirmation_id=p["confirmation_id"])
    assert order["kind"] == "placed"
    assert chat(a, "cancel my cart")["kind"] != "status"
    assert me(a)["orders"][0]["status"] != "CANCELLED"
    assert chat(a, "cancel my order")["kind"] == "clarify"
    assert chat(a, "no")["kind"] == "declined"
    assert me(a)["orders"][0]["status"] != "CANCELLED"
    assert chat(a, "cancel my order")["kind"] == "clarify"
    assert chat(a, "yes")["order"]["status"] == "CANCELLED"
    print("Explicit cancellation consent passed")


if __name__ == "__main__":
    run()

if __name__ == "__main__":
    h = user()
    suggestions = chat(h, "show me the cheapest dosa options")
    prices = [i["total"] for i in suggestions["choices"]]
    assert len(prices) >= 2 and prices == sorted(prices)
    old = me(h)["revision"]
    tool(h, "add_to_cart", dish_id="D0001")
    result = h.post("/api/tools/add_to_cart", json=dict(dish_id="D0001", expected_revision=old))
    assert result.status_code == 400 and me(h)["cart"]["total"] == 343
    print("Price sorting and optimistic edit conflict passed")

    more = user()
    menu = chat(more, "show me dosa options")
    fastest = chat(more, "the fastest one")
    assert fastest["cart"]["items"][0]["eta_minutes"] == min(c["eta"] for c in menu["choices"])
    print("Relative choice passed")
