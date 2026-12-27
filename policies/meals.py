"""Classify the supplied dishes by name, independently of restaurant branding."""

import re


def category(name):
    name = name.lower()
    if re.search("rasmalai|custard|brownie|chikki|jamun", name):
        return "dessert"
    if re.search("dosa|idli|sambar|vada$|medu vada|upma|paratha", name):
        return "breakfast"
    if re.search("chaat|bhel|pani puri|vada pav|dabeli", name):
        return "snack"
    if "salad" in name:
        return "salad"
    return "main"


def context(text):
    if re.search(r"\b(desserts?|sweet|mithai)\b", text):
        return "dessert"
    if re.search(r"\b(snacks?|breakfast|salad)\b", text):
        return next(x for x in ("snack", "breakfast", "salad") if x in text)
    return "main"


def affinity(old, new):
    a, b = old.lower().split(" (")[0], new.lower().split(" (")[0]
    if a == b:
        return 3
    if category(a) != category(b):
        return 0
    return 2 if set(a.split()) & set(b.split()) else 1
