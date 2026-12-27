"""Construct a minimal V3 user/order database in a separate SQLite file."""

import os
import tempfile
import json
import store

with tempfile.TemporaryDirectory() as tmp:
    store.URL = None
    os.environ["DB_FILE"] = tmp + "/v3.db"
    before = dict(
        profile={"city": "Pune", "diet": "veg", "budget": 400, "allergens": []},
        items={"D0101": 1},
        pending=None,
    )
    with store.transaction() as sql:
        sql(
            "CREATE TABLE users(uid TEXT PRIMARY KEY,email TEXT UNIQUE,password TEXT,token TEXT UNIQUE NOT NULL,expires BIGINT NOT NULL,body TEXT NOT NULL,share TEXT UNIQUE)"
        )
        sql("CREATE TABLE migrations(version INTEGER PRIMARY KEY,applied BIGINT NOT NULL)")
        sql("INSERT INTO migrations VALUES(3,0)")
        sql(
            "CREATE TABLE orders(owner TEXT NOT NULL REFERENCES users(uid),id TEXT NOT NULL,created DOUBLE PRECISION NOT NULL,snapshot TEXT NOT NULL,PRIMARY KEY(owner,id))"
        )
        sql(
            "INSERT INTO users VALUES('u',NULL,NULL,?,9999999999,?,NULL)",
            store.digest("fixture"),
            json.dumps(before),
        )
        sql(
            "INSERT INTO orders VALUES('u','o',1,?)",
            json.dumps({"order_id": "o", "status": "DELIVERED", "created": 1}),
        )
    store.migrate()
    store.migrate()
    with store.state("fixture", readonly=True) as s:
        assert s.pop("orders")["o"]["status"] == "DELIVERED" and s == before
    with store.transaction() as sql:
        assert sql("SELECT COUNT(*) FROM migrations WHERE version=4").fetchone()[0] == 1
    print("V3 to V4 preserves the profile, active cart and order snapshot")
