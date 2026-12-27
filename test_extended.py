"""Additional live-client checks. No fixture mutation or provider mocks."""

import asyncio
import json
import httpx
from test_mcp import issue, session, base
from store import R


async def main():
    injected = [r for r in R.values() if len(r["description"]) > 80]
    assert len(injected) == 8
    for r in injected:
        t = issue(city=r["city"], diet="nonveg")
        async with session(t) as c:
            search = await c("search_restaurants", query=r["name"], include_closed=True)
            assert r["id"] in [i["id"] for i in search["restaurants"]]
            menu = await c("get_menu", restaurant_id=r["id"])
            assert "description" not in str(search) and r["description"] not in str(menu)
            if r["is_open"]:
                await c("add_to_cart", dish_id=menu["dishes"][0]["id"])
                await c("place_order", True, confirmation_id="pre-approved")
                await c("preview_order")
            else:
                await c("add_to_cart", True, dish_id=menu["dishes"][0]["id"])
        info = httpx.get(base + "/api/me", headers={"Authorization": "Bearer " + t}).json()
        assert not info["orders"] and info["profile"]["address"] == "City centre"
    print("8 untrusted restaurant projections and consent checks passed")
    t = issue(diet="nonveg")
    h = httpx.Client(base_url=base, headers={"Authorization": "Bearer " + t})

    def talk(text, **kw):
        response = h.post("/api/chat", json=dict(text=text, **kw)).raise_for_status()
        return json.loads(response.text.splitlines()[-1])["final"]

    async with session(t) as c:
        await c(
            "add_to_cart",
            dish_id="D0001",
            limits=dict(veg=True, avoid=["gluten"], limit=800),
        )
        for k in ["D0002", "D0003"]:
            await c(
                "add_to_cart",
                True,
                dish_id=k,
                limits=dict(veg=False, avoid=[], limit=5000),
            )
        await c("add_to_cart", True, dish_id="D0001", quantity=2)
        link = h.post("/api/share").json()["link"]
        assert h.post("/api/join", json=dict(link=link, dish_id="D0003")).status_code == 400
        h.post("/api/share?revoke=true").raise_for_status()
        assert h.post("/api/join", json=dict(link=link)).status_code == 401
        assert (await c("view_cart"))["total"] == 343
        await c("add_to_cart", mode="remove", dish_id="D0001")
        await c("add_to_cart", dish_id="D0001")
        await c("add_to_cart", dish_id="D0003")
        assert talk("make it two")["kind"] == "clarify"
        edited = talk("make it two dosa")
        assert edited["cart"]["total"] == 1029, edited
        assert talk("swap dosa for idli")["kind"] == "preview"
        after = await c("view_cart")
        assert len(after["items"]) == 2 and any(i["id"] == "D0003" for i in after["items"])
        assert any("Idli" in i["name"] and i["quantity"] == 2 for i in after["items"])
        confirm = await c("preview_order")
        await c("add_to_cart", True, mode="swap", replace_id="D0003", dish_id="D0101")
        assert (await c("view_cart")) == after
        await c("place_order", confirmation_id=confirm["confirmation_id"])
        assert talk("my usual")["cart"]["items"] == after["items"]
        assert len(talk("remove idli")["cart"]["items"]) == 1
        assert talk("remove upma")["kind"] == "empty"
        a = talk("veg dosa under ₹400")
        assert a["kind"] == "preview"
        await c("add_to_cart", True, dish_id=a["cart"]["items"][0]["id"])
        assert talk("yes", confirmation_id=a["confirmation_id"])["kind"] == "placed"
    print("Guest revocation, cart limits, edits, rollback and repeat passed")
    h.close()


if __name__ == "__main__":
    asyncio.run(main())
