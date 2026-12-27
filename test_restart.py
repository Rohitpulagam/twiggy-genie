"""Restart the real API twice using isolated local storage and a free TCP port."""

import os
import subprocess
import sys
import tempfile
import time
import socket
import json
from contextlib import contextmanager
import httpx


@contextmanager
def running(env):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    p = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api.index:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "error",
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=15) as h:
            for _ in range(100):
                if p.poll() is not None:
                    raise RuntimeError("Server failed to start")
                try:
                    if h.get("/health/ready").is_success:
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(0.1)
            else:
                raise TimeoutError("Readiness timeout")
            yield h
    finally:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def chat(h, text, **kw):
    return json.loads(
        h.post("/api/chat", json=dict(text=text, **kw)).raise_for_status().text.splitlines()[-1]
    )["final"]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, DB_FILE=os.path.join(tmp, "test.db"))
        for var in ["DATABASE_URL", "GEMINI_API_KEY", "VERCEL"]:
            env.pop(var, None)
        subprocess.run([sys.executable, "store.py"], env=env, check=True)
        with running(env) as h:
            token = (
                h.post("/api/eval/token", json=dict(city="Bengaluru", diet="veg"))
                .raise_for_status()
                .json()["token"]
            )
            h.headers["Authorization"] = "Bearer " + token
            options = chat(h, "compare dosas")
            assert options["kind"] == "options"
        with running(env) as h:
            h.headers["Authorization"] = "Bearer " + token
            result = chat(h, "second")
            assert result["cart"]["items"][0]["id"] == options["choices"][1]["id"]
            cid = result["confirmation_id"]
            order = chat(h, "yes", confirmation_id=cid)
            assert order["kind"] == "placed"
        with running(env) as h:
            h.headers["Authorization"] = "Bearer " + token
            assert chat(h, "yes", confirmation_id=cid)["kind"] == "blocked"
            orders = h.get("/api/me").json()["orders"]
            assert len(orders) == 1 and orders[0]["order_id"] == order["order"]["order_id"]
        print("Two restarts preserved follow-up choices, order ownership and replay rejection")
