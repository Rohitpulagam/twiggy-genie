"""Fresh profiles and persisted state checks for chat regressions."""

from test_atomic_cart import client, chat
from test_mcp import issue, session
import asyncio


async def saved():
    for alias in ["moong phali", "moong-phali", "मूंगफली", "mung fali"]:
        async with session(issue(allergens=[alias])) as call:
            await call("add_to_cart", True, dish_id="D0015")
            assert not (await call("view_cart"))["items"]


if __name__ == "__main__":
    asyncio.run(saved())
    with client() as h:
        _, before = chat(h, "order dosa")
        assert before
        for text in [
            "don't add dosa",
            "do not add dosa",
            "Never add paneer",
            "don't remove the dosa",
            "please do not order anything",
            "dosa add mat karo",
            "don't change my cart",
        ]:
            a, rows = chat(h, text)
            assert rows == before and not a.get("confirmation_id"), text
    for term in ["casein", "lactose", "whey", "tahini"]:
        with client() as h:
            a, rows = chat(h, "order paneer without " + term)
            assert not rows and a["kind"] == "clarify" and not a.get("choices")
            _, rows = chat(h, "the first one")
            assert not rows
    for term in ["moong phali", "moong-phali", "mung fali", "मूंगफली"]:
        with client() as h:
            for text in ["order lemon rice without " + term, "the first one"]:
                a, rows = chat(h, text)
                assert all("peanut" not in i["allergens"] for i in rows + a.get("choices", []))
                assert "peanut" in h.get("/api/me").json()["restrictions"]["avoid"]
    for text in [
        "dosa, idli, lassi",
        "lassi, dosa, idli",
        "dosa, lassi, idli",
        "dosa and idli and lassi",
        "dosa + idli + lassi",
    ]:
        with client() as h:
            a, rows = chat(h, "order " + text)
            assert not rows and not a.get("confirmation_id"), text
    with client() as h:
        a, rows = chat(h, "order dosa or idli under 400")
        assert not rows and len(a["choices"]) == 2
        for word, i in zip(["dosa", "idli"], a["choices"]):
            assert word in i["name"].lower() and i["total"] < 400
        a, rows = chat(h, "the second one")
        assert len(rows) == 1 and "idli" in rows[0]["name"].lower()
    with client() as h:
        a, rows = chat(h, "order dosa only if it costs under ₹100")
        assert not rows
    print("Chat safety checks passed")
