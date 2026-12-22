import json

import pytest

from app import agent, store

PHONE = "sim:9111111111"
LINK = "https://pay.example/abc"
ITEM = {"product": "CloudStep Runner", "size": 8, "color": "Black"}


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "DB", tmp_path / "d" / "t.db")
    monkeypatch.setenv("PAYMENT_LINK", LINK)


def call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def say(text):
    return {"role": "assistant", "content": text}


class FakeLLM:
    def __init__(self, *steps):
        self.steps, self.seen = list(steps), []

    def chat(self, messages, **_):
        self.seen.append(list(messages))
        return self.steps.pop(0)


def order(llm=None):
    return agent.handle(FakeLLM(call("prepare_order", items=[ITEM])), PHONE, "Size 8 black please")


def test_link_comes_only_after_summary_and_yes():
    s = order()
    assert "₹1,499" in s and LINK not in s
    assert LINK in agent.handle(FakeLLM(), PHONE, "Yes please")


def test_yes_without_an_order_gives_no_link():
    assert LINK not in agent.handle(FakeLLM(say("Sure, who is it for?")), PHONE, "yes")


@pytest.mark.parametrize("text", ["no", "yes but in blue", "ok wait", "is it waterproof?", "haan nahi"])
def test_unclear_answers_give_no_link(text):
    order()
    assert LINK not in agent.handle(FakeLLM(say("Okay")), PHONE, text)


def test_old_order_does_not_survive_a_new_topic():
    order()
    agent.handle(FakeLLM(say("4-7 working days")), PHONE, "How long is delivery?")
    assert LINK not in agent.handle(FakeLLM(say("Great")), PHONE, "ok")


@pytest.mark.parametrize("text", ["yes", "Haan", "ok confirm", "👍", "हाँ", "theek hai"])
def test_clear_yes(text):
    assert agent.is_clear_yes(text)


def test_model_cannot_send_links_or_invent_prices():
    bad = FakeLLM(say(f"Pay at {LINK}"), say("Only ₹99 today"))
    assert agent.handle(bad, PHONE, "hi") == agent.FALLBACK
    assert store.requests()


def test_rejected_draft_can_be_corrected():
    llm = FakeLLM(say("It is ₹99"), call("search_catalog", text="CloudStep"), say("It is ₹1,499, saving ₹500"))
    assert agent.handle(llm, PHONE, "price of CloudStep?") == "It is ₹1,499, saving ₹500"
    assert "rejected" in llm.seen[1][0]["content"]


def test_customer_budget_can_be_repeated():
    assert agent.problems("Under ₹2,000, sure", [{"role": "user", "content": "budget 2000"}]) == []


def test_unknown_tool_and_bad_arguments_do_not_crash():
    llm = FakeLLM(call("nope"), call("prepare_order", items="x"), say("Which size?"))
    assert agent.handle(llm, PHONE, "hi") == "Which size?"


def test_endless_tool_calls_stop():
    assert agent.handle(FakeLLM(*[call("track_order")] * 9), PHONE, "hi") == agent.FALLBACK


def test_history_never_starts_with_a_tool_result():
    msgs = ([say("x")] * 3 + [{"role": "tool", "content": ""}] + [{"role": "user", "content": "a"}, say("b")] * 11)
    assert agent._trim(msgs)[0]["role"] == "user"


def test_demo_conversation_reaches_payment():
    talk = lambda t: agent.handle(None, PHONE, t)
    assert "Welcome" in talk("hi")
    assert "type" in talk("shoes for men")
    assert "size" in talk("running")
    assert "CloudStep Runner" in talk("size 8 under 2000")
    assert "colour" in talk("1")
    assert "₹1,499" in talk("black")
    assert LINK in talk("yes")


def test_demo_tracks_and_apologises():
    assert "Sorry" in agent.handle(None, "sim:9000000002", "track my order")


@pytest.mark.parametrize("text", ["we can arrange a replacement or a refund for you", "I'll process your refund",
                                  "Your refund has been approved"])
def test_refund_promises_are_blocked(text):
    assert agent.problems(text, [])


@pytest.mark.parametrize("text", ["I have passed your refund request to our team", "Our team will review your refund request",
                                  "Refunds are only for damaged or wrong items", "I'll ask our team about the exchange"])
def test_honest_refund_wording_is_allowed(text):
    assert agent.problems(text, []) == []
