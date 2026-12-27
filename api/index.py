import asyncio
import httpx
import time
import os
from policies.intent import interpret
from policies.session import capture
from fastapi import Response
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from mcp.client.streamable_http import streamable_http_client
from mcp import ClientSession
from commerce import active_profile, mcp, current, cart, change, line, Qty, stage
from store import R, D, DATA, Profile, create, login, digest, key, transaction, state
from fastapi import HTTPException
from pydantic import BaseModel, Field
from urllib.parse import urlparse
import json
from agent import respond
from planner import plan_request, reconcile
from policies.intent import YES, NO
from policies.operations import Operation
from policies.messages import friendly
import dialogue
from starlette.concurrency import run_in_threadpool

remote = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async with mcp.session_manager.run():
        yield


app = FastAPI(lifespan=lifespan)


@app.get("/health/live", include_in_schema=False)
def live():
    return {"status": "alive"}


@app.get("/health/ready", include_in_schema=False)
def ready():
    try:
        with transaction(readonly=True) as sql:
            migrated = sql("SELECT 1 FROM migrations WHERE version=4").fetchone()
            count = sql("SELECT COUNT(*) FROM catalogue").fetchone()[0]
            sql("SELECT id FROM orders LIMIT 0")
            if migrated and count == len(D) + len(R):
                return {"status": "ready", "schema": 4, "records": count}
    except Exception:
        pass
    return JSONResponse({"status": "unavailable"}, 503)


def validate(t):
    with state(t, readonly=True, history=None):
        pass


class Auth:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and (
            scope["path"].rstrip("/") == "/mcp"
            or scope["path"].startswith("/api/")
            and scope["path"] not in ["/api/eval/token", "/api/signup", "/api/login", "/api/join"]
        ):
            headers = Request(scope).headers
            origin = headers.get("origin")
            if origin and urlparse(origin).netloc != headers.get("host"):
                return await JSONResponse({"detail": "Invalid origin"}, 403)(scope, receive, send)
            a = headers.get("authorization", "")
            token = a[7:] if a.lower().startswith("bearer ") else ""
            if not a and scope["path"].startswith("/api/"):
                token = Request(scope).cookies.get("twiggy", "")
                if token and scope["method"] != "GET" and headers.get("x-twiggy") != "1":
                    return await JSONResponse({"detail": "Missing browser header"}, 403)(
                        scope, receive, send
                    )
            try:
                await run_in_threadpool(validate, token)
            except HTTPException:
                return await JSONResponse(
                    {"detail": "Unauthorized"},
                    401,
                    headers={"WWW-Authenticate": "Bearer"},
                )(scope, receive, send)
            current.set(token)
        await self.app(scope, receive, send)


app.add_middleware(Auth)


class Credentials(BaseModel):
    email: str = Field(pattern=r"^[^ @]+@[^ @]+\.[^ @]+$", max_length=200)
    password: str = Field(min_length=8, max_length=128)


class Signup(Credentials):
    profile: Profile


@app.post("/api/eval/token")
def issue(p: Profile):
    return create(p)


@app.post("/api/signup")
def signup(x: Signup, request: Request, response: Response):
    return web_auth(request, response, create(x.profile, x.email.lower(), x.password))


def web_auth(request, response, data):
    if request.headers.get("x-twiggy") == "1":
        response.set_cookie(
            "twiggy",
            data["token"],
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https" or bool(os.getenv("VERCEL")),
            max_age=86400,
        )
        return {"authenticated": True}
    return data


@app.post("/api/login")
def signin(x: Credentials, request: Request, response: Response):
    return web_auth(request, response, login(x.email.lower(), x.password))


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie("twiggy")
    with state(current.get(), history=None) as s:
        s.update(pending=None, link=None)
    with transaction() as sql:
        sql("UPDATE users SET expires=0 WHERE token=?", digest(current.get()))


