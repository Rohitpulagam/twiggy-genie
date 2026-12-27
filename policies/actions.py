"""Explicit prohibitions take precedence over a dish name or a model action."""

import re

NEGATED = re.compile(
    r"\b(?:do not|don'?t|never|please no|must not|should not|cannot|can't|avoid|stop|not)"
    r"\s+(?:(?:ever|actually|just|automatically|yet|please)\s+)*"
    r"(?:add(?:ing)?|put(?:ting)?|place|order(?:ing)?|checkout|buy|send|confirm|"
    r"remove|delete|cancel|swap|replace|change|touch|modify|update|increase|decrease|clear|submit)\b"
    r"|\b(?:add|order|place|remove|cancel|change)\b.{0,35}\b(?:mat|nahi)\s+(?:kar|karo|karna|kijiye)\b"
    r"|\bmat\s+(?:add|order|karna|karo|lagao|hatao)\b"
    r"|\b(?:no changes?|leave (?:the |my )?cart (?:alone|unchanged)|no checkout)\b"
)


def prohibited(text):
    return bool(NEGATED.search(text))


def unsupported_exclusion(text, aliases, vocab):
    # Menu words can be excluded from dish names. Ingredient absence cannot
    # be inferred from a name. Only explicit catalogue tags certify labels.
    for m in re.finditer(
        r"\b(?:without|allergic to|can't have|cannot have|bina|free of|avoid|no)\s+"
        r"(?:(?:any|some|the|added|traces of|a little)\s+)?"
        r"([a-z]+(?:\s+(?:and|or|nor)\s+[a-z]+)*)",
        text,
    ):
        if re.match(aliases, text[m.start(1) :]) and " " not in m[1]:
            continue
        for token in re.split(r"\s+(?:and|or|nor)\s+", m[1]):
            if token in {
                "more",
                "later",
                "spice",
                "confirmation",
                "dishes",
                "anything",
                "changes",
                "order",
                "ordering",
                "adding",
                "added",
                "add",
                "thanks",
                "please",
                "need",
                "nuts",
            }:
                continue
            if not re.fullmatch(aliases, token) and token.rstrip("s") not in vocab:
                return token
    return None
