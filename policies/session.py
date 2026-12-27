from commerce import active_profile, line, current
from store import state, D, transaction, digest
from fastapi import HTTPException
import time


def capture(intent, request_id):
    """Process tightening before any model, preview, reference or commerce tool."""
    if request_id:
        with transaction() as sql:
            sql("DELETE FROM chat_requests WHERE created<?", int(time.time()) - 86400)
            if not sql(
                "INSERT INTO chat_requests SELECT uid,?,? FROM users WHERE token=? ON CONFLICT DO NOTHING",
                request_id,
                int(time.time()),
                digest(current.get()),
            ).rowcount:
                raise HTTPException(
                    409, "Request already received. Refresh the cart before retrying."
                )
    with state(current.get(), history=None) as s:
        old = s.get("safety", {})
        new = dict(
            avoid=sorted(set(old.get("avoid", []) + intent.avoid)),
            excluded=sorted(set(old.get("excluded", []) + intent.excluded)),
            veg=old.get("veg", False) or intent.diet == "veg",
            jain=old.get("jain", False) or intent.diet == "jain",
            egg_only=old.get("egg_only", False) or intent.diet == "eggetarian",
        )
        removed = False
        if new != old and any(new.values()):
            s["safety"] = new
            s["pending"] = None
            p = active_profile(s)
            for k in list(s["items"]):
                if not line(p, D[k])["eligible"]:
                    del s["items"][k]
                    removed = True
        if intent.unresolved or intent.action == "decline":
            s["pending"] = None
        if removed and not s["items"]:
            s["restrictions"] = {}
        return removed
