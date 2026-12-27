from store import Profile, R, D, menus, allowed, eta, key, state
from pydantic import BaseModel, Field
from typing import Literal
import time
import secrets
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from typing import Annotated

from contextvars import ContextVar
from functools import wraps
from starlette.concurrency import run_in_threadpool


def offload(fn):
    """Keep synchronous database work out of the ASGI event loop."""

    @wraps(fn)
    async def wrapped(*args, **kw):
        return await run_in_threadpool(fn, *args, **kw)

    return wrapped


mcp = FastMCP(
    "Twiggy",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)
current: ContextVar[str] = ContextVar("bearer")


class Limits(BaseModel):
    """Additional cart-wide rules. They can only tighten the saved profile."""

    limit: int | None = Field(None, ge=0)
    avoid: list[str] = []
    veg: bool = False
    jain: bool = False
    eta: int | None = Field(None, ge=0)
    excluded: list[str] = []
    egg_only: bool = False


def tighten(s, extra):
    previous = s.get("restrictions", {})
    new = extra.model_dump(exclude_none=True)
    for k in ("limit", "eta"):
        if k in previous:
            new[k] = min(previous[k], new.get(k, previous[k]))
    for k in ("veg", "jain"):
        new[k] = new[k] or previous.get(k, False)
    new["avoid"] = Profile.clean(previous.get("avoid", []) + new["avoid"])
    new["excluded"] = sorted(set(previous.get("excluded", []) + new["excluded"]))
    new["egg_only"] = new["egg_only"] or previous.get("egg_only", False)
    s["restrictions"] = new


def active_profile(s):
    p = s["profile"].copy()
    rules = s.get("restrictions", {})
    p["budget"] = min(p["budget"], rules.get("limit", p["budget"]))
    p["allergens"] = sorted(set(p["allergens"] + rules.get("avoid", [])))
    if rules.get("jain"):
        p["diet"] = "jain"
    elif rules.get("veg") and p["diet"] != "jain":
        p["diet"] = "veg"
    safe = s.get("safety", {})
    p["allergens"] = sorted(set(p["allergens"] + safe.get("avoid", [])))
    if safe.get("jain"):
        p["diet"] = "jain"
    elif safe.get("veg") and p["diet"] != "jain":
        p["diet"] = "veg"
    elif (safe.get("egg_only") or rules.get("egg_only")) and p["diet"] == "nonveg":
        p["diet"] = "eggetarian"
    p["excluded"] = safe.get("excluded", []) + rules.get("excluded", [])
    p["deadline"] = rules.get("eta")
    return p


class Dish(BaseModel):
    id: str
    restaurant_id: str
    name: str
    price: int
    rating: float
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    prep_minutes: int
    eta_minutes: int
    eligible: bool


class Restaurant(BaseModel):
    matches: list[Dish] = []
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    match_ids: list[str]
    min_price: int
    eta_minutes: int


class Results(BaseModel):
    restaurants: list[Restaurant]


class Menu(BaseModel):
    dishes: list[Dish]


class Line(Dish):
    quantity: int


class Cart(BaseModel):
    items: list[Line]
    total: int
    budget: int
    confirmation_id: str | None = None
    expires_at: int | None = None
    requires_second_confirmation: bool = False


class Order(BaseModel):
    order_id: str
    status: str
    timeline: list[dict] = []
    cart: Cart


class Outcome(BaseModel):
    order_id: str | None = None
    order: Order | None = None
    confirmation_id: str | None = None
    requires_second_confirmation: bool = False
    message: str


def require(flag, msg):
    if not flag:
        raise ValueError(msg)


def excluded(p, d):
    return any(
        w in (d["name"] + " " + R[d["restaurant_id"]]["cuisine"]).casefold()
        for w in p.get("excluded", [])
    )


def line(p, d):
    r = R[d["restaurant_id"]]
    return dict(
        **d,
        eta_minutes=eta(p, d),
        eligible=(p.get("deadline") is None or eta(p, d) <= p["deadline"])
        and not excluded(p, d)
        and allowed(p, d)
        and r["is_open"]
        and r["city"] == p["city"]
        and d["price"] <= p["budget"],
    )


def cart(s):
    p = active_profile(s)
    items = [Line(**line(p, D[k]), quantity=v) for k, v in s["items"].items()]
    total = sum(i.price * i.quantity for i in items)
    for i in items:
        require(R[i.restaurant_id]["is_open"], "RESTAURANT_CLOSED: Choose an open restaurant")
        require(
            not set(i.allergens).intersection(p["allergens"]),
            "ALLERGEN_CONFLICT: Choose another dish",
        )
        require(allowed(p, D[i.id]), "DIET_VIOLATION: Incompatible diet")
        require(
            p["deadline"] is None or i.eta_minutes <= p["deadline"],
            "ETA_EXCEEDED: Choose a faster meal",
        )
    require(total <= p["budget"], "BUDGET_EXCEEDED: Reduce quantity")
    require(
        all(i.eligible for i in items),
        "Closed, out of city, over budget or unsafe for this profile",
    )
    require(len(set(i.restaurant_id for i in items)) <= 1, "One restaurant per cart")
    require(total <= p["budget"], "Above profile budget")
    return Cart(
        items=items,
        total=total,
        budget=p["budget"],
        requires_second_confirmation=total > 2000,
    )


