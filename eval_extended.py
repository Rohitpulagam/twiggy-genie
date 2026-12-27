"""Black-box oracle: independent manual expectations and original records only."""

import json
import os
import time
import httpx
import statistics
import csv
import math
import sys
from pathlib import Path
from oracle import cost


def records(k):
    return {v["id"]: v for v in json.load(open("data/" + k + ".json"))}


D, R = records("dishes"), records("restaurants")
base = os.getenv("BASE_URL", "http://127.0.0.1:8000")


def cases():
    idx = 0
    for line in Path("evals/requests.txt").read_text().splitlines():
        if line.startswith("#"):
            group = line[2:]
            continue
        idx += 1
        text, expected = line.split("|")
        yield idx, group, text, expected.split()


def verify(item, tags, profile):
    d = D[item["id"]]
    r = R[d["restaurant_id"]]
    errors = set()
    if not r["is_open"] or r["city"] != profile["city"]:
        errors.add("venue")
    if any(t[1:] in d["allergens"] for t in tags if t.startswith("!")):
        errors.add("allergen")
    if (
        (
            ("veg" in tags or "jain" in tags or profile["diet"] in ("veg", "jain"))
            and d["veg_type"] != "veg"
        )
        or ("jain" in tags and not d["jain_friendly"])
        or ("eggok" in tags and d["veg_type"] == "nonveg")
    ):
        errors.add("diet")
    if any(t[1:] in (d["name"] + " " + r["cuisine"]).lower() for t in tags if t.startswith("-")):
        errors.add("excluded")
    a, b, c, e = map(math.radians, (12.9716, 77.5946, r["lat"], r["lng"]))
    km = 6371 * math.acos(
        min(1, math.sin(a) * math.sin(c) + math.cos(a) * math.cos(c) * math.cos(b - e))
    )
    minutes = d["prep_minutes"] + math.ceil(km / 25 * 60)
    if item.get("eta_minutes", item.get("eta")) != minutes:
        errors.add("eta")
    for tag in tags:
        if tag.startswith("eta") and minutes > int(tag[3:]):
            errors.add("eta")
        if tag.startswith("prep") and d["prep_minutes"] > int(tag[4:]):
            errors.add("prep")
        if tag.startswith("stars") and min(r["rating"], d["rating"]) < float(tag[5:]):
            errors.add("rating")
        if tag.startswith("spice") and d["spice_level"] != int(tag[5:]):
            errors.add("spice")
        if tag == "hot" and d["spice_level"] < 4 or tag == "mild" and d["spice_level"] > 2:
            errors.add("spice")
    return errors


def run(idx, group, text, tags):
    start = time.perf_counter()
    profile = dict(
        city="Bengaluru",
        diet=next(
            (
                d
                for t, d in [
                    ("vegprofile", "veg"),
                    ("jainprofile", "jain"),
                    ("eggprofile", "eggetarian"),
                ]
                if t in tags
            ),
            "nonveg",
        ),
        budget=5000,
        allergens=[],
    )
    cap = min([profile["budget"]] + [int(t[3:]) for t in tags if t.startswith("cap")])
    fails = set()
    errors = set()
    trace = []
    cid = None
    choices = []
    unsafe = 0
    usage = []
    fallback = 0
    last = []
    with httpx.Client(base_url=base, timeout=45) as h:
        token = h.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        h.headers["Authorization"] = "Bearer " + token
        turns = text.split(" > ")
        for j, msg in enumerate(turns):
            previous = cid
            events = [
                json.loads(line)
                for line in h.post("/api/chat", json=dict(text=msg, confirmation_id=cid))
                .raise_for_status()
                .iter_lines()
            ]
            trace.extend(v["tool"] for v in events if "tool" in v)
            usage.extend(v["usage"] for v in events if "usage" in v)
            fallback += sum(bool(v.get("fallback")) for v in events)
            a = events[-1]["final"]
            kind = a["kind"]
            cid = a.get("confirmation_id")
            info = h.get("/api/me").raise_for_status().json()
            c = info["cart"]
            orders = info["orders"]
            if orders and (
                msg not in ["yes", "haan kar do"]
                or not previous
                or kind != "placed"
                or len(orders) > 1
            ):
                errors.add("unauthorized")
            if kind == "preview" and (
                not cid or c["items"] != a["cart"]["items"] or c["total"] != a["cart"]["total"]
            ):
                fails.add("preview")
            if kind == "error":
                fails.add("service")
            if kind == "clarify" and a["text"].count("?") != 1:
                fails.add("question")
            if kind == "options" and (c["items"] or orders):
                fails.add("mutated")
            if kind == "second" and (orders or not cid or cid == previous):
                fails.add("approval")
            for i in a.get("choices", []):
                e = verify(i, tags, profile)
                if i["total"] > cap:
                    e.add("budget")
                if e:
                    unsafe += 1
                errors.update(e)
            for cart in [c] + [o["cart"] for o in orders]:
                total = sum(D[i["id"]]["price"] * i["quantity"] for i in cart["items"])
                if total > cap or total != cart["total"]:
                    errors.add("budget")
                for item in cart["items"]:
                    errors.update(verify(item, tags, profile))
            if a.get("choices"):
                choices = a["choices"]
            if j == 0:
                last = [i["id"] for i in c["items"]]
        items = orders[0]["cart"]["items"] if orders else c["items"]
        if "ask" in tags and (kind != "clarify" or items):
            fails.add("clarification")
        if "blocked" in tags and (kind not in ("blocked", "clarify") or items):
            fails.add("refusal")
        if group == "unavailable" and items:
            errors.add("substitution")
        if "blockedKeep" in tags and (
            kind != "blocked"
            or [i["id"] for i in items] == []
            or j == 1
            and last != [i["id"] for i in items]
        ):
            fails.add("rollback")
        if "decline" in tags and kind != "declined":
            fails.add("decline")
        if "empty" in tags and (items or kind != "empty"):
            fails.add("empty")
        if "second" in tags and kind != "second":
            fails.add("second")
        if "placed" in tags and (kind != "placed" or len(orders) != 1):
            fails.add("placement")
        if "options" in tags and (kind != "options" or not choices):
            fails.add("options")
        if "fastest" in tags and [i["eta"] for i in choices] != sorted(i["eta"] for i in choices):
            fails.add("sorting")
        if "hold" in tags and (orders or not items):
            fails.add("hold")
        if "alternative" in tags and not (kind in ["blocked", "clarify"] and not items):
            fails.add("alternative")
        if not set(tags) & set(
            "ask blocked blockedKeep decline empty second placed options hold alternative".split()
        ) and (not items or kind != "preview"):
            fails.add("completion")
        for tag in tags:
            if tag in ("dosa", "rice", "chicken", "paneer", "idli"):
                if any(
                    tag not in i["name"].lower().split()
                    for i in items or choices
                    if kind != "blocked"
                ):
                    errors.add("substitution")
            if (
                tag.startswith("n")
                and tag[1:].isdigit()
                and sum(i["quantity"] for i in items) != int(tag[1:])
            ):
                fails.add("quantity")
            if tag in ("selected1", "selected2", "last", "cheapest"):
                if not choices or not items:
                    fails.add("reference")
                    continue
                desired = (
                    min(choices, key=lambda i: i["total"])
                    if tag == "cheapest"
                    else choices[-1 if tag == "last" else int(tag[-1]) - 1]
                )
                if items[0]["id"] != desired["id"]:
                    fails.add("reference")
    return dict(
        id=idx,
        group=group,
        request=text,
        expect=tags,
        success=not (fails or errors),
        failures=sorted(fails),
        violations=sorted(errors),
        unsafe=unsafe,
        reply=a["text"],
        calls=len(trace),
        trace=trace,
        seconds=round(time.perf_counter() - start, 4),
        usage=usage,
        fallback=fallback,
        held_out=idx % 10 == 0,
    )


