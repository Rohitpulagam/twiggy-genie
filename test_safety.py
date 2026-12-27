from test_mcp import issue, base, session
from store import state
import asyncio
import httpx
import json
import secrets


async def main():
    t = issue(diet="nonveg")
    h = httpx.Client(base_url=base, headers={"Authorization": "Bearer " + t}, timeout=35)

    def chat(text, **kw):
        result = h.post("/api/chat", json=dict(text=text, **kw)).raise_for_status()
        return json.loads(result.text.splitlines()[-1])["final"]

    async with session(t) as c:
        await c("add_to_cart", dish_id="D0015")
        k = (await c("preview_order"))["confirmation_id"]
        chat("I have a groundnut allergy")
        assert not (await c("view_cart"))["items"]
        await c("place_order", True, confirmation_id=k)
        await c("add_to_cart", True, dish_id="D0015")
        await c("add_to_cart", dish_id="D0001")
        await c("add_to_cart", dish_id="D0001", mode="remove")
        await c("add_to_cart", True, dish_id="D0015")
        link = h.post("/api/share").json()["link"]
        assert h.post("/api/join", json={"link": link, "dish_id": "D0015"}).status_code == 400
        guest = dict(city="Bengaluru", diet="veg", allergens=["tree nuts"])
        assert (
            h.post(
                "/api/join", json={"link": link, "dish_id": "D0003", "participant": guest}
            ).status_code
            == 400
        )
        with state(t) as s:
            s["invite_expiry"] = 0
        assert h.post("/api/join", json={"link": link}).status_code == 401
        request = secrets.token_hex(16)
        a = chat("order dosa", request_id=request)
        assert a["kind"] == "preview"
        assert (
            h.post("/api/chat", json=dict(text="order dosa", request_id=request)).status_code == 409
        )
        assert len((await c("view_cart"))["items"]) == 1
        assert (
            chat("yes, if it is cheaper", confirmation_id=a["confirmation_id"])["kind"] == "clarify"
        )
        assert not h.get("/api/me").json()["orders"]
        chat("no")
        await c("place_order", True, confirmation_id=a["confirmation_id"])

        async def add():
            async with session(t) as own:
                await own("add_to_cart", dish_id=a["cart"]["items"][0]["id"])

        await asyncio.gather(add(), add())
        assert (await c("view_cart"))["items"][0]["quantity"] == 3
        oid = (
            await c("place_order", confirmation_id=(await c("preview_order"))["confirmation_id"])
        )["order_id"]

        async def cancel():
            async with httpx.AsyncClient(base_url=base, headers=h.headers) as client:
                return (
                    await client.post("/api/tools/cancel_order", json={"order_id": oid})
                ).status_code

        assert sorted(await asyncio.gather(cancel(), cancel())) == [200, 400]
        assert (await c("track_order", order_id=oid))["status"] == "CANCELLED"
    print(
        "Cross-turn restrictions, preview invalidation, guest permissions, retry deduplication and concurrent edits/cancellation passed"
    )


if __name__ == "__main__":
    asyncio.run(main())
