from policies.allergens import normalize
import os
import json
import sqlite3
import secrets
import hashlib
import hmac
import math
import time
from contextlib import contextmanager
from pathlib import Path
from pydantic import (
    BaseModel,
    Field,
    StrictInt,
    model_validator,
    field_validator,
    ConfigDict,
)
from typing import Literal
from fastapi import HTTPException

DATA = Path(__file__).parent / "data"


def load(name):
    return {x["id"]: x for x in json.loads((DATA / (name + ".json")).read_text())}


R, D = load("restaurants"), load("dishes")
menus = {k: [d for d in D.values() if d["restaurant_id"] == k] for k in R}
cities = sorted({r["city"] for r in R.values()})
allergy = set(a for d in D.values() for a in d["allergens"])


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    city: str
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = []
    budget: StrictInt = Field(default=500, ge=0)
    address: str = Field(default="City centre", min_length=1, max_length=200)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @field_validator("city")
    @classmethod
    def canonical_city(cls, v):
        return {"bangalore": "Bengaluru", "new delhi": "Delhi"}.get(
            v.strip().lower(), v.strip().title()
        )

    @field_validator("allergens")
    @classmethod
    def clean(cls, v):
        s = {normalize(a) for a in v}
        return sorted((s - {"nuts"}) | ({"peanut", "tree_nut"} if "nuts" in s else set()))

    @model_validator(mode="after")
    def check(self):
        if self.city not in cities or (self.lat is None) != (self.lng is None):
            raise ValueError("Invalid city or coordinates")
        return self


URL = os.getenv("DATABASE_URL")


@contextmanager
def transaction(readonly=False):
    if URL:
        import psycopg

        db = psycopg.connect(URL, prepare_threshold=None, connect_timeout=5)
    else:
        if os.getenv("VERCEL"):
            raise RuntimeError("DATABASE_URL required")
        db = sqlite3.connect(os.getenv("DB_FILE", "local.db"), timeout=15)
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
    try:
        yield lambda q, *args: db.execute(q.replace("?", "%s") if URL else q, args)
        db.commit()
    finally:
        db.close()


def migrate():
    with transaction() as sql:
        sql(
            "CREATE TABLE IF NOT EXISTS users(uid TEXT PRIMARY KEY,email TEXT UNIQUE,password TEXT,token TEXT UNIQUE NOT NULL,expires BIGINT NOT NULL,body TEXT NOT NULL,share TEXT UNIQUE)"
        )
        sql("CREATE TABLE IF NOT EXISTS catalogue(id TEXT PRIMARY KEY,record TEXT NOT NULL)")
        sql(
            "CREATE TABLE IF NOT EXISTS login_attempts(owner TEXT PRIMARY KEY REFERENCES users(uid) ON DELETE CASCADE, failures INTEGER NOT NULL, until_time BIGINT NOT NULL)"
        )
        sql(
            "CREATE TABLE IF NOT EXISTS migrations(version INTEGER PRIMARY KEY, applied BIGINT NOT NULL)"
        )
        sql(
            "CREATE TABLE IF NOT EXISTS orders(owner TEXT NOT NULL REFERENCES users(uid) ON DELETE CASCADE, id TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, snapshot TEXT NOT NULL, PRIMARY KEY(owner,id))"
        )
        sql("CREATE INDEX IF NOT EXISTS orders_by_time ON orders(owner,created DESC)")
        if not sql("SELECT 1 FROM migrations WHERE version=3").fetchone():
            for owner, body in sql("SELECT uid,body FROM users").fetchall():
                user = json.loads(body)
                legacy = user.pop("orders", {})
                for oid, order in legacy.items():
                    if order["order_id"] != oid:
                        raise ValueError("Inconsistent legacy order")
                    sql(
                        "INSERT INTO orders VALUES(?,?,?,?)",
                        owner,
                        oid,
                        order["created"],
                        json.dumps(order),
                    )
                sql("UPDATE users SET body=? WHERE uid=?", json.dumps(user), owner)
            sql("INSERT INTO migrations VALUES(3,?)", int(time.time()))
        sql(
            "CREATE TABLE IF NOT EXISTS chat_requests(owner TEXT NOT NULL REFERENCES users(uid) ON DELETE CASCADE,request_id TEXT NOT NULL,created BIGINT NOT NULL, PRIMARY KEY(owner,request_id))"
        )
        sql("INSERT INTO migrations VALUES (4,?) ON CONFLICT DO NOTHING", int(time.time()))
        for k, x in {**R, **D}.items():
            sql(
                "INSERT INTO catalogue VALUES(?,?) ON CONFLICT(id) DO UPDATE SET record=excluded.record",
                k,
                json.dumps(x),
            )
        if {k: json.loads(v) for k, v in sql("SELECT * FROM catalogue")} != {**R, **D}:
            raise RuntimeError("Catalogue verification failed")


def key():
    return secrets.token_urlsafe(32)


def digest(x):
    return hashlib.sha256(x.encode()).hexdigest()


def password(p, s):
    return hashlib.scrypt(p.encode(), salt=s.encode(), n=16384, r=8, p=1).hex()


