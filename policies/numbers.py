import re
from datetime import datetime, timedelta, timezone
from pydantic import BaseModel


class Numbers(BaseModel):
    amount: int | None = None
    strict: bool = False
    eta: int | None = None
    strict_eta: bool = False
    quantity: int | None = None
    people: int | None = None
    per_person: bool = False
    unit: int | None = None
    rating: float = 0
    spice: int | None = None
    prep: int | None = None
    distance: float | None = None
    issue: str = ""

    def cap(self) -> int | None:
        return (
            None
            if self.amount is None
            else (self.amount - int(self.strict))
            * ((self.people or self.quantity or 1) if self.per_person else 1)
        )

    def deadline(self) -> int | None:
        return None if self.eta is None else self.eta - int(self.strict_eta)


WORDS = {
    w: i
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
    )
}
WORDS.update(
    ek=1,
    do=2,
    teen=3,
    chaar=4,
    char=4,
    paanch=5,
    das=10,
    bees=20,
    tees=30,
    twenty=20,
    thirty=30,
    forty=40,
    fifty=50,
    sixty=60,
)


def digits(t: str) -> str:
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    t = re.sub(r"half an hour|half hour", "30 minutes", t)

    def convert(m: re.Match) -> str:
        words = m[0].split()
        if m[0] == "do" and re.match(r" (?:not|you|i|kar|please)\b", t[m.end() :]):
            return m[0]
        value = 0
        for w in words:
            if w in ("hundred", "sau"):
                value = max(1, value) * 100
            else:
                value += WORDS[w]
        return str(value)

    pattern = r"\b(?:" + "|".join(WORDS) + r"|hundred|sau)\b"
    return re.sub(pattern + "(?: +" + pattern + ")*", convert, t)


def parse(t: str) -> Numbers:
    v = Numbers()
    t = digits(t.casefold())
    t = re.sub(r"\bfrom [^,]*?\d+\b", " ", t)
    for m in re.finditer(r"(?<!\d)\d+(?:\.\d+)?", t):
        left = t[: m.start()].rstrip()
        right = t[m.end() :].lstrip()
        x = float(m[0])
        if len(m[0]) > 9:
            v.issue = "Please use smaller numerical values."
            continue
        n = int(x)
        if re.search(r"(?:rating|rated|stars?)\D{0,13}$", left) or re.match(
            r"stars?|rating|/5", right
        ):
            v.rating = max(x, v.rating)
            continue
        if re.match(r"km|kilomet", right):
            v.distance = x
            continue
        if re.search(r"spice(?: level)?$", left):
            v.spice = n
            continue
        if x != n or left.endswith("-"):
            v.issue = "Please use positive whole quantities and rupees."
            continue
        strict = bool(
            re.search(r"(?:under|less than|below|before)\s*(?:₹|rs\.?|inr)?$", left)
            or re.match("se kam", right)
        )
        if re.match(r"[ap]\.?m\b", right) and left.endswith("before") and 1 <= n <= 12:
            now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
            end = now.replace(
                hour=n % 12 + (12 if right[0] == "p" else 0), minute=0, second=0, microsecond=0
            )
            n = int((end - now).total_seconds() // 60)
            if n <= 0:
                v.issue = "That deadline has passed in India. Which time should I use?"
            right = "minutes"
            strict = False
        if re.match(r"(?:min(?:ute)?s?|hours?|hrs?)\b", right) or re.search(
            r"(?:deliver(?:y)? in|eta|delivery time of)$", left
        ):
            if right.startswith("h"):
                n *= 60
            if re.search("prep(?:aration)?(?: time)?(?: under| within| of)?$", left):
                v.prep = n - int(strict)
            elif v.eta is None or n - int(strict) < (v.deadline() or 0):
                v.eta = n
                v.strict_eta = strict
        elif re.search(
            r"(?:under|at most|below|within|up to|no more than|not above|max(?:imum)?|budget(?: is| of)?|less than|around|rs\.?|₹|inr|tak)\s*(?:₹|rs\.?|inr)?$",
            left,
        ) or re.match(
            r"(?:rupees?|bucks|inr|rs\b|rupaye|ke andar|tak|se kam|or less|each|per person)", right
        ):
            if re.search(r"(?:each|per item|per dish)\b", right[:20]):
                v.unit = n - int(strict)
            elif v.amount is None or n - int(strict) < v.amount - int(v.strict):
                v.amount = n
                v.strict = strict
                v.per_person = bool(re.search("per person|per head", right[:24]))
        elif re.match("people|persons|friends", right) or left.endswith("for"):
            v.people = n
        elif v.quantity is None:
            v.quantity = n
        elif n != v.quantity:
            v.issue = "Which single dish and quantity should I add first?"
    if v.quantity is None:
        v.quantity = v.people
    if v.quantity is not None and not 1 <= v.quantity <= 99:
        v.issue = "Quantity must be 1–99."
    return v
