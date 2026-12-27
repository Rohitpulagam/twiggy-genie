"""Recognise food concepts without silently dropping unknown words."""

import re
from difflib import get_close_matches
from .allergens import NAMES
from .numbers import digits

ALIASES = {
    "dosai": "dosa",
    "dosae": "dosa",
    "biriyani": "biryani",
    "biryani": "biryani",
    "panneer": "paneer",
    "panir": "paneer",
    "idly": "idli",
    "daal": "dal",
    "anda": "egg",
    "pulaav": "pulao",
    "aloo": "aloo",
}
FILL = set(
    """order add get find show search buy please deliver give suggest choose want need like craving fetch recommend me my i am im have hungry looking for some any something anything nice yummy tasty delicious good great today now soon fresh light meal lunch dinner snack breakfast snacks food dish dishes kitchen restaurant restaurants option options choice choices compare list show tell can you could would lets we us a an the and or but without with of on in at to by that this it is all no not except other than excluding don't do avoid skip absolutely instead allergy allergies allergic sick make makes cannot eat can't neither nor free under within below less more maximum max minimum min least most up budget price cost costing costs above over total entire each per person people friends persons portion portions servings rupee rupees bucks rs inr or time delivery arrive arrives arriving fast fastest cheapest cheaper affordable minutes minute mins hour hours hr before minutes prep preparation rating rated stars star level spice spicy mild hot less vegetarian veg nonveg jain eggetarian non vegan only higher better higher top high best side ready just really about around definitely get should must as well fits which are whatever they recommend how much what there available serves serving take worth pay have who options pick quick love contains contain containing suggest karta kar karo chahiye chaiye mujhe ek aur bhi chalega ke se kam andar alawa do mein tak rupe rupaye ka ki ko kuch hai hai bina nahi teekha tikha shakahari lana mangao lao dikhao dena dedo wala wali khana x please repeat usual previous same thing new different else another yet v orderings got delivery really prefer any today help could will below take don t haven don’t meal right extra if entire stays provided goes exceeds spend put popular best local nearby around bhi now want am pm aap under have ensure limit limited allergy intolerance products protein choose simply need request having hi hello later first second third next last than""".split()
)


def concepts(t, v, vocab):
    text = digits(t.replace("i'm", "i am"))
    if v.avoid:
        text = re.sub(
            r"\b(?:react(?:s|ed)?|badly|poorly|adversely|tolerate|digest|handle|consume|"
            r"sensitive|sensitivity|reaction|unable|hives|rash|swelling|causes?|gives?)\b",
            " ",
            text,
        )
    if v.restaurant:
        text = text.split(" from ")[0]
    if v.cuisine:
        text = text.replace(v.cuisine.lower().rstrip("s"), " ")
    text = re.sub(
        r"\b(?:no more than|not spicy|low spice|less spicy|non[- ]veg|highly rated)\b", " ", text
    )
    if v.avoid:
        text = re.sub(
            NAMES,
            lambda m: (
                " "
                if m[0] not in ("egg", "eggs", "peanut") or m[0].rstrip("s") in v.avoid
                else m[0]
            ),
            text,
        )
    words = []
    for w in re.findall("[a-z]+", text):
        if w in FILL or w in v.excluded or w.removesuffix("s") in v.excluded:
            continue
        if w.endswith("s") and w[:-1] in vocab:
            w = w[:-1]
        w = ALIASES.get(w, w)
        if w not in vocab and len(w) > 4:
            near = get_close_matches(w, sorted(vocab), n=2, cutoff=0.86)
            if len(near) == 1:
                w = near[0]
        if w not in words:
            words.append(w)
    return words


def matches(d, terms):
    words = set(re.findall("[a-z]+", d["name"].lower()))
    return all(w in words for w in terms)
