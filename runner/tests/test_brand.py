"""The market study: what it may reach, how it reads shops and ads, and the report."""
import asyncio
import json
import time
from datetime import datetime

import httpx
import pytest

from alzengebari_runner import brand
from alzengebari_runner.policy import Policy


@pytest.fixture(autouse=True)
def public(monkeypatch):
    monkeypatch.setattr(brand.socket, "getaddrinfo", lambda host, *a, **k: [(0, 0, 0, "", ("10.0.0.5" if "inside" in host else "93.184.216.34", 443))])
    monkeypatch.setattr(brand.time, "sleep", lambda s: None)


def client(routes):
    def answer(req):
        got = routes.get(req.url.path)
        return httpx.Response(404) if got is None else got(req) if callable(got) else httpx.Response(200, text=got) if isinstance(got, str) else got
    return httpx.Client(transport=httpx.MockTransport(answer), headers=brand.AGENT)


@pytest.mark.parametrize("bad", ["http://127.0.0.1", "file:///C:/x", "https://inside.example", "https://a@b.com", "https://b.com:8080", "localhost", "http://[::1]/"])
def test_only_public_sites(bad, monkeypatch):
    if "127" in bad or "::1" in bad:
        monkeypatch.undo()
    with pytest.raises(ValueError):
        brand._public(bad)


def test_a_redirect_cannot_lead_inside():
    with client({"/": httpx.Response(302, headers={"location": "https://inside.example/"})}) as h, pytest.raises(ValueError, match="not a public"):
        brand._get(h, "https://shop.example/")


def test_the_rules_file_cannot_lead_inside():
    got = []
    with client({"/robots.txt": httpx.Response(302, headers={"location": "https://inside.example/x"}), "/x": lambda r: got.append(1) or httpx.Response(200)}) as h:
        brand._rules(h, "https://shop.example")
    assert not got


def test_a_shopify_catalogue_is_read_page_by_page():
    asked = []

    def serve(req):
        a = json.loads(req.content)["params"]["arguments"]["catalog"]
        asked.append(a)
        n = 1 if not a["pagination"].get("cursor") else 2
        item = lambda i, price, was: {"id": i, "title": f"قميص {i}", "price_range": {"min": {"amount": price, "currency": "EGP"}},  # noqa: E731
                                      "list_price_range": {"min": {"amount": was, "currency": "EGP"}}, "variants": [{"availability": {"available": n == 1}}]}
        return httpx.Response(200, json={"result": {"structuredContent": {"products": [item(n, 50000 * n, 100000)], "pagination": {"has_next_page": n == 1, "cursor": "c"}}}})
    with client({"/api/ucp/mcp": serve}) as h:
        items, money = brand._shopify(h, "https://shop.example", "قميص", "EG")
    assert money == "EGP" and [(i["price"], i["was"], i["sold_out"]) for i in items] == [(500, 1000, False), (1000, None, True)]
    assert asked[0]["query"] == "قميص" and asked[1]["pagination"]["cursor"] == "c"
    text = brand.summary(items, money)
    assert "2 products with a price in EGP" in text and "On sale: 1 (50%), middle cut 50%" in text


def test_product_pages_are_sampled_within_the_sites_rules():
    page = lambda n: f'<script type="application/ld+json">{json.dumps({"@graph": [{"@type": "Product", "name": n, "offers": {"price": "1,250", "priceCurrency": "EGP"}}]})}</script>'  # noqa: E731
    got = []

    def serve(req):
        got.append(req.url.path)
        return httpx.Response(200, text=page(req.url.path))
    routes = {"/sitemap.xml": "<loc>https://s.example/product/a</loc><loc>https://s.example/product/private/b</loc><loc>https://s.example/about</loc>",
              "/robots.txt": "User-agent: *\nDisallow: /product/private/", "/product/a": serve, "/product/private/b": serve}
    with client(routes) as h:
        items, money = brand._pages(h, "https://s.example", brand._rules(h, "https://s.example"))
    assert got == ["/product/a"] and items[0]["price"] == 1250 and money == "EGP"


def test_a_shop_that_says_slow_down_is_left_alone():
    got = []

    def busy(req):
        got.append(1)
        return httpx.Response(429)
    with client({"/sitemap.xml": "".join(f"<loc>https://s.example/product/{i}</loc>" for i in range(9)), **{f"/product/{i}": busy for i in range(9)}}) as h:
        assert brand._pages(h, "https://s.example", brand._rules(h, "https://s.example")) is None
    assert len(got) == 1


