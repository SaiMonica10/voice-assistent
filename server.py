"""
server.py — starts JARVIS: the web UI (http://HOST:PORT), the microphone
loop, and background services.

Run:  python server.py

The web UI connects over a WebSocket at /ws. It receives every event from the
event bus and can send {"type": "user_text", "text": "..."} to talk to JARVIS.
A phone app or any other client can use the same protocol.

Security (see core/security.py): every browser signs in once with the access
token; WebSockets from other websites are refused; messages are rate limited;
pages carry strict browser security headers; files JARVIS creates (database,
logs, token) are readable by your user only.
"""

import asyncio
import json
import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

os.umask(0o077)   # everything JARVIS writes (db, logs, tokens) is private to this user

import config  # noqa: E402
from core import log as logging_setup  # noqa: E402

logging_setup.setup()
config.validate_config()

import uvicorn  # noqa: E402
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from core import security  # noqa: E402
from core.assistant import Assistant  # noqa: E402
from core.events import bus  # noqa: E402
from services import reminders  # noqa: E402

log = logging.getLogger(__name__)

FRONTEND = Path(__file__).parent / "frontend"
assistant: Assistant | None = None
threads: dict[str, threading.Thread] = {}


def _start_assistant():
    assistant.greet()
    if config.VOICE_INPUT:
        from voice import loop as voice_loop
        try:
            voice_loop.run(assistant)
        except Exception as e:
            log.warning(f"⚠️  Voice input unavailable ({e}). Use the web UI to type instead.", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global assistant
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    unsubscribe = bus.subscribe(lambda event: loop.call_soon_threadsafe(queue.put_nowait, event))
    broadcaster = asyncio.create_task(_broadcast(queue))

    security.access_token()   # create it now if needed, not on the first request
    assistant = Assistant()
    threads["assistant"] = threading.Thread(target=_start_assistant, name="assistant", daemon=True)
    threads["reminders"] = threading.Thread(target=reminders.run, args=(assistant,), name="reminders", daemon=True)
    for thread in threads.values():
        thread.start()

    yield
    unsubscribe()
    broadcaster.cancel()


app = FastAPI(lifespan=lifespan)
clients: set[WebSocket] = set()


async def _broadcast(queue: asyncio.Queue):
    while True:
        message = json.dumps(await queue.get())
        for ws in list(clients):
            try:
                await ws.send_text(message)
            except Exception:
                clients.discard(ws)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.update(security.security_headers(request.headers.get("host", "")))
    return response


def _client(conn) -> str:
    return conn.client.host if conn.client else "unknown"


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    host = ws.headers.get("host")
    if not security.origin_allowed(ws.headers.get("origin"), host):
        log.warning(f"🚫 Refused WebSocket from another website ({ws.headers.get('origin')}) via {_client(ws)}")
        await ws.close(code=4403)
        return
    if not (security.session_valid(ws.cookies.get(security.COOKIE_NAME))
            or security.bearer_valid(ws.headers.get("authorization"))):
        log.warning(f"🚫 Refused WebSocket without a valid sign-in from {_client(ws)}")
        await ws.close(code=4401)
        return

    await ws.accept()
    for event in bus.snapshot():
        await ws.send_text(json.dumps(event))
    clients.add(ws)
    limiter = security.RateLimiter(config.MAX_MESSAGES_PER_MINUTE)
    try:
        while True:
            try:
                data = json.loads(await ws.receive_text())
            except (json.JSONDecodeError, KeyError):   # KeyError: a binary frame
                continue
            if not isinstance(data, dict) or data.get("type") != "user_text" or assistant is None:
                continue
            if not limiter.allow():
                log.warning(f"🚫 Rate limit hit by {_client(ws)}")
                await ws.send_text(json.dumps({
                    "type": "message", "role": "jarvis",
                    "text": "That's a lot of messages at once. Give me a minute.",
                }))
                continue
            # handle() blocks (LLM + speech), so run it off the event loop
            await asyncio.to_thread(assistant.handle, str(data.get("text", ""))[:2000])
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")

_SIGN_IN_NEEDED = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>JARVIS: sign in</title></head>
<body><h1>Sign in to JARVIS</h1>
<p>Open your sign-in link once on this device. To see it, run this on the Mac:</p>
<pre>python -m core.security</pre></body></html>"""


@app.get("/")
def index(request: Request, token: str | None = None):
    if token is not None:
        if not security.token_valid(token):
            log.warning(f"🚫 Wrong sign-in token from {_client(request)}")
            return HTMLResponse(_SIGN_IN_NEEDED, status_code=401)
        # Remember this browser, then reload without the token in the address bar
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            security.COOKIE_NAME, security.session_value(), max_age=security.COOKIE_MAX_AGE,
            httponly=True, samesite="lax", secure=security.is_https(request.headers, request.url.scheme),
        )
        log.info(f"🔑 Signed in a browser from {_client(request)}")
        return response
    if not security.session_valid(request.cookies.get(security.COOKIE_NAME)):
        return HTMLResponse(_SIGN_IN_NEEDED, status_code=401)
    return FileResponse(FRONTEND / "index.html")


@app.get("/health")
def health():
    """For monitoring: 200 while the server runs. Reveals nothing private."""
    return {
        "status": "ok",
        "assistant_ready": assistant is not None,
        "background": {name: t.is_alive() for name, t in threads.items()},
    }


if __name__ == "__main__":
    log.info(f"🌐 JARVIS UI: http://{'localhost' if config.HOST == '127.0.0.1' else config.HOST}:{config.PORT}")
    # Printed, not logged, so the token stays out of the log file
    print(f"🔑 First time in a browser? Sign in with: {security.sign_in_url()}")
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning", ws_max_size=64 * 1024)
