"""Short-lived, user-scoped follow-ups. Only a compact action is stored."""

import re
import time
from store import state
from commerce import current


def remember(revision, action):
    with state(current.get(), history=None) as s:
        if s.get("revision", 0) != revision:
            return False
        s["dialogue"] = {"action": action, "until": time.time() + 300} if action else None
        return True


def take():
    with state(current.get(), history=None) as s:
        entry = s.pop("dialogue", None)
        if entry and entry["until"] > time.time():
            return entry["action"]


def select(text, choices):
    cleaned = re.sub(
        r"\b(the|one please|option|please|number|choose|pick|select|add)\b", " ", text
    ).strip()
    cleaned = " ".join(cleaned.split())
    if choices and "total" in choices[0]:
        criterion = {"cheapest": "total", "fastest": "eta", "mildest": "spice"}.get(
            cleaned.removesuffix(" one")
        )
        if criterion:
            return min(choices, key=lambda c: c[criterion])
    numbers = {
        "first": 0,
        "second": 1,
        "third": 2,
        "last": len(choices) - 1,
        "one": 0,
        "two": 1,
        "three": 2,
    }
    token = cleaned.removesuffix(" one")
    index = int(token) - 1 if token.isdecimal() else numbers.get(token, -1)
    if 0 <= index < len(choices):
        return choices[index]
    matches = [
        c
        for c in choices
        if cleaned and (cleaned == c["id"].lower() or cleaned in c["name"].lower())
    ]
    return matches[0] if len(matches) == 1 else None


def clarify(action, items):
    choices = [dict(id=i.id, name=i.name) for i in items]
    names = ", ".join(f"{n}. {i['name']}" for n, i in enumerate(choices, 1))
    return dict(
        kind="clarify",
        text=f"Which dish should I change — {names}?",
        _next={**action, "choices": choices},
    )


def offer(rows, n, limits, p, sort):
    from store import R

    ranking = {
        "cheapest": lambda d: d["price"],
        "fastest": lambda d: d["eta_minutes"],
        "rated": lambda d: 0,
    }
    choices = []
    seen = set()
    for d in sorted(rows, key=ranking[sort]):
        quantity = d.get("requested_quantity", n)
        identity = (d["name"], d["restaurant_id"], quantity)
        if identity in seen:
            continue
        seen.add(identity)
        choices.append(
            dict(
                id=d["id"],
                name=d["name"],
                restaurant=R[d["restaurant_id"]]["name"],
                quantity=quantity,
                total=d["price"] * quantity,
                eta=d["eta_minutes"],
                spice=d["spice_level"],
                rating=d["rating"],
                diet=d["veg_type"],
                jain=d["jain_friendly"],
                allergens=d["allergens"],
            )
        )
        if len(choices) == 3:
            break
    if not choices:
        return dict(kind="blocked", text="No eligible matches. Your cart is unchanged.")
    lines = [
        f"{i}. {c['quantity']} × {c['name']} at {c['restaurant']} · ₹{c['total']} · {c['eta']} min"
        for i, c in enumerate(choices, 1)
    ]
    return dict(
        kind="options",
        text=" / ".join(lines) + ". Which option should I add?",
        choices=choices,
        _next=dict(op="choose", choices=choices, quantity=n, limits=limits),
    )


async def resume(t, action, call, preview):
    if not action:
        return None
    op = action["op"]
    if op == "switch":
        if t in {"yes", "confirm", "haan", "switch", "switch restaurant"}:
            await call("add_to_cart", **action["args"])
            return await preview(call)
        return None
    if op == "cancel":
        if t in {"yes", "haan", "confirm"}:
            order = await call("cancel_order", order_id=action["order_id"])
            return dict(kind="status", text="Order cancelled.", order=order)
        return None
    if op == "missing":
        return None
    if t in {"no", "nahi", "yes", "haan", "confirm"}:
        return None
    if t in {"add that one", "add that", "this one", "add this", "the previous one", "that one"}:
        t = "first"
    choice = select(t, action["choices"])
    if not choice:
        return None
    args = dict(dish_id=choice["id"], quantity=action.get("quantity", 1))
    if op == "choose":
        args["limits"] = action["limits"]
        args["quantity"] = choice.get("quantity", args["quantity"])
        if action.get("replace_id"):
            from store import D

            args.update(mode="swap", replace_id=action["replace_id"])
            if D[choice["id"]]["restaurant_id"] != action["previous_restaurant"]:
                return dict(
                    kind="clarify",
                    text=f"Replace the ₹{action['previous_total']} item with {choice['name']} from {choice['restaurant']} for ₹{choice['total']} and switch restaurants? Reply yes to update the cart.",
                    _next=dict(op="switch", args=args),
                )
    elif op in {"set", "remove"}:
        args["mode"] = op
    else:
        return None
    cart = await call("add_to_cart", **args)
    if not cart["items"]:
        return dict(kind="empty", text="Your cart is empty.")
    return await preview(call)
