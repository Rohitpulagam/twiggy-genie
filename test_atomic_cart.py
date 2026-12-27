"""Integration regressions. Run with an isolated local service."""

import asyncio
import json
import httpx
from test_mcp import issue, session, base
from policies.intent import interpret
from planner import Plan, reconcile


def client(**kw):
    return httpx.Client(
        base_url=base, timeout=45, headers={"Authorization": "Bearer " + issue(**kw)}
    )


def chat(h, text):
    data = h.post("/api/chat", json={"text": text}).raise_for_status()
    a = json.loads(data.text.splitlines()[-1])["final"]
    b = h.get("/api/me").raise_for_status().json()
    assert a["kind"] != "error" and not b["orders"] and "Error executing" not in a["text"]
    print(text, a["kind"], a["text"][:110], flush=True)
    return a, b["cart"]["items"]


async def atomic():
    async with session(issue(allergens=["peanut"])) as call:
        await call(
            "add_to_cart",
            True,
            dish_id="D0018",
            additional_items=[{"dish_id": "D0015", "quantity": 1}],
        )
        assert not (await call("view_cart"))["items"]
        await call(
            "add_to_cart",
            True,
            dish_id="D0018",
            additional_items=[{"dish_id": "D1815", "quantity": 1}],
        )
        assert not (await call("view_cart"))["items"]


if __name__ == "__main__":
    asyncio.run(atomic())
    v = interpret("order food under 300 within 20 minutes, no peanuts")
    reconcile(v, Plan(allergens=["milk"], max_eta=40, diet="jain"))
    assert set(v.avoid) == {"peanut", "dairy"} and v.diet == "jain" and v.numeric.eta == 20
    for w in [
        "peanuts are dangerous for me",
        "peanut causes anaphylaxis",
        "peanuts send me to hospital",
    ]:
        with client() as h:
            for t in ["order lemon rice, " + w, "the first one"]:
                a, rows = chat(h, t)
                assert all("peanut" not in i["allergens"] for i in rows + a.get("choices", []))
    with client() as h:
        a, rows = chat(h, "Order dosa without peanuts")
        a, rows = chat(h, "Swap it for something less spicy")
        assert rows and "rasmalai" not in rows[0]["name"].lower()
    for text in [
        "order paneer and dosa",
        "order paneer and jeera rice",
        "order 2 dosas and 3 idlis under 2000",
        "order a dosa and a lassi",
        "order food for two under 500",
        "order dosa and idli under ₹100",
    ]:
        with client() as h:
            a, rows = chat(h, text)
            if text == "order paneer and dosa" or "lassi" in text or "₹100" in text:
                assert not rows
            elif "for two" in text:
                assert rows and "rasmalai" not in rows[0]["name"].lower()
            else:
                assert len(rows) == 2 and a["kind"] == "preview"
                assert len({x["restaurant_id"] for x in rows}) == 1
                if "idlis" in text:
                    assert sorted(i["quantity"] for i in rows) == [2, 3]
    print("Atomic cart checks passed")
