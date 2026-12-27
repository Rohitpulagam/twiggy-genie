"""Map natural-language exclusions to the catalogue's seven labels."""

import re

GROUPS = {
    "peanut": "peanut peanuts groundnut groundnuts ground_nut ground_nuts monkey_nut monkey_nuts moongfali mungfali moongphali mungphali moong_phali mung_phali moong_fali mung_fali मूंगफली मूँगफली",
    "tree_nut": "tree_nut tree_nuts treenuts cashew cashews almond almonds walnut walnuts pistachio pistachios",
    "egg": "egg eggs anda ande",
    "soy": "soy soya soybean soybeans soy_bean soy_beans",
    "dairy": "milk milk_products milk_protein dairy lactose whey casein caseinate",
    "gluten": "gluten wheat",
    "shellfish": "shellfish prawn prawns shrimp crab lobster",
    "nuts": "nut nuts",
}
ALIASES = {word.replace("_", " "): k for k, v in GROUPS.items() for word in v.split()}


def canonical(text: str) -> str:
    return re.sub(
        r"\bm(?:oo|u)ng[ _-]*ph?ali\b|\bm(?:oo|u)ng[ _-]*fali\b|मू[ंँ]गफली", "peanut", text.casefold()
    )


def normalize(a: str) -> str:
    term = " ".join(re.sub("[_-]", " ", canonical(a)).split())
    if term not in ALIASES:
        raise ValueError("UNVERIFIED_ALLERGEN: Unsupported allergen")
    return ALIASES[term]


NAMES = r"\b(?:" + "|".join(sorted(ALIASES, key=len, reverse=True)) + r")\b"
NEG = r"(?:no|without|except|avoid|excluding|bina|neither|allerg(?:ic|ies) to|can(?:not|.t) (?:eat|have)|don.t (?:add|want)|free of|other than|skip)"


def extract(t: str) -> tuple[list[str], str, bool]:
    text = canonical(t).replace("tree-nut", "tree nut").replace("ground-nut", "ground nut")
    medical = bool(
        re.search(
            r"anaphyla|hospital|dangerous|life.threatening|fatal|allerg|make[s]? me sick|intoleran|sensitiv(?:e|ity) to|"
            r"react(?:s|ed)? (?:badly |poorly |adversely )?to|reaction to|"
            r"(?:cannot|can.t|can not|unable to) (?:tolerate|digest|handle|consume)|"
            r"(?:gives? me|causes?) (?:hives|a rash|swelling)|doesn.t agree with me",
            text,
        )
    )
    # Unclassified mentions default to exclusions. Only explicit food names
    # can consume a label as a positive term, never a later warning clause.
    found = set()
    for m in re.finditer(NAMES, text):
        before = text[: m.start()].split(".")[-1]
        after = text[m.end() :]
        if (
            medical
            or not (
                (m[0] in {"egg", "anda"} and re.match(r" (?:fried rice|biryani)\b", after))
                or (m[0] == "peanut" and re.match(r" chikki\b", after))
                or (m[0] in {"prawn", "crab"} and re.match(r" (?:curry|masala)\b", after))
            )
            or re.search(r"\b" + NEG + r"\b[^.;]{0,70}$", before)
            or re.match(r"(?:[ -]free\b| nahi| ke alawa)", after)
        ):
            found.add(normalize(m[0]))
    if "nuts" in found:
        found = (found - {"nuts"}) | {"tree_nut", "peanut"}
    unknown = medical and not found
    for m in re.finditer(
        r"allerg(?:ic|ies) to ([^.;!?]+)|([a-z]+) (?:se )?allerg(?:y|ies)\b", text
    ):
        phrase = m[1] or m[2] or ""
        if phrase in ("a", "an", "have", "my", "food", "with") and found:
            continue
        if phrase == "products" and "dairy" in found:
            continue
        for chunk in re.split(r"\band\b|,|\bor\b", phrase):
            if re.match(r"\s*(?:order|find|show|get|i |give|want|please|under|no |within)", chunk):
                continue
            if chunk.strip() and not re.search(NAMES, chunk):
                unknown = True
    return sorted(found), text, unknown
