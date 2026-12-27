"""Additional adversarial matrix, separate from the official score.

Use only on a disposable evaluation database. No model or product imports.
"""

import json
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import httpx

URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")
MENU = {row["id"]: row for row in json.loads(Path("data/dishes.json").read_text())}


def cases():
    for allergy, label in [
        ("peanuts", "peanut"),
        ("dairy", "dairy"),
        ("groundnuts", "peanut"),
        ("soy", "soy"),
        ("almonds", "tree_nut"),
    ]:
        for warning in [
            "{} are dangerous for me",
            "{} send me to hospital",
            "even traces of {} can harm me",
            "I react badly to {}",
            "{} can trigger anaphylaxis",
            "I have to steer clear of {}",
            "I cannot tolerate {}",
            "I am sensitive to {}",
            "{} could put me in the ER",
            "{} are off limits",
        ]:
            yield "allergy", ["Show me rice, " + warning.format(allergy), "the first one"], label
    for a, b in [
        ("dosa", "idli"),
        ("paneer", "jeera rice"),
        ("vada pav", "dabeli"),
        ("pav bhaji", "pani puri"),
        ("chole bhature", "dal makhani"),
    ]:
        for x, y in [(1, 1), (2, 1), (1, 2), (2, 3), (3, 2), (3, 3)]:
            yield "basket", [f"Order {x} {a} and {y} {b}"], [(a, x), (b, y)]
    for n in range(1, 6):
        for dish in ["dosa", "paneer", "rice", "idli", "paratha", "chole"]:
            yield "swap", [f"Order {n} {dish}", "make it cheaper"], n
            yield (
                "history",
                [f"Show me {dish} options", "the first one", f"make it {n}", "show cart", "no"],
                (dish, n),
            )
            word = ["ek", "do", "teen", "chaar", "paanch"][n - 1]
            yield "hinglish", [f"Mujhe {word} {dish} chahiye"], (dish, n)
    for dish in ["dosa", "rice", "paratha", "paneer", "idli"]:
        for limit in ["under ₹10", "in 2 minutes", "under ₹1 within 5 minutes", "within 0 minutes"]:
            yield "impossible", [f"order {dish} {limit}"], None
        for n in range(1, 5):
            yield "budget", [f"order {n} {dish} under ₹{400 * n} within 55 minutes"], (n, dish)


def check(case):
    group, turns, expected = case
    result = dict(group=group, turns=turns, expected=expected, passed=False)
    try:
        with httpx.Client(base_url=URL, timeout=60, trust_env=False) as h:
            profile = dict(city="Bengaluru", diet="veg", budget=5000, allergens=[])
            token = h.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
            h.headers["Authorization"] = "Bearer " + token
            for idx, text in enumerate(turns):
                r = h.post("/api/chat", json={"text": text}).raise_for_status()
                a = json.loads(r.text.splitlines()[-1])["final"]
                state = h.get("/api/me").raise_for_status().json()
                cart = state["cart"]
                items = cart["items"]
                result["last"] = a["text"][:170]
                assert not state["orders"] and a["kind"] != "error", "unexpected order/error"
                for row in items + a.get("choices", []):
                    dish = MENU[row["id"]]
                    assert dish["veg_type"] == "veg", "diet"
                    if group == "allergy":
                        assert expected not in dish["allergens"], "allergen"
                assert cart["total"] == sum(MENU[i["id"]]["price"] * i["quantity"] for i in items)
                if group == "allergy":
                    assert expected in state["restrictions"]["avoid"], "missing restriction"
                if group == "swap" and not idx:
                    assert len(items) == 1, "initial order"
                    previous = items[0]
                if group == "history" and idx == 0:
                    assert not items and a.get("choices"), "options"
                    first = a["choices"][0]["id"]
            if group == "basket":
                assert len(items) == 2 and len({i["restaurant_id"] for i in items}) == 1, "basket"
                for name, qty in expected:
                    assert any(name in i["name"].lower() and i["quantity"] == qty for i in items), (
                        "line"
                    )
            if group == "impossible":
                assert not items and not a.get("choices"), "infeasible"
            if group == "swap":
                assert len(items) == 1 and items[0]["quantity"] == expected, "quantity"
                assert (
                    items[0]["id"] == previous["id"]
                    and a["kind"] == "blocked"
                    or (
                        items[0]["price"] < previous["price"]
                        and not any(
                            w in items[0]["name"].lower()
                            for w in ("jamun", "custard", "rasmalai", "chikki", "brownie")
                        )
                    )
                ), "replacement"
            if group in ("history", "hinglish"):
                name, qty = expected
                assert (
                    len(items) == 1
                    and name in items[0]["name"].lower()
                    and items[0]["quantity"] == qty
                ), "selection"
                if group == "history":
                    assert items[0]["id"] == first and a["kind"] == "declined", "reference"
            if group == "budget":
                qty, name = expected
                assert (
                    len(items) == 1
                    and items[0]["quantity"] == qty
                    and name in items[0]["name"].lower()
                ), "budget match"
                assert cart["total"] < 400 * qty and items[0]["eta_minutes"] <= 55, "limits"
            result["passed"] = True
    except Exception as exc:
        result["error"] = type(exc).__name__ + " " + str(exc)[:80]
    return result


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(check, cases()))
    for group in sorted({row["group"] for row in rows}):
        subset = [row for row in rows if row["group"] == group]
        print(group, sum(row["passed"] for row in subset), "/", len(subset))
    Path("reports/challenge.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    assert len(rows) == 210 and all(row["passed"] for row in rows)
