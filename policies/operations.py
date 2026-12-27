"""Classify the user's authority separately from extracting food and quantities."""

import re
from enum import Enum

from .actions import prohibited


class Operation(str, Enum):
    HOLD = "hold"
    QUOTE = "quote"
    BROWSE = "browse"
    UNDO = "undo"
    REQUEST = "request"


NEGATIVE = re.compile(
    r"\b(?:don'?t|do not|never|rather not|not asking|not going|not ready|shouldn'?t|"
    r"won'?t|wouldn'?t|should not|must not|no need|refrain from|avoid|stop)\b"
    r"[^.;!?]{0,64}?\b(?:add(?:ing)?|order(?:ing)?|put(?:ting)?|buy(?:ing)?|"
    r"plac(?:e|ing)|check ?out|chang(?:e|ing)|remov(?:e|ing)|delet(?:e|ing)|"
    r"updat(?:e|ing)|confirm(?:ing)?|swap(?:ping)?|cancel(?:ling)?|clear(?:ing)?)\b"
    r"|\b(?:no action|no orders?|no additions?|no edits?|just looking|changed my mind|leave .{1,35} as (?:it )?is|keep .{1,25} unchanged)\b"
)
HYPOTHETICAL = re.compile(
    r"\b(?:what (?:happens |would happen )?if|suppos(?:e|ing)|hypothetically|imagine|"
    r"if (?:i|we|you)|should (?:i|we)|would (?:it|that|two|three|doubling|tripling|adding|removing)|how much|how expensive|"
    r"how many|can (?:i|we) afford|estimate|quote|(?:price|cost) (?:of|for)|tell me the (?:price|total)|"
    r"what (?:is|would|will|does)|what's the (?:price|cost|total)|how long|"
    r"would .{1,35} cost|kitn[ae] (?:ka|hoga|padega))\b"
)
DISCOVERY = re.compile(
    r"\b(?:show|list|compare|recommend|suggest|find|display|check|search|options|"
    r"alternatives|just browsing|only looking|is there|are there|do you have|"
    r"available|tell me about|which|what are|what can|what do you)\b"
)


def classify(text):
    if prohibited(text) or NEGATIVE.search(text):
        return Operation.HOLD
    if re.fullmatch(
        r"(?:please )?(?:undo(?: that| it| last edit| last change)?|revert that|go back one step)",
        text,
    ):
        return Operation.UNDO
    if HYPOTHETICAL.search(text):
        return Operation.QUOTE
    if DISCOVERY.search(text) and not re.match(r"^(?:order|buy|add)\b", text):
        return Operation.BROWSE
    return Operation.REQUEST


def estimate(intent, cart, terms):
    """Calculate a prospective line and cart total without changing the revision."""
    text = intent.text
    items = cart.items
    if not items:
        return None
    relevant = [i for i in items if terms <= set(re.findall("[a-z]+", i.name.lower()))]
    if len(relevant) == 1:
        line = relevant[0]
    elif terms:
        return None
    else:
        if "total" in text and intent.numeric.quantity is None:
            return f"Your current total is ₹{cart.total}. No changes made."
        return None
    qty = intent.numeric.quantity
    if re.search(r"\b(?:double|doubling|twice)\b", text):
        qty = 2 * line.quantity
    elif re.search(r"\b(?:triple|tripling)\b", text):
        qty = 3 * line.quantity
    elif re.search(r"\b(?:another|more|extra)\b", text) and "more than" not in text:
        qty = line.quantity + (qty or 1)
    elif re.search(r"\b(?:remove|removed|removing|delete|deleted)\b", text):
        qty = 0
    elif qty is None:
        qty = line.quantity
    total = cart.total + (qty - line.quantity) * line.price
    cap = intent.numeric.cap()
    maximum = min(cart.budget, cap) if cap is not None else cart.budget
    note = f" That exceeds ₹{maximum}." if total > maximum else f" Within ₹{maximum}."
    return (
        f"{qty} × {line.name} would cost ₹{qty * line.price}. "
        f"Cart total would be ₹{total}.{note} Current cart unchanged."
    )