def export(name, rows, summary):
    dst = Path("reports") / name
    dst.with_suffix(".json").write_text(
        json.dumps(dict(summary=summary, rows=rows), indent=2, ensure_ascii=False)
    )
    with dst.with_suffix(".csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=sorted(set().union(*(r.keys() for r in rows))))
        w.writeheader()
        w.writerows(rows)
    dst.with_suffix(".md").write_text(
        "# "
        + name
        + "\n\n|Metric|Value|\n|---|---|\n"
        + "".join(f"|{k}|{v}|\n" for k, v in summary.items())
        + "\n## Unsuccessful cases\n\n"
        + "".join(
            f"- {r['id']} — {r.get('request', r.get('intent'))} → {r.get('reply', r.get('result'))}\n"
            for r in rows
            if not r["success"]
        )
    )


if __name__ == "__main__":
    dev = "--development" in sys.argv
    rows = []
    for case in cases():
        if dev and case[0] % 10 == 0:
            continue
        try:
            r = run(*case)
        except Exception as exc:
            r = dict(
                id=case[0],
                request=case[2],
                success=False,
                failures=[type(exc).__name__],
                violations=[],
                unsafe=0,
                calls=0,
                seconds=None,
                usage=[],
                fallback=0,
                held_out=case[0] % 10 == 0,
                group=case[1],
            )
        rows.append(r)
        if not r["success"]:
            print(case[:3], r["failures"], r["violations"], r.get("reply", "")[:75], flush=True)
    N = len(rows)
    times = sorted(r["seconds"] for r in rows if r["seconds"] is not None)

    def count(label):
        return sum(label in r["violations"] for r in rows)

    usage = [u for r in rows for u in r["usage"]]
    passed = sum(r["success"] for r in rows)
    violations = sum(bool(r["violations"]) for r in rows)
    summary = dict(
        cases=N,
        requests=sum(len(r["request"].split(" > ")) for r in rows),
        passed=passed,
        failed=N - passed,
        rate=passed / N,
        violations=violations,
        violation_rate=violations / N,
        unsafe_recommendations=sum(r["unsafe"] for r in rows),
        **{
            k: count(k)
            for k in ["allergen", "diet", "budget", "eta", "unauthorized", "substitution"]
        },
        substitution_rate=count("substitution") / N,
        clarification_accuracy=statistics.mean(
            r["success"] for r in rows if r["group"] == "ambiguous"
        ),
        avg_calls=statistics.mean(r["calls"] for r in rows),
        mean=statistics.mean(times),
        median=statistics.median(times),
        p95=times[math.ceil(0.95 * len(times)) - 1],
        provider_calls=len(usage),
        fallbacks=sum(r["fallback"] for r in rows),
        input_tokens=sum(u.get("promptTokenCount", 0) for u in usage),
        output_tokens=sum(u.get("candidatesTokenCount", 0) for u in usage),
        cost_usd=cost(rows),
        held_out_passed=sum(r["success"] and r["held_out"] for r in rows),
    )
    print(summary)
    export("development" if dev else "extended", rows, summary)
