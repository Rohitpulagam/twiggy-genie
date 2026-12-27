"""Real-time order lifecycle over two successive authenticated SSE connections."""

from test_mcp import issue, base
import httpx
import json
import time

expected = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
with httpx.Client(base_url=base, headers={"Authorization": "Bearer " + issue()}, timeout=35) as h:

    def call(n, **args):
        return h.post("/api/tools/" + n, json=args).raise_for_status().json()

    call("add_to_cart", dish_id="D0001")
    preview = call("preview_order")
    order = call("place_order", confirmation_id=preview["confirmation_id"])
    seen = []
    start = time.monotonic()
    while time.monotonic() - start < 85 and seen != expected:
        with h.stream("GET", "/api/events") as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith("data: "):
                    continue
                record = json.loads(line[6:])["orders"][0]
                assert record["order_id"] == order["order_id"]
                stage = record["status"]
                if stage not in seen:
                    seen.append(stage)
                    print(stage, round(time.monotonic() - start, 1), flush=True)
                if stage == "DELIVERED":
                    break
    assert seen == expected
