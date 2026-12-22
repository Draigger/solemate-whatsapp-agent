"""WhatsApp Cloud API: check, read and answer messages."""
import hashlib
import hmac
import logging
import os

import httpx

from . import store

log = logging.getLogger("solemate")


def configured() -> bool:
    return all(os.getenv(k) for k in ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID",
                                      "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN"))


def valid_signature(raw: bytes, header: str) -> bool:
    secret = os.getenv("WHATSAPP_APP_SECRET") or ""
    if not secret:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode())


def read(payload: dict) -> list[dict]:
    """Pull customer messages out of a webhook. Delivery receipts have none."""
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for m in change.get("value", {}).get("messages", []):
                if m.get("id") and m.get("from"):
                    out.append({"id": m["id"], "phone": m["from"], "type": m.get("type", ""),
                                "text": (m.get("text") or {}).get("body", "")})
    return out


def send(phone: str, text: str) -> bool:
    if not store.use_quota(int(os.getenv("WHATSAPP_MONTHLY_LIMIT") or 950)):
        log.warning("Monthly WhatsApp limit reached. Reply not sent.")
        return False
    version = os.getenv("WHATSAPP_API_VERSION") or "v26.0"
    try:
        r = httpx.post(f"https://graph.facebook.com/{version}/{os.environ['WHATSAPP_PHONE_NUMBER_ID']}/messages",
                       headers={"Authorization": f"Bearer {os.environ['WHATSAPP_TOKEN']}"}, timeout=30,
                       json={"messaging_product": "whatsapp", "to": phone, "type": "text",
                             "text": {"body": text[:4096], "preview_url": False}})
    except httpx.HTTPError as e:
        log.error("WhatsApp could not be reached: %s", type(e).__name__)
        return False
    if r.status_code >= 400:
        log.error("WhatsApp refused a reply (%s): %s", r.status_code, r.text[:300])
        return False
    return True
