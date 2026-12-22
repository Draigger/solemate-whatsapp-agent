"""Runs one customer message. The model chats; this code guards prices, orders and payment."""
import json
import os
import re
from pathlib import Path

from . import demo, shop, store
from .llm import LLM, parse_json

PROMPT = (Path(__file__).parent.parent / "prompts" / "system.md").read_text(encoding="utf-8")
FALLBACK = "Let me check this with our team so I give you the right details 😊 Anything else I can help with meanwhile?"
KEEP = 24
MAX_STEPS = 5


def _tool(name, description, properties, required=()):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": list(required)}}}


_S, _I = {"type": "string"}, {"type": "integer"}
TOOLS = [
    _tool("search_catalog", "Find in-stock shoes. Leave out anything the customer has not said.", {
        "for_whom": {"type": "string", "enum": ["men", "women", "boys", "girls", "kids"]},
        "category": {"type": "string", "enum": ["running", "walking", "casual", "formal", "sports", "school",
                                                "party", "sandals", "senior"]},
        "size": _I, "max_price": _I, "text": {"type": "string", "description": "A product name to look up"}}),
    _tool("track_order", "Look up an order by ID, or leave the ID out to find orders for this customer's own number.",
          {"order_id": _S}),
    _tool("prepare_order", "Show the order summary once product, size and colour are chosen.", {
        "items": {"type": "array", "items": {"type": "object", "properties": {
            "product": _S, "size": _I, "color": _S, "quantity": _I},
            "required": ["product", "size", "color"]}}}, ["items"]),
    _tool("ask_team", "Pass a request to the human team.", {
        "reason": {"type": "string", "description": "What is needed, with the order ID"}}, ["reason"]),
]

_YES = re.compile(r"\b(?:yes|yep|yeah|yup|haan?|haa|ok(?:ay)?|sure|confirm(?:ed)?|go ahead|proceed|"
                  r"th?ee?k hai|send (?:the |me the )?link)\b|👍|✅|हाँ|हां|ठीक", re.I)
_NO = re.compile(r"\b(?:no|nah|not|nahi|nahin|don'?t|wait|hold|change|cancel|instead|but|different|later|stop)\b"
                 r"|\?|नहीं|मत|रुको|लेकिन", re.I)
_AMOUNT = re.compile(r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*)|(\d[\d,]*)\s*(?:rupees|rs\b|/-)", re.I)

_REFUND_PROMISE = re.compile(
    r"\b(?:we|i)(?:'ll|’ll| will| can| have|'ve|’ve)\b(?! (?:check|ask|pass|share|forward))[^.?!\n]{0,40}\b(?:refund|replace(?:ment)?|exchange)\b"
    r"|\b(?:refund|replacement|exchange) (?:is|has been|will be) (?:approved|confirmed|processed|arranged|done)\b", re.I)


def is_clear_yes(text: str) -> bool:
    return bool(_YES.search(text)) and not _NO.search(text)


def _amounts(text: str) -> set[int]:
    return {int((a or b).replace(",", "")) for a, b in _AMOUNT.findall(text)}