@app.get("/api/me")
def me():
    with state(current.get(), readonly=True, history="recent") as s:
        return dict(
            profile=s["profile"],
            revision=s.get("revision", 0),
            restrictions={
                **s.get("restrictions", {}),
                "avoid": active_profile(s)["allergens"],
                "excluded": active_profile(s)["excluded"],
            },
            safety=s.get("safety", {}),
            cart=cart(s),
            orders=[stage(o) for o in reversed(list(s["orders"].values()))][:10],
        )


@app.put("/api/me")
def update(p: Profile, reset_session: bool = False):
    with state(current.get(), history=None) as s:
        s.update(
            profile=p.model_dump(),
            items={},
            pending=None,
            link=None,
            restrictions={},
            profile_rev=s.get("profile_rev", 0) + 1,
            safety={} if reset_session else s.get("safety", {}),
        )
    return p


@app.post("/api/share")
def share(revoke: bool = False):
    with state(current.get(), history=None) as s:
        s["link"] = None if revoke else key()
        s["invite_expiry"] = time.time() + 1800
        return {"link": s["link"]}


class Join(BaseModel):
    link: str
    dish_id: str | None = None
    quantity: Qty = 1
    participant: Profile | None = None
    participant_id: str | None = Field(None, max_length=80)


@app.post("/api/join")
def join(x: Join):
    with state(x.link, True, history=None) as s:
        guest = x.participant.model_dump() if x.participant else None

        def fits(d):
            if not guest:
                return True
            return (
                line({**guest, "city": s["profile"]["city"]}, d)["eligible"]
                and d["price"] * x.quantity <= guest["budget"]
            )

        if x.dish_id:
            if x.dish_id not in D or not fits(D[x.dish_id]):
                raise HTTPException(400, "Guest restrictions conflict")
            try:
                change(s, x.dish_id, x.quantity, "add")
                if x.participant_id:
                    contributions = s.setdefault("contributions", {})
                    rows = contributions.setdefault(digest(x.participant_id), {})
                    rows[x.dish_id] = rows.get(x.dish_id, 0) + x.quantity
            except ValueError as e:
                raise HTTPException(400, str(e))
            return {"added": True}
        remaining = cart(s).budget - cart(s).total
        rid = D[next(iter(s["items"]))]["restaurant_id"] if s["items"] else None
        return [
            dict(
                id=d["id"],
                name=d["name"],
                restaurant=R[d["restaurant_id"]]["name"],
                price=d["price"],
                allergens=d["allergens"],
                diet=d["veg_type"],
            )
            for d in D.values()
            if fits(d)
            and d["price"] <= remaining
            and (not rid or rid == d["restaurant_id"])
            and line(active_profile(s), d)["eligible"]
        ]


@asynccontextmanager
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        headers={"Authorization": "Bearer " + current.get()},
    ) as h:
        async with streamable_http_client("http://localhost/mcp", http_client=h) as (
            r,
            w,
            _,
        ):
            async with ClientSession(r, w) as c:
                await c.initialize()
                yield c


@app.post("/api/tools/{name}")
async def tool(name: str, args: dict):
    async with client() as c:
        result = await c.call_tool(name, args)
        if result.isError:
            return JSONResponse({"detail": result.content[0].text}, 400)
        return result.structuredContent


@app.post("/api/gemini/check")
async def check_planner():
    # Exercise the same schema as chat without sharing a real profile or touching the cart.
    from types import SimpleNamespace

    events: list[dict] = []

    async def collect(event):
        events.append(event)

    await plan_request(
        "Find a dosa", dict(profile={"city": "Bengaluru"}, cart=SimpleNamespace(items=[])), collect
    )
    last = events[-1]
    return {"ok": "planned" in last, "model": last.get("planned"), "detail": last.get("detail")}


class Chat(BaseModel):
    request_id: str | None = Field(None, min_length=12, max_length=80)
    text: str = Field(min_length=1, max_length=500)
    confirmation_id: str | None = None


