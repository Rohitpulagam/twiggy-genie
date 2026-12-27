"""Resolve multiple distinct dish requests against one eligible restaurant."""

import re
from itertools import product

from .matching import concepts, matches
from .numbers import digits


def split_items(text, intent, vocab):
    if intent.restaurant:
        text = text.split(" from ")[0]
    parts = re.split(r"\s+(?:and|plus|aur|&)\s+|\s*\+\s*|,\s*", digits(text))
    if len(parts) < 2:
        return []
    items = []
    for part in parts:
        terms = concepts(part, intent, vocab)
        if not terms:
            continue
        if not any(w in vocab for w in terms):
            if re.search(r"\b(?:without|avoid|except|allerg\w*|no|bina|cannot|sensitive)\b", part):
                continue
            if (
                any(alias in part for alias in ("peanut", "milk", "dairy", "soy", "nuts"))
                and intent.avoid
            ):
                continue
            # An unknown line is still a request, even before the first
            # known dish or after a comma. Matching it must fail atomically.
            items.append((terms, 1))
            continue
        count = re.search(r"(?:^|\b(?:order|add|get|want|buy)\s+)(\d+)\s*(?:x\s*)?[a-z]", part)
        count = count or re.search(r"\bx\s*(\d+)\b", part)
        items.append((terms, int(count[1]) if count else 1))
    return items if len(items) > 1 else []


def combination(rows, requests, remaining):
    """Bound the product to four lines and the supplied 25-item menus."""
    restaurants = {}
    for row in rows:
        restaurants.setdefault(row[5]["id"], []).append(row)
    best = None
    for menu in restaurants.values():
        sets = [[r for r in menu if matches(r[4], terms)] for terms, _ in requests]
        for group in product(*sets):
            if len({r[3] for r in group}) < len(group):
                continue
            lines = [dict(dish_id=r[3], quantity=n) for r, (_, n) in zip(group, requests)]
            total = sum(r[4]["price"] * n for r, (_, n) in zip(group, requests))
            key = (sum(r[2] for r in group), -total, tuple(r[3] for r in group))
            if total <= remaining and (best is None or key > best[0]):
                best = (key, lines)
    return best[1] if best else []


def alternatives(text, intent, vocab):
    """Return disjunctive food terms, leaving exclusions and 'or less' intact."""
    head = re.split(r"\b(?:without|except|avoid|excluding|allergic|no|bina)\b", text, 1)[0]
    groups = re.split(r"\s+(?:or|ya)\s+(?!less\b|lower\b|below\b)", head)
    if len(groups) < 2:
        return []
    result = []
    for part in groups:
        quantity = re.search(
            r"(?:^|\b(?:order|add|get|either|buy|want)\s+)(\d+)\s+(?!mins?\b|minutes?\b|rupees?\b|people\b)[a-z]",
            digits(part),
        )
        terms = concepts(re.sub(r"\b(?:either|ya)\b", "", part), intent, vocab)
        if not terms:
            return []
        result.append((terms, int(quantity[1]) if quantity else 1))
    return result


def choices_for(rows, groups, remaining):
    """Cover each available alternative before repeating one dish type."""
    result = []
    for group, count in groups:
        if not 1 <= count <= 99:
            return []
        best = next(
            (
                row[4]
                for row in rows
                if matches(row[4], group) and row[4]["price"] * count <= remaining
            ),
            None,
        )
        if best:
            result.append(dict(best, requested_quantity=count))
    return result