def ads(count, *names):
    return 'x "xfb_ad_library_is_captcha_required":false "search_results_connection":' + json.dumps({"count": count, "edges": [{"node": {"collated_results": [
        {"ad_archive_id": str(i), "page_id": n, "start_date": 1790000000, "snapshot": {"page_name": n, "display_format": "VIDEO", "body": {"text": "خصم"}}}]}} for i, n in enumerate(names)]}) + "}} rest"


def test_only_the_brands_own_ads_are_counted(monkeypatch):
    links = []

    def browse(*a, **k):
        links.append(a[-1])
        return (ads(1084, "Other", "Town Team", "Else") if "q=" in a[-1] else ads(37, "Town Team", "Town Team")).encode()
    monkeypatch.setattr(brand, "_browse", browse)
    text = brand.ad_library("townteam", "eg")
    assert "finds 1084 ads, of all advertisers" in text and "«Town Team» itself: 37 active ads" in text and "view_all_page_id=Town%20Team" in links[1]
    monkeypatch.setattr(brand, "_browse", lambda *a, **k: ads(5, "Other").encode())
    assert "not proof of none" in brand.ad_library("townteam", "EG")
    monkeypatch.setattr(brand, "_browse", lambda *a, **k: b'"xfb_ad_library_is_captcha_required":true')
    with pytest.raises(ValueError, match="a person must do"):
        brand.ad_library("x y", "EG")
    for bad in (("", "EG"), ("x", "Egypt"), ("x", "E&")):
        with pytest.raises(ValueError):
            brand.ad_library(*bad)


REPORT = {"brand": "براند/<b>", "title": "أرخص", "intro": "ج", "figures": [{"value": "1", "label": "ل"}], "sources": [{"name": "م", "url": "https://a.b"}, {"url": "javascript:alert(1)"}],
          "sections": [{"title": "س", "blocks": [b]} for b in (
              {"kind": "text", "text": "<script>x</script>"}, {"kind": "list", "items": ["أ"]}, {"kind": "table", "head": ["1"], "rows": [["2", None]]},
              {"kind": "bars", "unit": "جنيه", "items": [{"label": "أ", "value": 0}, {"label": "ب", "value": 10, "highlight": True}]}, {"kind": "cards", "items": [{"title": "ق", "items": ["x"]}]})]}


def test_the_report_holds_everything_and_runs_nothing(tmp_path, monkeypatch):
    html = brand.page(REPORT, datetime(2027, 1, 1))
    assert "<script" not in html and "javascript:" not in html and "width:100.0%" in html and "&lt;script&gt;" in html
    monkeypatch.setattr(brand, "_browse", lambda *a, **k: [__import__("pathlib").Path(x.split("=", 1)[1]).write_bytes(b"0" * 3000) for x in a if x.startswith("--print-to-pdf")])
    p = brand.write_report(tmp_path, REPORT)
    assert p.parent == tmp_path and p.suffix == ".pdf"
    with pytest.raises(ValueError):
        brand.write_report(tmp_path, {**REPORT, "sections": []})


def test_a_study_reaches_only_the_web(tmp_path):
    p = Policy([tmp_path], ["WebSearch", "WebFetch"])
    p.study = brand.TOOLS
    p.know("https://brand.example/about")
    assert all(p.decide(t, {}).kind == "allow" for t in ("WebSearch", "mcp__phone__shop_prices", "mcp__phone__brand_report"))
    assert p.decide("WebFetch", {"url": "https://brand.example/about"}).kind == "allow"
    assert p.decide("WebFetch", {"url": "https://evil.example/?q=secret"}).kind == "deny"
    for t in ("Read", "Bash", "Write", "Task", "mcp__phone__send_file", "mcp__phone__ask_system", "Glob"):
        assert p.decide(t, {"file_path": str(tmp_path / "x"), "command": "dir"}).kind == "deny", t


def test_a_woocommerce_list_can_be_searched():
    asked = []

    def serve(req):
        asked.append(dict(req.url.params))
        return httpx.Response(200, json=[{"name": "T&amp;S", "categories": [{"name": "Shirts"}], "is_in_stock": True,
                                          "prices": {"price": "45000", "regular_price": "90000", "currency_code": "EGP", "currency_minor_unit": 2}}])
    with client({"/wp-json/wc/store/v1/products": serve}) as h:
        items, money = brand._woo(h, "https://s.example", "قميص")
    assert asked == [{"per_page": "100", "page": "1", "search": "قميص"}] and money == "EGP" and (items[0]["name"], items[0]["price"], items[0]["was"]) == ("T&S", 450, 900)
