"""Exercise failed migration rollback, successful retry and restart on private SQLite."""

import tempfile
import os
import json
from pathlib import Path
import store
from api.index import ready, live

with tempfile.TemporaryDirectory() as tmp:
    store.URL = None
    os.environ["DB_FILE"] = str(Path(tmp) / "upgrade.db")
    assert live()["status"] == "alive" and ready().status_code == 503
    receipt = {
        "order_id": "legacy",
        "created": 123,
        "status": "DELIVERED",
        "cart": {"items": []},
    }
    user = {
        "profile": {"city": "Pune"},
        "items": {"D0101": 1},
        "orders": {"legacy": receipt},
    }
    with store.transaction() as sql:
        sql(
            "CREATE TABLE users(uid TEXT PRIMARY KEY,email TEXT UNIQUE,password TEXT,token TEXT UNIQUE NOT NULL,expires BIGINT NOT NULL,body TEXT NOT NULL,share TEXT UNIQUE)"
        )
        sql(
            "INSERT INTO users VALUES('owner',NULL,NULL,?,9999999999,?,NULL)",
            store.digest("local-fixture"),
            json.dumps(user),
        )
        sql(
            "INSERT INTO users VALUES('broken',NULL,NULL,?,9999999999,?,NULL)",
            store.digest("bad-fixture"),
            json.dumps({"orders": {"wrong": receipt}}),
        )
    try:
        store.migrate()
    except ValueError as e:
        assert "Inconsistent legacy" in str(e)
    else:
        raise AssertionError("bad legacy order should abort migration")
    with store.transaction() as sql:
        assert json.loads(sql("SELECT body FROM users WHERE uid='owner'").fetchone()[0]) == user
        sql("DELETE FROM users WHERE uid='broken'")
    store.migrate()
    store.migrate()
    assert ready()["records"] == 3120
    with store.state("local-fixture", readonly=True) as s:
        assert s == user
    with store.transaction() as sql:
        assert sql("SELECT COUNT(*) FROM orders").fetchone()[0] == 1
        assert "orders" not in json.loads(sql("SELECT body FROM users").fetchone()[0])
    print("Readiness, V2 rollback, migration retry and idempotency passed")
