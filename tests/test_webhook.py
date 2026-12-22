import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app import store, whatsapp
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def sent(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "DB", tmp_path / "d" / "t.db")
    monkeypatch.setenv("LLM_PROVIDER", "demo")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "s")
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "v")
    out = []
    monkeypatch.setattr(whatsapp, "send", lambda p, t: out.append((p, t)))
    return out


def post(message, secret="s", host="shop.example"):
    raw = json.dumps({"entry": [{"changes": [{"value": {"messages": [message]}}]}]}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/webhook", content=raw, headers={"x-hub-signature-256": sig, "host": host})


TEXT = {"id": "m1", "from": "919000000001", "type": "text", "text": {"body": "hi"}}


def test_answers_a_signed_message_once(sent):
    assert post(TEXT).status_code == 200 and post(TEXT).status_code == 200
    assert len(sent) == 1 and "Rohan" in sent[0][1]


def test_forged_message_is_refused(sent):
    assert post(TEXT, secret="wrong").status_code == 403 and sent == []


def test_missing_secret_refuses_everything(sent, monkeypatch):
    monkeypatch.delenv("WHATSAPP_APP_SECRET")
    assert post(TEXT, secret="").status_code == 403


def test_photo_goes_to_the_team(sent):
    post({"id": "m2", "from": "919000000001", "type": "image"})
    assert "team" in sent[0][1] and store.requests()


def test_delivery_receipts_are_ignored():
    assert whatsapp.read({"entry": [{"changes": [{"value": {"statuses": [{}]}}]}]}) == []


def test_meta_verification():
    q = {"hub.mode": "subscribe", "hub.challenge": "42", "hub.verify_token": "v"}
    assert client.get("/webhook", params=q).text == "42"
    assert client.get("/webhook", params=q | {"hub.verify_token": "x"}).status_code == 403


def test_simulator_is_hidden_from_the_internet():
    for path in ("/", "/api/requests", "/api/status"):
        assert client.get(path, headers={"host": "shop.example"}).status_code == 404


def test_monthly_limit():
    assert [store.use_quota(2) for _ in range(3)] == [True, True, False]