def problems(reply: str, messages: list[dict]) -> list[str]:
    """Reject amounts nobody looked up, and any link."""
    known = set()
    for m in messages:
        if m["role"] == "tool":
            known |= _amounts(m["content"])
        elif m["role"] == "user":
            known |= {int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", m["content"])}
    out = []
    if wrong := _amounts(reply) - known:
        out.append(f"these amounts did not come from a tool: {sorted(wrong)}")
    if re.search(r"https?://|www\.", reply, re.I):
        out.append("links are not allowed; the system sends the payment link")
    if _REFUND_PROMISE.search(reply):
        out.append("do not offer or promise a refund, replacement or exchange; say the team will review it")
    if not reply.strip():
        out.append("the reply was empty")
    return out


def summary(order: dict) -> str:
    lines = [f"{i['product']} | Size {i['size']} | {i['color']} | Qty {i['quantity']} | {shop.rupees(i['amount'])}"
             for i in order["items"]]
    return ("Great choice 😊 Please confirm your order:\n\n" + "\n".join(lines) +
            f"\n\nTotal: {shop.rupees(order['total'])}\nDelivery: 4-7 working days\n\n"
            "Shall I share the payment link? Reply YES to continue.")


def payment(order: dict) -> str:
    link = os.getenv("PAYMENT_LINK") or "https://example.com/demo-payment"
    return (f"Here is your payment link for {shop.rupees(order['total'])} 💳\n{link}\n\n"
            "After paying, please send the screenshot here. Our team will check it and confirm your order 👟")


def run_tool(name: str, args: dict, phone: str, state: dict) -> dict:
    if name == "search_catalog":
        number = lambda k: int(args[k]) if str(args.get(k) or "").strip().isdigit() else None
        return shop.search(str(args.get("for_whom") or ""), str(args.get("category") or ""),
                           number("size"), number("max_price"), str(args.get("text") or ""))
    if name == "track_order":
        return shop.track(phone, str(args.get("order_id") or ""))
    if name == "prepare_order":
        items = args.get("items")
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            return {"error": "items must be a list of products with size and color."}
        order = shop.price_order(items)
        if "error" not in order:
            state["pending"] = order
        return order
    if name == "ask_team":
        store.add_request(phone, str(args.get("reason") or "Customer needs help"))
        return {"ok": True, "note": (
            "Passed to the team. Tell the customer the team will reply here in support hours (10 AM - 7 PM, Mon-Sat). "
            "Promise no other timing and no outcome. If an item is damaged or wrong, ask for a clear photo.")}
    return {"error": f"There is no tool called {name}."}


def _about(phone: str) -> str:
    orders = shop.track(phone)["orders"]
    if not orders:
        return "New customer. No earlier orders on this number."
    return (f"Returning customer. Name: {orders[0]['customer_name']}. "
            f"Earlier orders: {', '.join(o['product'] + ' (' + o['order_id'] + ')' for o in orders)}. "
            "Greet them by name. If they ask about their order, call track_order straight away; "
            "do not ask for an ID you already have.")


def _model_reply(llm: LLM, phone: str, state: dict) -> str:
    system = {"role": "system", "content": PROMPT.replace("{customer}", _about(phone))}
    messages = state["messages"]
    retried = False
    for _ in range(MAX_STEPS):
        msg = llm.chat([system, *messages], tools=TOOLS)
        calls = msg.get("tool_calls")
        if calls:
            messages.append(msg)
            for c in calls:
                result = run_tool(c["function"]["name"], parse_json(c["function"]["arguments"]), phone, state)
                messages.append({"role": "tool", "tool_call_id": c["id"],
                                 "content": json.dumps(result, ensure_ascii=False)})
            if state["pending"]:
                return summary(state["pending"])
            continue
        reply = msg["content"].replace("**", "").strip()
        bad = problems(reply, messages)
        if not bad:
            return reply
        if retried:
            break
        retried = True
        # Sent for this attempt only, so the correction never enters the saved chat.
        system = {"role": "system", "content": system["content"] + "\n\nYour last draft was rejected: "
                  + "; ".join(bad) + ". Use the tools, then write a corrected reply."}
    store.add_request(phone, "The assistant could not answer: " + messages[-1]["content"][:200])
    return FALLBACK


def _trim(messages: list[dict]) -> list[dict]:
    """Keep recent history, always starting at a customer message so tool calls stay paired."""
    recent = messages[-KEEP:]
    start = next((i for i, m in enumerate(recent) if m["role"] == "user"), None)
    return recent[start:] if start is not None else []


def handle(llm: LLM | None, phone: str, text: str) -> str:
    state = store.load(phone)
    state["messages"] = _trim(state["messages"]) + [{"role": "user", "content": text}]
    # A yes counts only when it directly answers the summary. Anything else clears the order.
    order, state["pending"] = state["pending"], None
    if order and is_clear_yes(text):
        fresh = shop.price_order(order["items"])
        if "error" in fresh:
            reply = f"Sorry, this just changed 🙏 {fresh['error']}"
        elif fresh["total"] != order["total"]:
            state["pending"], reply = fresh, "The price has changed since we last spoke.\n\n" + summary(fresh)
        else:
            reply = payment(fresh)
    elif llm is None:
        reply = demo.reply(phone, text, state, run_tool, summary)
    else:
        reply = _model_reply(llm, phone, state)
    state["messages"].append({"role": "assistant", "content": reply})
    store.save(phone, state)
    return reply
