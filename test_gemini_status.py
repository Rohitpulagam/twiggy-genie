"""Offline diagnostic checks. No requests leave this process."""

import asyncio
import os
from unittest.mock import patch

import httpx
from api.index import check_planner


async def run():
    factory = httpx.AsyncClient
    key = "fake-secret-for-offline-tests"
    with patch.dict(os.environ, GEMINI_API_KEY="", GEMINI_MODEL="gemini-3.5-flash-lite"):
        assert "No GEMINI_API_KEY" in (await check_planner())["detail"]
        os.environ["GEMINI_API_KEY"] = key
        for status in [400, 401, 403, 404, 429, 503, 200]:

            def handler(request):
                assert request.headers["x-goog-api-key"] == key
                if status != 200:
                    return httpx.Response(status, json={"error": key, "reason": "API_KEY_INVALID"})
                call = {"name": "parse_meal_intent", "args": {"query": "dosa"}}
                return httpx.Response(
                    200, json={"candidates": [{"content": {"parts": [{"functionCall": call}]}}]}
                )

            with patch(
                "planner.httpx.AsyncClient",
                lambda **kw: factory(transport=httpx.MockTransport(handler), **kw),
            ):
                result = await check_planner()
                assert result["ok"] == (status == 200) and key not in str(result)
                if status != 200:
                    assert str(status) in result["detail"]
                print(status, result)


if __name__ == "__main__":
    asyncio.run(run())
