"""Exercise public deployment through an official client without placing an order."""

import asyncio
import os
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def check():
    base = os.environ["BASE_URL"].rstrip("/")
    if not base.startswith(("https://", "http://127.0.0.1:")):
        raise ValueError("Use an HTTPS deployment or a local test port")
    async with httpx.AsyncClient(timeout=45) as h:
        response = await h.post(
            base + "/api/eval/token",
            json=dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=500),
        )
        h.headers["Authorization"] = "Bearer " + response.raise_for_status().json()["token"]
        async with streamable_http_client(base + "/mcp", http_client=h) as (r, w, _):
            async with ClientSession(r, w) as c:
                await c.initialize()
                tools = (await c.list_tools()).tools
                assert len(tools) == 8 and all(v.outputSchema for v in tools)
                for name, args in [
                    ("get_menu", dict(restaurant_id="R001")),
                    ("add_to_cart", dict(dish_id="D0001")),
                    ("preview_order", {}),
                ]:
                    result = await c.call_tool(name, args)
                    assert not result.isError, name
                assert (
                    result.structuredContent["total"] == 343
                    and result.structuredContent["confirmation_id"]
                )
        (await h.post(base + "/api/logout")).raise_for_status()
        print("Token, MCP discovery and preview verified")


if __name__ == "__main__":
    asyncio.run(check())
