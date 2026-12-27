"""Compare the live MCP menus to an independent catalogue oracle across all cities."""

import asyncio
from test_mcp import session, issue
from oracle import permitted
from store import R, D, cities


async def verify():
    count = 0
    for city in cities:
        profile = dict(
            city=city,
            diet="eggetarian",
            budget=350,
            allergens=["peanut", "tree_nut", "dairy"],
        )
        async with session(issue(**profile)) as c:
            expected = set()
            for rid, r in R.items():
                if r["city"] != city:
                    continue
                dishes = (await c("get_menu", restaurant_id=rid))["dishes"]
                assert len(dishes) == 25 and len({d["id"] for d in dishes}) == 25
                for d in dishes:
                    source = D[d["id"]]
                    assert source["restaurant_id"] == rid and all(
                        d[k] == v for k, v in source.items()
                    )
                    valid = r["is_open"] and permitted(profile, source) and source["price"] <= 350
                    assert d["eligible"] == valid and d["eta_minutes"] >= d["prep_minutes"]
                    if (
                        valid
                        and d["spice_level"] >= 3
                        and d["eta_minutes"] <= 40
                        and "soy" not in d["allergens"]
                    ):
                        expected.add(d["id"])
                    count += 1
            result = await c(
                "search_restaurants", min_spice=3, max_eta=40, exclude_allergens=["soy"]
            )
            assert expected == {k for r in result["restaurants"] for k in r["match_ids"]}
    assert count == 3000
    print("All 120 live menus and 3000 returned dish records passed")


if __name__ == "__main__":
    asyncio.run(verify())
