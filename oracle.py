"""Checks derived from the brief, independent of the application's policy functions."""

import math


def permitted(profile, dish):
    types = {
        "veg": {"veg"},
        "jain": {"veg"},
        "eggetarian": {"veg", "egg"},
        "nonveg": {"veg", "egg", "nonveg"},
    }
    if dish["veg_type"] not in types[profile["diet"]]:
        return False
    if profile["diet"] == "jain" and not dish["jain_friendly"]:
        return False
    return set(profile["allergens"]).isdisjoint(dish["allergens"])


def cost(rows):
    if any(v.get("fallback") or v.get("seconds") is None for v in rows):
        return None
    usage = [u for v in rows for u in v["usage"]]
    if not usage:
        return 0
    import os

    try:
        a, b = (
            float(os.environ["INPUT_USD_PER_MILLION"]),
            float(os.environ["OUTPUT_USD_PER_MILLION"]),
        )
        if not all(math.isfinite(x) and x >= 0 for x in (a, b)):
            return None
        return sum(
            (
                u["promptTokenCount"] * a
                + (u["candidatesTokenCount"] + u.get("thoughtsTokenCount", 0)) * b
            )
            / 1e6
            for u in usage
        )
    except (KeyError, TypeError, ValueError):
        return None
