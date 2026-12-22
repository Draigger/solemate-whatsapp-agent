"""The shop's facts: catalogue and orders. All prices and stock come from here."""
import csv
import re
from datetime import date, timedelta
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"


def _rows(name):
    with open(DATA / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def rupees(n: int) -> str:
    """Indian digit grouping: 1,23,456."""
    s = str(n)
    if len(s) > 3:
        s = re.sub(r"(?<=\d)(?=(?:\d\d)+$)", ",", s[:-3]) + "," + s[-3:]
    return "₹" + s


def _product(r):
    price, sale = int(r["price"]), int(r["sale_price"] or 0)
    p = {"name": r["name"], "for": r["for_whom"], "category": r["category"],
         "sizes_in_stock": [int(s) for s in r["sizes_in_stock"].split("|") if s],
         "colors": r["colors"].split("|"), "price": rupees(sale or price),
         "material": r["material"], "description": r["description"]}
    if sale:
        p |= {"original_price": rupees(price), "saving": rupees(price - sale)}
    return p | {"_amount": sale or price}


def catalog() -> list[dict]:
    return [_product(r) for r in _rows("catalog.csv")]


def public(p: dict) -> dict:
    return {k: v for k, v in p.items() if not k.startswith("_")}


def find(name: str) -> dict | None:
    key = re.sub(r"\W", "", name).lower()
    return next((p for p in catalog() if re.sub(r"\W", "", p["name"]).lower() == key), None) if key else None


_WHO = {"man": "men", "male": "men", "gents": "men", "woman": "women", "female": "women", "ladies": "women",
        "boy": "boys", "son": "boys", "girl": "girls", "daughter": "girls", "kid": "kids", "child": "kids",
        "children": "kids"}


def search(for_whom="", category="", size=None, max_price=None, text="") -> dict:
    who = _WHO.get(for_whom.lower().strip(), for_whom.lower().strip())
    groups = {"kids": {"boys", "girls"}}.get(who, {who})
    known = {p["category"] for p in catalog()}
    kind = category.lower().strip().removesuffix(" shoes")
    kind = {"sneaker": "casual", "sneakers": "casual", "gym": "sports", "office": "formal"}.get(kind, kind)

    def match(p, use_kind=True):
        return (p["sizes_in_stock"] and (not who or p["for"] in groups)
                and (not use_kind or kind not in known or p["category"] == kind)
                and (not size or size in p["sizes_in_stock"])
                and (not max_price or p["_amount"] <= max_price)
                and (not text or text.lower() in f"{p['name']} {p['description']} {p['material']}".lower()))

    hits = [p for p in catalog() if match(p)]
    if hits:
        return {"results": [public(p) for p in hits[:4]]}
    others = [public(p) for p in catalog() if match(p, use_kind=False)][:3]
    return {"results": [], "note": "No exact match in stock. Offer these in-stock alternatives, if any.",
            "alternatives": others}


def price_order(items: list[dict]) -> dict:
    """Validate chosen items against stock. Returns {"items", "total"} or {"error"}."""
    lines, total = [], 0
    if not items:
        return {"error": "No items were given."}
    for it in items:
        p = find(str(it.get("product", "")))
        if p is None:
            return {"error": f"There is no product called {it.get('product')!r}. Search the catalogue first."}
        try:
            size, qty = int(it.get("size")), int(it.get("quantity") or 1)
        except (TypeError, ValueError):
            return {"error": f"Ask the customer which size of {p['name']} they want."}
        if size not in p["sizes_in_stock"]:
            return {"error": f"{p['name']} is not in stock in size {size}. In stock: {p['sizes_in_stock']}"}
        color = next((c for c in p["colors"] if c.lower() == str(it.get("color", "")).lower().strip()), None)
        if color is None:
            return {"error": f"Ask the customer to choose a colour for {p['name']}: {', '.join(p['colors'])}"}
        if not 1 <= qty <= 10:
            return {"error": "Quantity must be from 1 to 10. Ask the team for bigger orders."}
        lines.append({"product": p["name"], "size": size, "color": color, "quantity": qty,
                      "amount": p["_amount"] * qty})
        total += p["_amount"] * qty
    return {"items": lines, "total": total}


def _ten(mobile: str) -> str:
    return re.sub(r"\D", "", mobile)[-10:]


def _order(r, own: bool) -> dict:
    o = {"order_id": r["order_id"], "product": r["product"], "courier": r["courier"], "status": r["status"]}
    if r["status"] != "Delivered":
        o["expected_delivery"] = (date.today() + timedelta(days=int(r["expected_in_days"]))).strftime("%d %b %Y")
        o["delayed"] = r["delayed"] == "yes"
    if own:
        o |= {"customer_name": r["customer_name"], "size": r["size"], "city": r["city"],
              "tracking_number": r["tracking_number"] or "not assigned yet", "payment_status": r["payment_status"]}
    return o


def track(sender: str, order_id: str = "") -> dict:
    """Personal details are shared only when the message comes from the order's own number."""
    mine = _ten(sender)
    rows = _rows("orders.csv")
    if order_id:
        wanted = re.sub(r"\W", "", order_id).upper()
        hits = [r for r in rows if r["order_id"] == wanted]
    else:
        hits = [r for r in rows if len(mine) == 10 and _ten(r["mobile"]) == mine]
    if not hits:
        return {"orders": [], "note": "Nothing found. Ask for the order ID, or ask the team to help."}
    return {"orders": [_order(r, _ten(r["mobile"]) == mine) for r in hits]}
