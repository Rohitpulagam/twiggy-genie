import re
from typing import Literal
from pydantic import BaseModel, Field
from .numbers import Numbers, parse
from .actions import unsupported_exclusion
from .operations import Operation, classify
from .allergens import extract, NAMES
from store import D, R

DISH_WORDS = {w for d in D.values() for w in d["name"].lower().split()}
EXCLUSION_WORDS = DISH_WORDS | {w for r in R.values() for w in r["cuisine"].casefold().split()}


class ParsedIntent(BaseModel):
    operation: Operation = Operation.REQUEST
    action: Literal[
        "order", "compare", "edit", "swap", "confirm", "decline", "clarify", "track", "cancel"
    ] = "order"
    required: list[str] = []
    excluded: list[str] = []
    ingredients: list[str] = []
    cuisine: str = ""
    restaurant: str = ""
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None
    avoid: list[str] = []
    allergy_statement: bool = False
    numeric: Numbers
    spice_min: int = Field(default=1, ge=1, le=5)
    spice_max: int = Field(default=5, ge=1, le=5)
    substitution: bool = False
    language: str = "en"
    ambiguous: bool = False
    reference: str = ""
    confirmation: str = "none"
    source: list[str] = ["explicit"]
    unresolved: list[str] = []
    preferences: list[str] = []
    confidence: float = 1
    location: str = ""
    text: str = ""


YES = {
    "yes",
    "haan",
    "ha",
    "confirm",
    "place it",
    "place the order",
    "go ahead",
    "yes please",
    "haan kar do",
}
NO = {
    "no",
    "nahi",
    "nahin",
    "cancel that",
    "don't place the order",
    "do not place the order",
    "nahi chahiye",
    "not now",
}


def interpret(text: str) -> ParsedIntent:
    t = text.casefold().strip().replace("’", "'").rstrip("!.?")
    original = t
    operation = classify(t)
    t = re.sub(
        r"\bfor (?:me|my (?:friend|brother|sister|partner|dad|mom|mum|colleague)|the other person)\b",
        "",
        t,
    )
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(
        r"\b(?:only if|provided that) (?:it |the dish )?(?:costs?|is|arrives?|comes?)?\s*", " ", t
    )
    t = re.sub(r"\bnot more than\b", "no more than", t)
    t = re.sub(r"\bno later than\b", "within", t)
    avoid, t, unknown = extract(t)
    if operation == Operation.HOLD and t not in NO:
        return ParsedIntent(
            operation=operation,
            text=t,
            avoid=avoid,
            numeric=Numbers(),
            action="decline",
            confirmation="decline",
        )
    v = ParsedIntent(
        operation=operation, text=t, avoid=avoid, numeric=parse(t), allergy_statement="allerg" in t
    )
    if re.search(r"\b(?:only if|provided that|unless)\b", original):
        condition = re.split(r"\b(?:only if|provided that|unless)\b", original, 1)[1]
        if (
            "unless" in original
            or not re.search(r"\d|₹", condition)
            or (v.numeric.cap() is None and v.numeric.deadline() is None)
        ):
            v.unresolved.append(
                "I can't verify that condition. What price or time limit should I use?"
            )
    if re.search(r"\b(?:lactose|whey|casein|caseinate)\b", t):
        v.unresolved.append(
            "The menu only labels dairy. I've excluded dairy, but I can't verify that specific ingredient. Would you like options with no listed dairy?"
        )
    if unsupported_exclusion(t, NAMES, EXCLUSION_WORDS):
        v.unresolved.append(
            "I can't verify that ingredient from menu labels. Which alternative should I check?"
        )
    if unknown:
        v.unresolved.append(
            "I cannot verify that allergy from the menu labels. Which listed allergen should I exclude?"
        )
    if re.search(r"\b(onions?|garlic|sesame|vegan)\b", t):
        v.unresolved.append(
            "The menu cannot verify that ingredient. Can you choose a different request?"
        )
    if v.numeric.issue == "Which single dish and quantity should I add first?":
        from .basket import split_items, alternatives

        lines = split_items(t, v, DISH_WORDS)
        if alternatives(t, v, DISH_WORDS) or (
            len(lines) > 1 and all(1 <= n <= 99 for _, n in lines)
        ):
            v.numeric.issue = ""
            v.numeric.quantity = None
    if v.numeric.issue:
        v.unresolved.append(v.numeric.issue)
    if v.numeric.distance is not None:
        v.unresolved.append("I can filter by arrival time. What is your maximum ETA?")
    if t in YES:
        v.action = "confirm"
        v.confirmation = "approve"
    elif t in NO:
        v.action = "decline"
        v.confirmation = "decline"
    elif re.search(
        r"\b(compare|show|list|options|recommend|suggest|find|fastest|cheapest|choices|what can|how much)\b",
        t,
    ) and not t.startswith(("order", "add", "buy")):
        v.action = "compare"
    elif re.search("make it|make that|double|another|one more|ek aur", t):
        v.action = "edit"
    elif re.search("swap|replace|cheaper|less spicy", t):
        v.action = "swap"
    if re.search("mujhe|bina|chahiye|andar|nahi|kuch|teekha|rupaye|karo|haan", t):
        v.language = "hinglish"
    if "jain" in t:
        v.diet = "jain"
    elif "eggetarian" in t:
        v.diet = "eggetarian"
    elif re.search(r"\b(?:veg|vegetarian|shakahari)\b", re.sub("non[ -]veg", "nonveg", t)):
        v.diet = "veg"
    elif re.search("non[ -]?veg", t):
        v.diet = "nonveg"
    if re.search("not spicy|mild|kam teekha|no spice", t):
        v.spice_max = 2
    elif re.search("spicy|teekha|tikha", t) and "less spicy" not in t:
        v.spice_min = 4
    if v.numeric.spice is not None:
        if 1 <= v.numeric.spice <= 5:
            v.spice_min = v.spice_max = v.numeric.spice
        else:
            v.unresolved.append("Which spice level from 1 to 5?")
    t = re.sub(r"\b([a-z]+) ke alawa", r"except \1", t)
    t = re.sub(r"\b(no more than|not spicy|no spice)", " ", t)
    for match in re.finditer(
        r"\b(?:no|except|without|avoid|other than|don.t want|excluding|skip|not) (?:any |the )?([a-z]+(?: (?:or|and|nor) [a-z]+)*)",
        t,
    ):
        for term in re.split(" and | or | nor ", match[1]):
            if not re.fullmatch(NAMES, term) and term not in (
                "order",
                "sure",
                "above",
                "more",
                "want",
                "place",
                "add",
                "today",
                "with",
                "dishes",
            ):
                v.excluded.append(term.removesuffix("s"))
    v.preferences = [w for w in ("fastest", "cheapest", "light", "cheaper", "less spicy") if w in t]
    v.ambiguous = bool(v.unresolved)
    v.substitution = "instead" in t
    return v
