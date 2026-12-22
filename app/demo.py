"""A keyword-only stand-in so the shop can be tried without any AI model."""
import re

from . import shop

_WHO = r"\b(women|woman|ladies|men|man|boys?|girls?|kids?|son|daughter)\b"
_KIND = r"\b(running|walking|casual|sneakers?|formal|office|sports|gym|school|party|sandals?|senior)\b"


def reply(phone, text, state, run_tool, summary) -> str:
    t, need = text.lower(), state["need"]
    if re.search(r"refund|exchange|replace|damaged|wrong", t):
        if not re.search(r"\bsn\d+\b", t):
            return "Sorry about that 🙏 Please send your order ID and tell me what went wrong."
        run_tool("ask_team", {"reason": text}, phone, state)
        return "Thank you. I have passed this to our team. They will reply between 10 AM and 7 PM, Mon-Sat 😊"
    order_id = re.search(r"\bsn\d+\b", t)
    if order_id or re.search(r"\btrack|where is|my order|delivery status", t):
        orders = shop.track(phone, order_id.group(0) if order_id else "")["orders"]
        if not orders:
            return "I could not find that order. Could you share your order ID? It looks like SN1001 📦"
        return "\n\n".join(
            ("Sorry for the delay 🙏\n" if o.get("delayed") else "") +
            f"📦 {o['order_id']}: {o['product']}\nStatus: {o['status']}" +
            (f"\nExpected: {o['expected_delivery']}" if "expected_delivery" in o else "") for o in orders)
    options = state.get("options", [])
    pick = re.fullmatch(r"\s*([1-4])\s*", t)
    if options and pick and int(pick[1]) <= len(options):
        need["product"] = options[int(pick[1]) - 1]
    chosen = need.get("product")
    if chosen:
        product = shop.find(chosen)
        color = next((c for c in product["colors"] if c.lower() in t), None)
        if not color and len(product["colors"]) == 1:
            color = product["colors"][0]
        if not color:
            return f"Nice pick 👟 Which colour would you like: {' or '.join(product['colors'])}?"
        result = run_tool("prepare_order", {"items": [{"product": chosen, "size": need["size"], "color": color}]},
                          phone, state)
        state["need"], state["options"] = {}, []
        return summary(state["pending"]) if state["pending"] else result["error"]
    if m := re.search(_WHO, t):
        need["who"] = m[1]
    if m := re.search(_KIND, t):
        need["kind"] = m[1].replace("sandal", "sandals").replace("sandalss", "sandals")
    if m := re.search(r"(?:under|below|budget|₹|rs\.?)\D{0,6}(\d[\d,]{2,})", t) or re.search(r"\b(\d{3,5})\b", t):
        need["budget"] = int(m[1].replace(",", ""))
    if m := re.search(r"\bsize\s*(\d{1,2})\b", t) or re.fullmatch(r"\s*(\d{1,2})\s*", t):
        need["size"] = int(m[1])
    if not need:
        orders = shop.track(phone)["orders"]
        hello = f"Hi {orders[0]['customer_name']} 😊 Welcome back!" if orders else "Hi 👋 Welcome to StrideNest!"
        return hello + " Are you looking for shoes, or tracking an order?"
    if "who" not in need:
        return "Sure 😊 Who are the shoes for: men, women, boys or girls?"
    if "kind" not in need:
        return "What type would you like: running, walking, casual, formal, sports, school or party?"
    if "size" not in need:
        return "Which size do you need? You can add a budget too, like “size 8 under 2000”."
    found = shop.search(need["who"], need["kind"], need["size"], need.get("budget"))
    items = found["results"] or found.get("alternatives", [])
    if not items:
        state["need"] = {}
        return "Sorry, nothing in stock fits that 🙏 Shall we try another size, type or budget?"
    state["options"] = [p["name"] for p in items]
    head = "I found these for you 😊" if found["results"] else "That exact match is out of stock 🙏 These are available in your size:"
    body = "\n\n".join(f"{i}\ufe0f\u20e3 {p['name']}\nSize {need['size']} ✅ | {', '.join(p['colors'])}\n{p['price']} | {p['description']}"
                       for i, p in enumerate(items, 1))
    return f"{head}\n\n{body}\n\nWhich one would you like? Reply with its number 👟"
