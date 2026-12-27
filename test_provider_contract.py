"""Offline Gemini transport contract. No live credentials or network calls."""

import asyncio
import json
import os
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from planner import plan_request, reconcile
from policies.intent import interpret


async def run():
    info = dict(profile={"city": "Pune"}, cart=SimpleNamespace(items=[]))
    events = []

    async def emit(event):
        events.append(event)

    factory = httpx.AsyncClient
    key = "test-only-placeholder"

    def fixture(request):
        body = json.loads(request.content)
        assert key not in request.content.decode()
        assert request.headers["x-goog-api-key"] == key
        function = body["tools"][0]["functionDeclarations"][0]
        assert function["name"] == "parse_meal_intent"
        assert "allergens" in function["parametersJsonSchema"]["properties"]
        return httpx.Response(
            200,
            json={
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4},
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "functionCall": {
                                        "name": "parse_meal_intent",
                                        "args": {
                                            "diet": "veg",
                                            "allergens": ["dairy"],
                                            "max_eta": 60,
                                            "dishes": ["idli", "dosa"],
                                            "quantities": [1, 2],
                                        },
                                    }
                                }
                            ]
                        }
                    }
                ],
            },
        )

    with patch.dict(os.environ, GEMINI_API_KEY=key):
        for handler in [fixture, lambda req: httpx.Response(503)]:
            transport = httpx.MockTransport(handler)
            with patch(
                "planner.httpx.AsyncClient", lambda **kw: factory(transport=transport, **kw)
            ):
                intent = interpret("one idli and two dosas within 20 minutes, no peanuts, Jain")
                plan = await plan_request(intent.text, info, emit)
                reconcile(intent, plan)
                assert intent.numeric.deadline() == 20 and intent.diet == "jain"
                assert "peanut" in intent.avoid
                if handler is fixture:
                    assert "dairy" in intent.avoid and plan.quantities == [1, 2]
                else:
                    assert events[-1]["fallback"]
    print("Offline planner transport, tightening and failure fallback passed")


if __name__ == "__main__":
    asyncio.run(run())
