from app import shop


def test_indian_number_format():
    assert [shop.rupees(n) for n in (649, 1499, 123456, 12345678)] == ["₹649", "₹1,499", "₹1,23,456", "₹1,23,45,678"]


def test_search_never_returns_out_of_stock():
    assert all(p["sizes_in_stock"] for p in shop.search("men")["results"])
    assert "Court King" not in str(shop.search("men", "sports"))


def test_search_filters():
    names = [p["name"] for p in shop.search("male", "running", 8, 2000)["results"]]
    assert names == ["CloudStep Runner"]


def test_missing_size_offers_alternatives_in_that_size():
    r = shop.search("women", "party", 7)
    assert r["results"] == [] and r["alternatives"]
    assert all(7 in p["sizes_in_stock"] for p in r["alternatives"])


def test_order_uses_catalogue_price():
    o = shop.price_order([{"product": "cloudstep runner", "size": "8", "color": "black", "quantity": 2, "price": 1}])
    assert o["total"] == 2998


def test_order_rejects_bad_choices():
    ok = {"product": "CloudStep Runner", "size": 8, "color": "Black"}
    for change in ({"size": 12}, {"color": "Green"}, {"product": "Nope"}, {"quantity": -1}, {"size": None}):
        assert "error" in shop.price_order([ok | change])
    assert "error" in shop.price_order([])


def test_personal_details_only_for_own_number():
    own = shop.track("919000000001", "sn1001")["orders"][0]
    other = shop.track("9111111111", "SN1001")["orders"][0]
    assert own["customer_name"] == "Rohan" and other["status"] == "In transit"
    assert not {"customer_name", "city", "tracking_number", "payment_status"} & set(other)


def test_unknown_number_has_no_orders():
    assert shop.track("9111111111")["orders"] == [] and shop.track("")["orders"] == []
