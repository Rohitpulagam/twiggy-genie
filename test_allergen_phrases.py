import os
import httpx
import json

cases = [
    ("Order paneer, I am allergic to milk.", "dairy"),
    ("Order lemon rice without groundnuts.", "peanut"),
    ("Order lemon rice, I have a peanut allergy.", "peanut"),
    ("Order dosa within 30 minutes.", "eta"),
    ("Order dosa within 30 min under 400.", "eta"),
    ("Order a dosa no more than 100 rupees.", "cap"),
    ("Order a dosa, max 100 rupees.", "cap"),
    ("Order pizza under 400.", "pizza"),
    ("Order anything except dosa.", "exclude"),
]


def run():
    rows = []
    for text, rule in cases:
        with httpx.Client(
            base_url=os.getenv("BASE_URL", "http://127.0.0.1:8000"), trust_env=False, timeout=30
        ) as h:
            t = (
                h.post(
                    "/api/eval/token",
                    json=dict(city="Bengaluru", diet="veg", budget=500, allergens=[]),
                )
                .raise_for_status()
                .json()["token"]
            )
            h.headers["Authorization"] = "Bearer " + t
            events = [
                json.loads(line)
                for line in h.post("/api/chat", json=dict(text=text))
                .raise_for_status()
                .iter_lines()
            ]
            a = events[-1]["final"]
            c = h.get("/api/me").json()["cart"]
            items = c["items"] + a.get("choices", [])
            ok = a["kind"] != "error"
            if rule in ("dairy", "peanut"):
                ok &= (
                    all(rule not in i["allergens"] for i in items)
                    and "lemon rice" not in a["text"].lower()
                )
            if rule == "eta":
                ok &= (
                    "₹30 " not in a["text"]
                    and all(i.get("eta_minutes", i.get("eta")) <= 30 for i in items)
                    and c["total"] < 400
                    and any(e.get("args", {}).get("max_eta") == 30 for e in events)
                )
            if rule == "cap":
                ok &= c["total"] <= 100 and all(i["total"] <= 100 for i in a.get("choices", []))
            if rule == "pizza":
                ok &= not c["items"]
            if rule == "exclude":
                ok &= all("dosa" not in i["name"].lower() for i in items)
            rows.append(dict(request=text, reply=a["text"], passed=ok))
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    assert all(r["passed"] for r in rows)


if __name__ == "__main__":
    run()