@app.post("/api/chat")
async def chat(x: Chat):
    intent = interpret(x.text)
    removed = await run_in_threadpool(capture, intent, x.request_id)
    info = await run_in_threadpool(me)
    info["intent"] = intent
    info["action"] = await run_in_threadpool(dialogue.take)
    queue: asyncio.Queue[dict | None] = asyncio.Queue()

    emit = queue.put

    async def work():
        try:
            await queue.put({"progress": "received"})
            await queue.put({"progress": "interpreted", "action": intent.action})
            if (
                os.getenv("GEMINI_API_KEY")
                and intent.text not in YES | NO
                and not intent.unresolved
                and intent.operation not in {Operation.UNDO, Operation.QUOTE, Operation.HOLD}
                and intent.action not in {"cancel", "track", "decline"}
            ):
                plan = await plan_request(intent.text, info, emit)
                reconcile(intent, plan)
                info["plan"] = plan
                info["removed"] = await run_in_threadpool(capture, intent, None)
                updated = await run_in_threadpool(me)
                if info["revision"] != updated["revision"]:
                    info["action"] = None
                    intent.unresolved.append(
                        "Your cart or restrictions changed. Which dish should I check now?"
                    )
                info.update(updated)
            async with client() as c:

                async def call(name, **args):
                    if (
                        intent.action == "decline"
                        or intent.operation in {Operation.HOLD, Operation.QUOTE, Operation.BROWSE}
                    ) and name in {
                        "add_to_cart",
                        "place_order",
                        "cancel_order",
                        "preview_order",
                    }:
                        raise ValueError("No action authorized")
                    await queue.put(
                        dict(
                            tool=name,
                            args={
                                k: v
                                for k, v in args.items()
                                if k
                                not in {
                                    "confirmation_id",
                                    "order_id",
                                    "limits",
                                    "exclude_allergens",
                                }
                            },
                        )
                    )
                    if name == "add_to_cart":
                        args["expected_revision"] = info["revision"]
                    started = time.monotonic()
                    res = await c.call_tool(name, args)
                    data = res.structuredContent or {}
                    count = len(data.get("restaurants", data.get("dishes", data.get("items", []))))
                    await queue.put(
                        dict(
                            completed=name,
                            ok=not res.isError,
                            ms=round((time.monotonic() - started) * 1000, 1),
                            count=count,
                            total=data.get("total"),
                        )
                    )
                    if res.isError:
                        raise ValueError(res.content[0].text)
                    return res.structuredContent

                try:
                    answer = await respond(x, info, call, emit)
                except ValueError as e:
                    answer = dict(text=friendly(str(e)), kind="blocked")
                action = answer.pop("_next", None)
                if action and not await run_in_threadpool(
                    dialogue.remember, info["revision"], action
                ):
                    answer = dict(
                        kind="blocked",
                        text="The cart changed while I was looking. Please review it.",
                    )
                if removed or info.get("removed"):
                    answer["text"] = "Removed conflicting items from your cart. " + answer["text"]
                await queue.put({"progress": answer["kind"]})
                await queue.put(dict(final=answer))
        except Exception:
            import logging

            logging.exception("Chat failed")
            await queue.put(
                dict(
                    final=dict(
                        text="Service unavailable. Check cart before retrying.",
                        kind="error",
                    )
                )
            )
        finally:
            await queue.put(None)

    async def stream():
        task = asyncio.create_task(work())
        try:
            while (event := await queue.get()) is not None:
                yield json.dumps(event) + "\n"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.get("/api/events")
async def events():
    async def stream():
        last = ""
        for _ in range(25):
            try:
                snapshot = await run_in_threadpool(me)
            except HTTPException:
                return
            data = json.dumps(
                snapshot,
                default=lambda m: m.model_dump(),
                ensure_ascii=False,
            )
            if data != last:
                yield "data: " + data + "\n\n"
                last = data
            await asyncio.sleep(2)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"}
    )


WEB = DATA.parent / "web"


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


app.mount("/web", StaticFiles(directory=WEB))
app.mount("/", remote)