def create(p, email=None, pw=None):
    u, t = key(), key()
    body = dict(profile=p.model_dump(), items={}, pending=None)
    with transaction() as sql:
        if not sql(
            "INSERT INTO users VALUES(?,?,?,?,?,?,NULL) ON CONFLICT DO NOTHING",
            u,
            email,
            password(pw, u) if pw else None,
            digest(t),
            int(time.time()) + 86400,
            json.dumps(body),
        ).rowcount:
            raise HTTPException(409, "Email already registered")
    return {"token": t}


def login(email, pw):
    now = int(time.time())
    with transaction() as sql:
        row = sql(
            "SELECT uid,password FROM users WHERE email=?" + (" FOR UPDATE" if URL else ""),
            email,
        ).fetchone()
        if not row:
            password(pw, "unknown-user")
            raise HTTPException(401, "Invalid login")
        uid, hashed = row
        record = sql("SELECT failures,until_time FROM login_attempts WHERE owner=?", uid).fetchone()
        failures, until = record if record and record[1] > now else (0, now + 60)
        if failures >= 6:
            raise HTTPException(
                429,
                "Too many login attempts. Try again shortly.",
                headers={"Retry-After": str(until - now)},
            )
        if hmac.compare_digest(hashed, password(pw, uid)):
            t = key()
            sql("DELETE FROM login_attempts WHERE owner=?", uid)
            sql(
                "UPDATE users SET token=?,expires=? WHERE uid=?",
                digest(t),
                now + 86400,
                uid,
            )
            return {"token": t}
        sql(
            "INSERT INTO login_attempts VALUES(?,?,?) ON CONFLICT(owner) DO UPDATE SET failures=excluded.failures,until_time=excluded.until_time",
            uid,
            failures + 1,
            until,
        )
    # Raise after committing the failure counter.
    raise HTTPException(401, "Invalid login")


@contextmanager
def state(t, guest=False, *, readonly=False, history="all"):
    """Load only the order snapshots needed by this operation, under the owner lock."""
    with transaction(readonly) as sql:
        where = "share=?" if guest else "token=? AND expires>" + str(int(time.time()))
        row = sql(
            "SELECT uid,body FROM users WHERE "
            + where
            + (" FOR UPDATE" if URL and not readonly else ""),
            digest(t),
        ).fetchone()
        if not row:
            raise HTTPException(401, "Invalid or expired token")
        u, body = row
        s = json.loads(body)
        if "orders" in s:
            raise RuntimeError("Run python store.py to migrate legacy users")
        if guest and s.get("invite_expiry", 0) <= time.time():
            raise HTTPException(401, "Invitation expired")
        existing = {}
        if history is not None:
            q = "SELECT id,snapshot FROM orders WHERE owner=?"
            args = [u]
            if history == "recent":
                q += " ORDER BY created DESC LIMIT 10"
            elif history != "all":
                q += " AND id=?"
                args.append(history)
            existing = dict(sql(q, *args).fetchall())
            if history == "recent":
                existing = dict(reversed(list(existing.items())))
        s["orders"] = {k: json.loads(v) for k, v in existing.items()}
        yield s
        if readonly:
            return
        orders = s.pop("orders")
        changed = False
        for oid, order in orders.items():
            raw = json.dumps(order)
            if existing.get(oid) == raw:
                continue
            if order["order_id"] != oid:
                raise ValueError("Inconsistent order")
            changed = True
            if oid in existing:
                sql(
                    "UPDATE orders SET created=?,snapshot=? WHERE owner=? AND id=?",
                    order["created"],
                    raw,
                    u,
                    oid,
                )
            else:
                sql("INSERT INTO orders VALUES(?,?,?,?)", u, oid, order["created"], raw)
        before = json.loads(body)
        if changed or any(
            before.get(k) != s.get(k)
            for k in ("items", "profile", "restrictions", "safety", "profile_rev")
        ):
            s["revision"] = before.get("revision", 0) + 1
            s["dialogue"] = None
        if before == s:
            return
        sql(
            "UPDATE users SET body=?,share=? WHERE uid=?",
            json.dumps(s),
            digest(s["link"]) if s.get("link") else None,
            u,
        )


def allowed(p, d):
    return (
        (
            p["diet"] == "nonveg"
            or d["veg_type"] == "veg"
            or p["diet"] == "eggetarian"
            and d["veg_type"] == "egg"
        )
        and (p["diet"] != "jain" or d["jain_friendly"])
        and not set(p["allergens"]).intersection(d["allergens"])
    )


centres = {
    "Bengaluru": (12.9716, 77.5946),
    "Delhi": (28.6139, 77.209),
    "Hyderabad": (17.385, 78.487),
    "Mumbai": (19.076, 72.878),
    "Chennai": (13.083, 80.271),
    "Pune": (18.52, 73.857),
}


def eta(p, d):
    r = R[d["restaurant_id"]]
    a, b = centres[p["city"]] if p["lat"] is None else (p["lat"], p["lng"])
    x, y, z, w = map(math.radians, [a, b, r["lat"], r["lng"]])
    km = 12742 * math.asin(
        min(
            1,
            math.sqrt(
                math.sin((z - x) / 2) ** 2 + math.cos(x) * math.cos(z) * math.sin((w - y) / 2) ** 2
            ),
        )
    )
    return d["prep_minutes"] + math.ceil(km * 2.4)


if __name__ == "__main__":
    migrate()