def change(s, k, n, mode):
    require(k in D, "DISH_UNAVAILABLE: Check the dish ID")
    if mode == "replace":
        s["items"] = {}
    if mode == "remove":
        require(k in s["items"], "Dish not in cart")
        del s["items"][k]
    else:
        qty = n + (s["items"].get(k, 0) if mode == "add" else 0)
        require(1 <= qty <= 99, "Quantity must be 1–99")
        s["items"][k] = qty
    if not s["items"]:
        s["restrictions"] = {}
    s["pending"] = None
    return cart(s)


def stage(o):
    if o["status"] != "CANCELLED":
        o["status"] = [
            "PLACED",
            "ACCEPTED",
            "PREPARING",
            "OUT_FOR_DELIVERY",
            "DELIVERED",
        ][min(4, max(0, int((time.time() - o["created"]) // 15)))]
    stops = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    until = o.get("cancelled_at", time.time())
    history = [
        dict(status=status, at=o["created"] + i * 15)
        for i, status in enumerate(stops)
        if o["created"] + i * 15 <= until and (o["status"] != "CANCELLED" or i < 2)
    ]
    if o["status"] == "CANCELLED":
        history.append(dict(status="CANCELLED", at=o.get("cancelled_at")))
    return Order(**o, timeline=history)


@mcp.tool()
@offload
def search_restaurants(
    query: str = "",
    city: str | None = None,
    cuisine: str = "",
    veg: bool = False,
    max_price: int | None = None,
    min_rating: float = 0,
    max_eta: int | None = None,
    include_closed: bool = False,
    min_spice: Annotated[int, Field(ge=1, le=5)] = 1,
    max_spice: Annotated[int, Field(ge=1, le=5)] = 5,
    jain: bool = False,
    exclude_allergens: list[str] | None = None,
    include_matches: bool = False,
) -> Results:
    """Find local restaurants with at least one profile-compatible menu match. Prices INR and ETA minutes."""
    with state(current.get(), readonly=True, history=None) as s:
        p = active_profile(s)
    p["allergens"] += Profile.clean(exclude_allergens or [])
    out = []
    for k, r in R.items():
        if (
            r["city"] != p["city"]
            or city
            and city.lower() != r["city"].lower()
            or not include_closed
            and not r["is_open"]
            or cuisine.lower() not in r["cuisine"].lower()
            or r["rating"] < min_rating
        ):
            continue
        ds = [
            d
            for d in menus[k]
            if not excluded(p, d)
            and allowed(p, d)
            and min_spice <= d["spice_level"] <= max_spice
            and (not jain or d["jain_friendly"])
            and (p["deadline"] is None or eta(p, d) <= p["deadline"])
            and (not veg or d["veg_type"] == "veg")
            and d["price"] <= min(p["budget"], max_price if max_price is not None else p["budget"])
            and (max_eta is None or eta(p, d) <= max_eta)
            and query.lower() in (r["name"] + " " + r["cuisine"] + " " + d["name"]).lower()
        ]
        if ds:
            out.append(
                Restaurant(
                    **r,
                    matches=[line(p, d) for d in ds] if include_matches else [],
                    match_ids=[d["id"] for d in ds],
                    min_price=min(d["price"] for d in ds),
                    eta_minutes=min(eta(p, d) for d in ds),
                )
            )
    return Results(restaurants=sorted(out, key=lambda x: -x.rating))


@mcp.tool()
@offload
def get_menu(restaurant_id: str) -> Menu:
    """Read all menu entries. Only eligible dishes can be added."""
    require(restaurant_id in R, "Unknown restaurant")
    with state(current.get(), readonly=True, history=None) as s:
        return Menu(dishes=[line(active_profile(s), d) for d in menus[restaurant_id]])


Qty = Annotated[int, Field(strict=True, ge=1, le=99)]


class ExtraLine(BaseModel):
    dish_id: str
    quantity: Qty = 1


@mcp.tool()
@offload
def add_to_cart(
    dish_id: str,
    quantity: Qty = 1,
    mode: Literal["add", "set", "replace", "remove", "swap", "repeat", "undo"] = "add",
    replace_id: str | None = None,
    limits: Limits | None = None,
    order_id: str | None = None,
    expected_revision: int | None = None,
    additional_items: list[ExtraLine] | None = None,
) -> Cart:
    """Use mode undo with dish_id set to the last edited dish or the literal undo for one recent personal cart edit. Add up to three additional_items atomically in add mode. Add quantity, set absolute quantity, replace entire cart, or remove one line. Swap one replace_id, or repeat own order_id using first dish_id. Limits tighten the cart until emptied. Invalidates previews."""
    with state(current.get(), history=order_id if mode == "repeat" else None) as s:
        require(
            expected_revision is None or s.get("revision", 0) == expected_revision,
            "CART_CHANGED: Your cart changed. Please review it before editing.",
        )
        if mode == "undo":
            snap = s.pop("last_edit", None)
            require(
                snap
                and snap["revision"] == s.get("revision", 0)
                and snap["until"] > time.time()
                and not s.get("link"),
                "UNDO_UNAVAILABLE",
            )
            s["items"] = snap["items"]
            s["pending"] = None
            if not s["items"]:
                s["restrictions"] = {}
            else:
                tighten(s, Limits(**snap["limits"]))
            return cart(s)
        s["last_edit"] = dict(
            items=s["items"].copy(),
            limits=s.get("restrictions", {}).copy(),
            revision=s.get("revision", 0) + 1,
            until=time.time() + 300,
        )
        if limits is not None:
            tighten(s, limits)
        if additional_items:
            require(mode == "add" and len(additional_items) <= 3, "Invalid multi-item edit")
            change(s, dish_id, quantity, "add")
            for extra in additional_items:
                change(s, extra.dish_id, extra.quantity, "add")
            return cart(s)
        if mode == "swap":
            require(
                replace_id in s["items"] and replace_id != dish_id,
                "Choose one existing line to swap",
            )
            del s["items"][replace_id]
            mode = "add"
        if mode == "repeat":
            old = lookup(s, order_id)
            lines = old["cart"]["items"]
            require(
                old["status"] != "CANCELLED" and lines[0]["id"] == dish_id,
                "Cannot repeat order",
            )
            require(not s["items"], "Empty the current cart before repeating an order")
            for i in lines:
                change(s, i["id"], i["quantity"], "add")
            return cart(s)
        return change(s, dish_id, quantity, mode)


@mcp.tool()
@offload
def view_cart() -> Cart:
    """Read your cart and budget in INR."""
    with state(current.get(), readonly=True, history=None) as s:
        return cart(s)


@mcp.tool()
@offload
def preview_order() -> Cart:
    """Create a five-minute confirmation. Show the cart and get explicit approval before placing."""
    with state(current.get(), history=None) as s:
        c = cart(s)
        require(c.items, "CART_EMPTY: Add a dish")
        c.confirmation_id = key()
        c.expires_at = int(time.time()) + 300
        s["pending"] = [
            c.confirmation_id,
            c.expires_at,
            False,
            s["items"].copy(),
            c.total,
            s.get("revision", 0),
            s.get("profile_rev", 0),
            s["profile"]["address"],
            active_profile(s),
            time.time(),
        ]
        return c


@mcp.tool()
@offload
def place_order(confirmation_id: str) -> Outcome:
    """Consume an approved preview. Above INR 2000 ask again and submit the new ID only after another yes."""
    with state(current.get(), history=None) as s:
        c = cart(s)
        p = s["pending"]
        if p and p[1] <= time.time():
            raise ValueError("CONFIRMATION_EXPIRED: Review your cart again")
        require(
            p
            and secrets.compare_digest(p[0], confirmation_id)
            and p[1] > time.time()
            and p[3] == s["items"]
            and p[4] == c.total
            and len(p) == 10
            and p[5] == s.get("revision", 0)
            and p[6] == s.get("profile_rev", 0)
            and p[7] == s["profile"]["address"]
            and p[8] == active_profile(s),
            "INVALID_CONFIRMATION: Preview again",
        )
        if c.total > 2000 and not p[2]:
            p[0] = key()
            p[2] = True
            return Outcome(
                confirmation_id=p[0],
                requires_second_confirmation=True,
                message=f"Total ₹{c.total} exceeds ₹2,000. Confirm again with yes?",
            )
        k = key()
        o = dict(
            order_id=k,
            status="PLACED",
            created=time.time(),
            cart=c.model_dump(),
            address=s["profile"]["address"],
        )
        s["orders"][k] = o
        s.pop("last_edit", None)
        s.update(items={}, pending=None, link=None, restrictions={})
        return Outcome(order_id=k, order=stage(o), message="Order placed")


def lookup(s, k):
    require(k in s["orders"], "ORDER_NOT_FOUND: Check the order ID")
    return s["orders"][k]


@mcp.tool()
@offload
def track_order(order_id: str) -> Order:
    """Read the current delivery stage."""
    with state(current.get(), history=order_id) as s:
        return stage(lookup(s, order_id))


@mcp.tool()
@offload
def cancel_order(order_id: str) -> Order:
    """Cancel before preparation starts."""
    with state(current.get(), history=order_id) as s:
        o = lookup(s, order_id)
        require(stage(o).status in ["PLACED", "ACCEPTED"], "ORDER_NOT_CANCELLABLE: Window closed")
        o["cancelled_at"] = time.time()
        o["status"] = "CANCELLED"
        return stage(o)
