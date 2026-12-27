from .matching import matches
from .meals import category, context


def verify(d, r, p, v, limit, n, minutes, exact=True):
    from store import allowed

    return (
        r["city"] == p["city"]
        and r["is_open"]
        and d["eligible"]
        and d["restaurant_id"] == r["id"]
        and allowed(p, d)
        and not set(d["allergens"]).intersection(v.avoid)
        and d["price"] * n <= limit
        and (v.numeric.unit is None or d["price"] <= v.numeric.unit)
        and (minutes is None or d["eta_minutes"] <= minutes)
        and (v.numeric.prep is None or d["prep_minutes"] <= v.numeric.prep)
        and min(d["rating"], r["rating"]) >= v.numeric.rating
        and v.spice_min <= d["spice_level"] <= v.spice_max
        and (not v.restaurant or v.restaurant.casefold() == r["name"].casefold())
        and (not v.cuisine or v.cuisine.casefold() in r["cuisine"].casefold())
        and not any(term in (d["name"] + " " + r["cuisine"]).lower() for term in v.excluded)
        and (not exact or matches(d, v.required))
    )


def score(d, r, v, history):
    # Time-based suggestions belong in the UI. Keep numbered choices reproducible.
    meal_fit = category(d["name"]) == context(v.text)
    old = [item for o in history if o.status == "DELIVERED" for item in o.cart.items]
    prior = any(i.id == d["id"] for i in old)
    spice = (
        1 - abs(d["spice_level"] - sum(i.spice_level for i in old) / len(old)) / 4 if old else 0.5
    )
    exact = d["name"].lower().split(" (")[0] == " ".join(v.required)
    return (
        0.25 * exact
        + 0.22 * d["rating"] / 5
        + 0.12 * r["rating"] / 5
        + 0.12 / (1 + d["eta_minutes"] / 30)
        + 0.10 / (1 + d["price"] / 300)
        + 0.08 * prior
        + 0.06 * spice
        + 0.05 * meal_fit
    )
