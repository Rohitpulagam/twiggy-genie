"""Independent catalogue checks for the six unresolved official intents."""

import json
from pathlib import Path

data = Path("data")
intents = {v["id"]: v for v in json.loads((data / "intents.json").read_text())}
venues = {v["id"]: v for v in json.loads((data / "restaurants.json").read_text())}
menu = json.loads((data / "dishes.json").read_text())
report = [
    "# Official cases requiring review",
    "",
    "Each case remains in the denominator. Counts below are computed from the supplied JSON.",
    "The second column counts open restaurants in the user's city. "
    "For case 6 the count is limited to the named restaurant.",
    "",
    "|Case|Open restaurants|Requested item or venue|Candidates before price|Affordable|",
    "|---|---:|---|---:|---:|",
]
for idx in (5, 6, 15, 20, 29, 34):
    p = intents[idx]["profile"]
    city = p["city"]
    restaurants = {
        r["id"]
        for r in venues.values()
        if r["city"] == city and r["is_open"] and (idx != 6 or r["name"] == "Spice House 7")
    }
    dishes = [
        d
        for d in menu
        if d["restaurant_id"] in restaurants
        and (p["diet"] == "nonveg" or d["veg_type"] == p["diet"])
        and not set(d["allergens"]).intersection(p["allergens"])
    ]
    qty = 1
    cap = p.get("budget", 500)
    if idx == 6:
        label = "Spice House 7"
    elif idx in (20, 34):
        label = "Desserts cuisine"
        dishes = [d for d in dishes if venues[d["restaurant_id"]]["cuisine"] == "Desserts"]
        cap = 149
    else:
        label, qty = ("Paneer Biryani", 10) if idx == 5 else ("Chicken Biryani", 2)
        dishes = [d for d in dishes if label.casefold() in d["name"].casefold()]
    count = sum(d["price"] * qty <= cap for d in dishes)
    report.append(f"|{idx} · {city}|{len(restaurants)}|{qty} × {label}|{len(dishes)}|{count}|")
report.extend(
    [
        "",
        "Case 5 expects a second confirmation above ₹2,000 while the profile permits ₹400. "
        "An explicit budget change would be needed before such an order could proceed.",
        "Case 6 uses a name that does not appear in the catalogue. Numeric suffixes are not IDs.",
        "Dessert cases use the official-style evaluator's cuisine condition. "
        "Default profile budget is ₹500. No availability flag or price was changed.",
    ]
)
Path("reports/feasibility.md").write_text("\n".join(report) + "\n")
