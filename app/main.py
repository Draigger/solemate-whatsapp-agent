import hmac
import json
import logging
import os
import threading
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import agent, store, whatsapp
from .llm import LLMError, from_env

load_dotenv()
log = logging.getLogger("solemate")
app = FastAPI(title="SoleMate")
STATIC = Path(__file__).parent.parent / "static"
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


@app.middleware("http")
async def only_webhook_is_public(request: Request, call_next):
    """A tunnel exposes the webhook to Meta. The simulator and team list stay on this computer."""
    if request.url.path != "/webhook" and request.url.hostname not in {"localhost", "127.0.0.1", "testserver"}:
        return PlainTextResponse("Not found", status_code=404)
    return await call_next(request)


class Chat(BaseModel):
    phone: str = Field(pattern=r"^\d{10}$")
    text: str = Field(min_length=1, max_length=2000, pattern=r"\S")


class Who(BaseModel):
    phone: str = Field(pattern=r"^\d{10}$")


@app.exception_handler(LLMError)
def friendly_error(_: Request, exc: LLMError):
    return JSONResponse({"detail": str(exc)}, status_code=502)


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/api/status")
def status():
    llm = from_env()
    return {"mode": llm.provider if llm else "demo", "model": llm.model if llm else "",
            "whatsapp": whatsapp.configured()}


@app.post("/api/chat")
def chat(c: Chat):
    key = f"sim:{c.phone}"
    with _locks[key]:
        return {"reply": agent.handle(from_env(), key, c.text.strip())}


@app.post("/api/reset")
def reset(w: Who):
    store.reset(f"sim:{w.phone}")
    return {"ok": True}


@app.get("/api/requests")
def requests():
    return store.requests()


@app.get("/webhook")
def verify(request: Request):
    q, token = request.query_params, os.getenv("WHATSAPP_VERIFY_TOKEN") or ""
    if token and q.get("hub.mode") == "subscribe" and hmac.compare_digest(
            q.get("hub.verify_token", "").encode(), token.encode()):
        return PlainTextResponse(q.get("hub.challenge", ""))
    return PlainTextResponse("Forbidden", status_code=403)


@app.post("/webhook")
async def receive(request: Request, tasks: BackgroundTasks):
    raw = await request.body()
    if not whatsapp.valid_signature(raw, request.headers.get("x-hub-signature-256", "")):
        return PlainTextResponse("Forbidden", status_code=403)
    try:
        messages = whatsapp.read(json.loads(raw))
    except (ValueError, AttributeError, TypeError):
        return PlainTextResponse("Bad request", status_code=400)
    for m in messages:
        if store.first_time(m["id"]):
            tasks.add_task(answer, m)
    return {"ok": True}


def answer(m: dict) -> None:
    phone = m["phone"]
    with _locks[phone]:
        if m["type"] == "text" and m["text"].strip():
            try:
                reply = agent.handle(from_env(), phone, m["text"].strip()[:2000])
            except LLMError as e:
                log.error("No reply from the model: %s", e)
                store.add_request(phone, f"The assistant was unavailable. Customer wrote: {m['text']}")
                reply = "Sorry, I am having trouble right now 🙏 Our team will get back to you in support hours (10 AM - 7 PM, Mon-Sat)."
        elif m["type"] in {"image", "document"}:
            store.add_request(phone, "Customer sent a photo or file. Check it in WhatsApp.")
            reply = "Thank you, received 📷 Our team will check it and confirm here."
        elif m["type"] == "reaction":
            return
        else:
            reply = "I can read text messages for now 😊 Could you type that for me?"
        whatsapp.send(phone, reply)
