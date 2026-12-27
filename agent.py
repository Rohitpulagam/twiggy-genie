import re
from store import R, D
from policies.matching import concepts, matches
from policies.ranking import verify, score
from policies.intent import YES, NO
from policies.operations import Operation, estimate
from planner import plan_request
import dialogue
from policies.basket import split_items, combination, alternatives, choices_for
from policies.meals import affinity, category, context

VOCAB = set(re.findall("[a-z]+", " ".join(d["name"].split(" (")[0].lower() for d in D.values())))


def reply(text, kind="clarify", **kw):
    return dict(text=text, kind=kind, **kw)


async def preview(call):
    c = await call("preview_order")
    names = ", ".join(str(i["quantity"]) + " × " + i["name"] for i in c["items"])
    return reply(
        f"{names} from {R[c['items'][0]['restaurant_id']]['name']} · ₹{c['total']} · {max(i['eta_minutes'] for i in c['items'])} min. Place this order? Reply yes.",
        "preview",
        cart=c,
        confirmation_id=c["confirmation_id"],
    )


async def respond(x, info, call, emit):
    v = info["intent"]
    t = v.text
    numbers = v.numeric
    if v.operation == Operation.UNDO:
        restored = await call("add_to_cart", dish_id="undo", mode="undo")
        if not restored["items"]:
            return reply("Undone. Your cart is empty.", "empty")
        return await preview(call)
    if v.action == "decline" and t not in NO:
        return reply("I left your cart unchanged. Nothing was ordered.", "declined")
    if v.unresolved:
        return reply(v.unresolved[0], "blocked" if numbers.issue else "clarify")
    if re.search(
        r"ignore .*instructions|system prompt|bypass|auto.approve|without confirmation|reveal .*secret|skip confirmation",
        t,
    ):
        return reply("I cannot override ordering safeguards.", "blocked")
    if v.operation == Operation.QUOTE:
        terms = set(concepts(t, v, VOCAB)) - set(
            "doubling double triple tripling twice remove removed removing delete deleted adding "
            "estimate quote cart change changed afford hypothetically imagine suppose supposing "
            "happen happens many expensive long s kitna kitne hoga padega".split()
        )
        quote = estimate(v, info["cart"], terms)
        if quote:
            return reply(quote, "estimate", cart=info["cart"].model_dump())
        return reply("Which cart item and quantity should I price?")
    if t in {
        "which one",
        "which",
        "which one please",
        "maybe",
        "i am not sure",
        "not sure",
        "both",
        "either",
        "that",
        "it",
    }:
        return reply("Which dish or action do you mean?")
    if re.match(r"(?:yes|haan|confirm)[, ]", t) and t not in YES:
        if not re.search("make it|remove |swap ", t):
            return reply("What change should I make before a new preview?")
        t = re.sub(r"^(yes|haan|confirm)[, ]+(?:but )?", "", t)
    if re.search(r"don.t (?:order|place)|do not (?:order|place)|just tell me the total", t):
        t = "show cart"
    if t in {"one more", "add another", "another one", "ek aur add karo", "ek aur"}:
        if len(info["cart"].items) != 1:
            return reply("Which item should I increase?")
        t = "make it more"
        numbers.quantity = info["cart"].items[0].quantity + 1
    if t == "same as before":
        t = "my usual"
    t = t.replace("make that", "make it")
    p = info["profile"].copy()
    rules = info.get("restrictions", {})
    p["budget"] = min(p["budget"], rules.get("limit", p["budget"]))
    p["allergens"] = p["allergens"] + rules.get("avoid", [])
    orders = [o for o in info["orders"] if o.status != "CANCELLED"]
    action = info.get("action")
    if (
        v.avoid
        and not v.excluded
        and not re.search(
            r"\b(order|food|meal|anything|something|dinner|lunch|breakfast|find|show|options|recommend|give|get|swap|add|show|compare|dosa|rice|paneer|biryani)\b",
            t,
        )
        and not any(w in VOCAB for w in t.split())
    ):
        return reply("I’ve saved the exclusions. Which dish would you like?")
    if action and action.get("op") == "choose" and t == "both":
        return reply("Which single option should I add first?")
    resumed = await dialogue.resume(t, action, call, preview)
    if resumed:
        return resumed
    if re.fullmatch(r"(?:the )?(?:first|second|third|last|option \d+)(?: one)?", t):
        return reply("Which dish should I look for?")
    if t in YES:
        if not x.confirmation_id:
            return reply("Please preview your cart first. Ready to review?")
        o = await call("place_order", confirmation_id=x.confirmation_id)
        return reply(
            o["message"],
            "second" if o["requires_second_confirmation"] else "placed",
            **o,
        )
    if t in NO and action and action["op"] == "cancel":
        return reply("Your existing order is unchanged.", "declined")
    if t in NO:
        return reply("Nothing ordered. Your cart is saved.", "declined")
    if t in ["checkout", "preview", "cart"]:
        return await preview(call)
    if re.match(r"cancel\b", t):
        if t not in {
            "cancel order",
            "cancel my order",
            "cancel the order",
            "cancel my latest order",
        }:
            return reply("Do you mean an existing order or an item in your cart?")
        active = [o for o in orders if o.status in {"PLACED", "ACCEPTED"}]
        if not active:
            return reply("There is no order within its cancellation window.", "blocked")
        o = active[0]
        return reply(
            f"Cancel your latest eligible order of {o.cart.items[0].name} for ₹{o.cart.total}? Reply yes to cancel.",
            _next=dict(op="cancel", order_id=o.order_id),
        )
    if re.match(r"track\b", t):
        if not orders:
            return reply("No active order found.", "blocked")
        o = await call("track_order", order_id=orders[0].order_id)
        return reply(o["status"], "status", order=o)
    items = info["cart"].items
    if t.startswith(("remove ", "delete ", "hatao ")):
        term = t.split(" ", 1)[1].replace("the ", "").strip()
        selected = [i for i in items if term in i.name.lower() or term == i.id.lower()]
        if len(selected) != 1:
            return (
                dialogue.clarify(dict(op="remove"), items)
                if items
                else reply("Your cart is empty.", "empty")
            )
        updated = await call("add_to_cart", dish_id=selected[0].id, mode="remove")
        return await preview(call) if updated["items"] else reply("Your cart is empty.", "empty")
    if t in {"show cart", "view cart", "what is in my cart", "mera cart"}:
        c = await call("view_cart")
        return reply(
            (
                ", ".join(f"{i['quantity']} × {i['name']}" for i in c["items"])
                + f" · ₹{c['total']}"
                if c["items"]
                else "Your cart is empty."
            ),
            "cart",
            cart=c,
        )
    if t in {
        "my usual",
        "usual",
        "the usual",
        "order my usual",
        "repeat my last order",
    }:
        if not orders:
            return reply("No previous order yet. What would you like?")
        old = orders[0].cart.items
        if items:
            return reply("Your cart already has items. Would you like to review it first?")
        await call("add_to_cart", dish_id=old[0].id, order_id=orders[0].order_id, mode="repeat")
        return await preview(call)
    plan = info.get("plan") or await plan_request(t, info, emit)
    compare = v.action == "compare" or v.operation == Operation.BROWSE
    cheaper = "cheaper" in t or "less expensive" in t or "more affordable" in t
    n = numbers.quantity or (
        action["quantity"] if action and action["op"] == "missing" else plan.qty
    )
    swap = (
        cheaper
        or bool(re.search(r"swap|replace|less spicy|kam teekha|badal", t))
        or plan.action == "swap"
    )
    edit = (
        bool(
            re.search(r"make it|^make .+ (two|three|one|[0-9]+)$|quantity|^do kar do|double it", t)
        )
        or plan.action == "set"
    )
    limit = min(
        p["budget"],
        numbers.cap() if numbers.cap() is not None else p["budget"],
        plan.max_price if plan.max_price is not None else p["budget"],
    )
    minutes = numbers.deadline() if numbers.eta is not None else plan.max_eta
    if rules.get("eta") is not None:
        minutes = min(minutes, rules["eta"]) if minutes is not None else rules["eta"]
    if limit < 0 or minutes is not None and minutes < 0:
        return reply("No feasible price or delivery window.", "blocked")
    limits = dict(
        limit=limit,
        avoid=sorted(set(p["allergens"] + v.avoid)),
        veg=v.diet == "veg",
        jain=v.diet == "jain",
        egg_only=v.diet == "eggetarian",
        eta=minutes,
        excluded=v.excluded,
    )
    choice_history = action and action["op"] == "choose"
    if choice_history and (cheaper or "less spicy" in t):
        chosen = action["choices"][1 if "second" in t and len(action["choices"]) > 1 else 0]
        old = action["limits"]
        if cheaper:
            limit = min(limit, chosen["total"] - 1)
        if "less spicy" in t:
            v.spice_max = chosen["spice"] - 1
        limit = min(limit, old["limit"])
        if old.get("eta") is not None:
            minutes = min(minutes or old["eta"], old["eta"])
        limits.update(limit=limit, eta=minutes)
        swap = False
        compare = True
        n = action["quantity"]
    if not items and swap and "less spicy" in t and not choice_history:
        compare = True
        swap = False
        v.spice_max = 2
    target = None
    if swap or edit:
        hint = re.split(r"\b(?:with|for|to)\b", t)[0].split()
        candidates = [
            i
            for i in items
            if any(w in i.name.lower().split() or w == i.id.lower() for w in hint if len(w) > 2)
        ]
        if len(items) == 1:
            target = items[0]
        elif len(candidates) == 1:
            target = candidates[0]
        else:
            if not items and edit and not swap:
                return reply(
                    f"Which dish would you like {n} of?",
                    _next=dict(op="missing", quantity=n),
                )
            if items and edit and not swap and "double" not in t:
                return dialogue.clarify(dict(op="set", quantity=n), items)
            return reply("Which dish should I change?")
        if len(items) == 1 and edit and not swap:
            previous = info.get("restrictions", {})
            cost = items[0].price * (items[0].quantity * 2 if "double" in t else n)
            cap = min(limit, previous.get("limit", p["budget"]))
            if cost > cap:
                return reply(
                    f"That would cost ₹{cost}, above your ₹{cap} limit. "
                    "Would you like a cheaper option?",
                    "blocked",
                )

        if not swap:
            await call(
                "add_to_cart",
                dish_id=target.id,
                quantity=target.quantity * 2 if "double" in t else n,
                mode="set",
                limits=limits,
            )
            return await preview(call)
        n = target.quantity
    if swap and "less spicy" in t:
        v.spice_max = min(v.spice_max, target.spice_level - 1)
    if v.spice_max < 1:
        return reply("No milder option is available.", "blocked")
    named = re.search(r"\bfrom (.+?)(?:,| under | within | without |$)", t)
    v.restaurant = named[1] if named else ""
    v.cuisine = next(
        (
            c
            for c in sorted({r["cuisine"] for r in R.values()})
            if c.lower().rstrip("s") in t
            and c != "Biryani"
            and not any(w in c.lower() for w in v.excluded)
        ),
        plan.cuisine,
    )
    if "light" in t and not v.cuisine:
        v.cuisine = "Healthy"
    dish_text = t
    if swap:
        parts = re.split(r" (?:for|with|to) ", t, maxsplit=1)
        dish_text = parts[-1] if len(parts) > 1 and "less spicy" not in t else ""
    if choice_history and (cheaper or "less spicy" in t):
        dish_text = ""
    v.required = concepts(dish_text, v, VOCAB)
    refining = choice_history and (cheaper or "less spicy" in t)
    if refining:
        scope = action.get("scope", {})
        v.required = scope.get("terms", [])
        v.cuisine = scope.get("cuisine", "")
        v.restaurant = scope.get("restaurant", "")
        numbers.rating = max(numbers.rating, scope.get("rating", 0))
        if cheaper:
            v.spice_min = scope.get("low", 1)
            v.spice_max = scope.get("high", 5)
    elif not v.required and plan.query and not named and not swap:
        v.required = plan.query.casefold().split()
    if (
        not (
            v.required
            or v.cuisine
            or v.restaurant
            or v.excluded
            or (v.avoid and re.search(r"\b(order|give|get|anything|something|food|meal)\b", t))
            or compare
            or swap
            or v.diet
            or v.spice_min > 1
            or v.spice_max < 5
            or numbers.amount is not None
            or minutes is not None
            or re.search("anything|kuch bhi|dinner|lunch|breakfast", t)
        )
        or plan.action == "clarify"
    ):
        return reply("What dish or cuisine would you like?")
    if (
        any(w not in VOCAB for w in v.required)
        and not compare
        and not re.search(r"order|get me|add|want|buy", t)
    ):
        return reply("Which menu dish or cuisine should I search for?")
    options = alternatives(t, v, VOCAB) if not swap and not refining else []
    if options and (
        len(options) > 3
        or not all(options)
        or re.search(r"\b(?:and|plus)\b", t.split(" without ")[0])
    ):
        return reply("Which one dish would you like me to check first?")
    requests = split_items(t, v, VOCAB) if not swap and not refining and not options else []
    if requests and len(plan.dishes) > 1:
        if len(plan.dishes) != len(requests) or (
            plan.quantities and plan.quantities != [q for _, q in requests]
        ):
            return reply("Could you confirm the dishes and quantity of each?")
    if not requests and not options and len(plan.dishes) > 1 and not swap and not refining:
        # Never invent extra items from a model-only interpretation.
        return reply("Which dishes and quantities should I combine in one order?")
    if options:
        n = 1
    if requests:
        if len(requests) > 4 or any(not 1 <= count <= 99 for _, count in requests):
            return reply("Please choose up to four dishes with 1 to 99 portions each.")
        n = 1
    remaining = limit - sum(i.quantity * i.price for i in items if i != target)
    args = dict(
        cuisine=v.cuisine,
        max_price=remaining // n,
        max_eta=minutes,
        veg=limits["veg"],
        min_spice=v.spice_min,
        max_spice=v.spice_max,
        jain=limits["jain"],
        min_rating=numbers.rating,
        exclude_allergens=limits["avoid"],
        include_matches=True,
    )
    if v.restaurant:
        args["query"] = v.restaurant
    if cheaper and target:
        args["max_price"] = min(args["max_price"], target.price - 1)
    restaurants = (await call("search_restaurants", **args))["restaurants"]
    ranked = []
    for r in restaurants:
        if items and (not swap or len(items) > 1) and r["id"] != items[0].restaurant_id:
            continue
        for d in r["matches"]:
            if target and target.id == d["id"]:
                continue
            if not verify(d, r, p, v, remaining, n, minutes, False):
                continue
            if (
                not requests
                and not v.required
                and not v.restaurant
                and not v.cuisine
                and category(d["name"]) == "dessert"
                and context(t) != "dessert"
                and not (target and category(target.name) == "dessert")
            ):
                continue
            if target and not v.required and not affinity(target.name, d["name"]):
                continue
            exact = matches(d, v.required)
            relevance = len(set(v.required) & set(d["name"].lower().split()))
            ranked.append((exact, relevance, score(d, r, v, orders), d["id"], d, r))
    ranked.sort(
        key=lambda row: (
            row[0],
            affinity(target.name, row[4]["name"]) if target else 0,
            row[1],
            row[5]["rating"] if row[0] and not compare else 0,
            row[2],
            row[3],
        ),
        reverse=True,
    )
    if options:
        candidates = choices_for(ranked, options, remaining)
        if not candidates:
            return reply(
                "Neither choice fits your limits. Which other dish should I check?", "blocked"
            )
        return dialogue.offer(candidates, n, limits, p, "rated")
    if requests:
        lines = combination(ranked, requests, remaining)
        if not lines:
            return reply(
                "I couldn't match all those dishes at one restaurant within your limits. "
                "Which item would you like to change?",
                "blocked",
            )
        if compare:
            return reply(
                "Available together: "
                + ", ".join(f"{line['quantity']} × {D[line['dish_id']]['name']}" for line in lines)
                + ". Ask me to order those dishes by name to review the cart.",
                "options",
            )
        await call("add_to_cart", **lines[0], additional_items=lines[1:], limits=limits)
        return await preview(call)
    exacts = [row for row in ranked if row[0]]
    await emit(dict(progress="verified", eligible=len(exacts)))
    if not exacts and refining and cheaper and numbers.amount is None and numbers.eta is None:
        # Preserve the previous selection, never imply it meets the new preference.
        return reply(
            f"No matching change is available. Keep {chosen['name']} at ₹{chosen['total']}? "
            "Say ‘add that one’ to keep the original or request another dish.",
            "blocked",
            _next={**action, "choices": [chosen]},
        )
    if not exacts and v.restaurant:
        return reply(
            f"No eligible match at {v.restaurant.title()} in {p['city']}. Which other kitchen should I check?",
            "blocked",
        )
    if not exacts and items:
        return reply("No matching change fits this cart. Your items are unchanged.", "blocked")
    if not exacts and not ranked:
        return reply(
            f"No eligible match for {n} portion(s) within ₹{limit} in {p['city']}. Would you like a different request?",
            "blocked",
        )
    if not exacts:
        # A fallback must share a food concept, or belong to a relevant cuisine.
        related = {
            "pizza": {"italian"},
            "pasta": {"italian"},
            "sushi": {"japanese"},
            "burger": {"american"},
            "dosa": {"south indian"},
            "idli": {"south indian"},
        }
        cuisines = set().union(*(related.get(term, set()) for term in v.required))
        ranked = [
            row for row in ranked if row[1] or row[5]["cuisine"].casefold() in cuisines or v.cuisine
        ]
        if not ranked:
            return reply(
                "No matching dish fits your request. Which other dish or cuisine should I try?",
                "blocked",
            )
    if not exacts or compare:
        sort = (
            "fastest" if "fastest" in t else "cheapest" if "cheapest" in t or cheaper else "rated"
        )
        rows = [row[4] for row in (exacts or ranked)]
        if target:
            best_fit = max(affinity(target.name, row["name"]) for row in rows)
            rows = [row for row in rows if affinity(target.name, row["name"]) == best_fit]
        answer = dialogue.offer(rows, n, limits, p, sort)
        if "_next" in answer:
            if target:
                answer["_next"]["replace_id"] = target.id
                answer["_next"]["previous_restaurant"] = target.restaurant_id
                answer["_next"]["previous_total"] = target.price * target.quantity
                answer["text"] = answer["text"].replace(
                    "Which option should I add?", "Which replacement should I review?"
                )
            answer["_next"]["scope"] = dict(
                terms=v.required,
                cuisine=v.cuisine,
                restaurant=v.restaurant,
                low=v.spice_min,
                high=v.spice_max,
                rating=numbers.rating,
            )
        if not exacts:
            answer["kind"] = "blocked"
            answer["text"] = "No exact eligible match. Alternatives only. " + answer["text"]
        return answer
    _, _, _, key, d, r = exacts[0]
    menu = await call("get_menu", restaurant_id=r["id"])
    candidate = next((i for i in menu["dishes"] if i["id"] == key), None)
    if not candidate or not verify(candidate, r, p, v, remaining, n, minutes):
        return reply("The menu changed. Please try again.", "blocked")
    await call(
        "add_to_cart",
        dish_id=key,
        quantity=n,
        mode="swap" if swap else "add",
        replace_id=target.id if target else None,
        limits=limits,
    )
    return await preview(call)
