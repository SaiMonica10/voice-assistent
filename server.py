"""
server.py — starts JARVIS: the web UI (http://HOST:PORT), the microphone
loop, and background services.

Run:  python server.py

The web UI connects over a WebSocket at /ws. It receives every event from the
event bus and can send {"type": "user_text", "text": "..."} to talk to JARVIS.
A phone app or any other client can use the same protocol.
"""

import asyncio
import json
import logging
import secrets
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import config
from core import log as logging_setup

logging_setup.setup()
config.validate_config()

import uvicorn  # noqa: E402
from fastapi import FastAPI, WebSocket, WebSocketDisconnect  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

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


def _authorized(token: str | None) -> bool:
    return not config.ACCESS_TOKEN or secrets.compare_digest(token or "", config.ACCESS_TOKEN)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    if not _authorized(ws.query_params.get("token")):
        await ws.close(code=4401)
        return
    await ws.accept()
    for event in bus.snapshot():
        await ws.send_text(json.dumps(event))
    clients.add(ws)
    try:
        while True:
            try:
                data = json.loads(await ws.receive_text())
            except json.JSONDecodeError:
                continue
            if data.get("type") == "user_text" and assistant is not None:
                # handle() blocks (LLM + speech), so run it off the event loop
                await asyncio.to_thread(assistant.handle, str(data.get("text", ""))[:2000])
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/")
def index():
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
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning")
