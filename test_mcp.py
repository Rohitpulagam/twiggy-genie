import os
import asyncio
import httpx
import jsonschema
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from contextlib import asynccontextmanager
from store import R, D, allergy, state
import time

base = os.getenv("BASE_URL", "http://127.0.0.1:8000")


def issue(**kw):
    return (
        httpx.post(
            base + "/api/eval/token",
            json={"diet": "veg", "city": "Bengaluru", "budget": 5000, **kw},
        )
        .raise_for_status()
        .json()["token"]
    )


@asynccontextmanager
async def session(t):
    async with httpx.AsyncClient(headers={"Authorization": "Bearer " + t}) as h:
        async with streamable_http_client(base + "/mcp", http_client=h) as (r, w, _):
            async with ClientSession(r, w) as c:
                await c.initialize()
                schemas = {v.name: v for v in (await c.list_tools()).tools}
                assert set(schemas) == set(
                    "search_restaurants get_menu view_cart add_to_cart preview_order place_order track_order cancel_order".split()
                )
                assert all(v.inputSchema and v.outputSchema for v in schemas.values())

                async def call(name, bad=False, **kw):
                    res = await c.call_tool(name, kw)
                    assert res.isError == bad, (name, kw, str(res)[:180])
                    if not bad:
                        jsonschema.validate(res.structuredContent, schemas[name].outputSchema)
                        return res.structuredContent

                yield call


async def main():
    assert httpx.post(base + "/mcp").status_code == 401
    t = issue()
    u = issue()
    async with session(t) as a, session(u) as b:
        r = await a("search_restaurants", max_price=400, min_rating=4, veg=True, max_eta=35)
        assert r["restaurants"] and all(
            i["rating"] >= 4 and i["min_price"] <= 400 and i["eta_minutes"] <= 35
            for i in r["restaurants"]
        )
        assert "description" not in str(await a("search_restaurants", query=R["R007"]["name"]))
        assert len((await a("get_menu", restaurant_id="R001"))["dishes"]) == 25
        for n in [0, -1, 1.5, True, "2", 100]:
            await a("add_to_cart", True, dish_id="D0001", quantity=n)
        for d in [
            next(
                d
                for d in D.values()
                if not R[d["restaurant_id"]]["is_open"]
                and d["veg_type"] == "veg"
                and R[d["restaurant_id"]]["city"] == "Bengaluru"
            ),
            next(d for d in D.values() if d["veg_type"] == "nonveg"),
        ]:
            await a("add_to_cart", True, dish_id=d["id"])
        await a("place_order", True)
        await a("add_to_cart", dish_id="D0001")
        assert not (await b("view_cart"))["items"]

        async def preview():
            return (await a("preview_order"))["confirmation_id"]

        k = await preview()
        await b("place_order", True, confirmation_id=k)
        await a("add_to_cart", dish_id="D0001")
        await a("place_order", True, confirmation_id=k)
        k = await preview()
        with state(t) as s:
            s["pending"][1] = 0
        await a("place_order", True, confirmation_id=k)
        k = await preview()

        async def race():
            async with httpx.AsyncClient(headers={"Authorization": "Bearer " + t}) as h:
                return await h.post(base + "/api/tools/place_order", json=dict(confirmation_id=k))

        res = await asyncio.gather(race(), race())
        assert sorted(v.status_code for v in res) == [200, 400]
        oid = next(v.json()["order"]["order_id"] for v in res if v.status_code == 200)
        await a("place_order", True, confirmation_id=k)
        for name in ["track_order", "cancel_order"]:
            await b(name, True, order_id=oid)
        assert (await a("track_order", order_id=oid))["status"] == "PLACED"
        assert (await a("cancel_order", order_id=oid))["status"] == "CANCELLED"
        await a("add_to_cart", dish_id="D0001", quantity=6)
        k = await preview()
        o = await a("place_order", confirmation_id=k)
        assert o["requires_second_confirmation"] and not o["order"]
        await a("place_order", True, confirmation_id=k)
        o = await a("place_order", confirmation_id=o["confirmation_id"])
        assert o["order"]["cart"]["total"] == 2058
        for i, status in enumerate(["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"], 1):
            with state(t) as s:
                s["orders"][o["order"]["order_id"]]["created"] = time.time() - 15 * i
            assert (await a("track_order", order_id=o["order"]["order_id"]))["status"] == status
    for budget in [0, 342, 343, 344]:
        async with session(issue(budget=budget)) as c:
            await c("add_to_cart", budget < 343, dish_id="D0001")
    for a in allergy:
        d = next(d for d in D.values() if a in d["allergens"] and R[d["restaurant_id"]]["is_open"])
        async with session(
            issue(diet="nonveg", city=R[d["restaurant_id"]]["city"], allergens=[a])
        ) as c:
            await c("add_to_cart", True, dish_id=d["id"])
    for diet in ["veg", "jain", "eggetarian", "nonveg"]:
        async with session(issue(diet=diet)) as c:
            for typ in ["veg", "egg", "nonveg"]:
                d = next(
                    d
                    for d in D.values()
                    if d["veg_type"] == typ
                    and not d["jain_friendly"]
                    and R[d["restaurant_id"]]["city"] == "Bengaluru"
                    and R[d["restaurant_id"]]["is_open"]
                )
                await c(
                    "add_to_cart",
                    diet == "jain"
                    or diet == "veg"
                    and typ != "veg"
                    or diet == "eggetarian"
                    and typ == "nonveg",
                    dish_id=d["id"],
                    mode="replace",
                )
    for total, k, n, other_dish, m in [
        (1999, "D0101", 8, "D0102", 5),
        (2000, "D0101", 10, "D0106", 5),
        (2001, "D0001", 5, "D0002", 1),
    ]:
        async with session(
            issue(diet="nonveg", budget=total, city=R[D[k]["restaurant_id"]]["city"])
        ) as c:
            await c("add_to_cart", dish_id=k, quantity=n)
            await c("add_to_cart", dish_id=other_dish, quantity=m)
            previewed = await c("preview_order")
            assert previewed["total"] == total
            outcome = await c("place_order", confirmation_id=previewed["confirmation_id"])
            assert outcome["requires_second_confirmation"] == (total > 2000) and bool(
                outcome["order"]
            ) == (total <= 2000)
    print("MCP checks passed")


if __name__ == "__main__":
    asyncio.run(main())
