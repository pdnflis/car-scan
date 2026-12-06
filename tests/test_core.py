from idscout import db, scoring
from idscout.models import Listing
from idscout.sources import blocket


def L(i, price, year=2022, km=50000):
    return Listing("blocket", str(i), f"u{i}", "VW ID.4", price, year, km)


def test_price_history_only_on_change(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    db.upsert(conn, L(1, 300000))
    db.upsert(conn, L(1, 300000))
    db.upsert(conn, L(1, 290000))
    n = conn.execute("SELECT COUNT(*) FROM price_history").fetchone()[0]
    assert n == 2


def test_mark_inactive(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    db.upsert(conn, L(1, 1))
    db.upsert(conn, L(2, 1))
    assert db.mark_inactive(conn, "blocket", {"1"}) == 1


def test_cheap_car_ranks_first(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    for i in range(10):
        db.upsert(conn, L(i, 300000 - i * 5000, 2021 + i % 3, 40000 + i * 7000))
    db.upsert(conn, L(99, 200000, 2022, 50000))
    assert scoring.score_all(conn)[0]["source_id"] == "99"


def test_parse_embedded_json():
    html = ('<script id="__NEXT_DATA__">{"a":[{"ad_id":"5","subject":"VW ID.4",'
            '"price":{"value":299000},"year":2022,"mileage":31000}]}</script>')
    [l] = blocket.parse(html)
    assert (l.source_id, l.price, l.year, l.mileage_km) == ("5", 299000, 2022, 31000)


def test_riddermark_parse():
    from idscout.sources import riddermark
    html = ('<html><head><script type="application/ld+json">{"@type":"Car","vehicleModelDate":"2023",'
            '"mileageFromOdometer":{"value":"41200","unitCode":"KMT"},'
            '"offers":{"price":"289900"}}</script></head>'
            '<body><h1>Volkswagen ID.4 GTX</h1></body></html>')
    l = riddermark.parse_detail(html, "u", "DDE13Z")
    assert (l.source_id, l.price, l.year, l.mileage_km) == ("DDE13Z", 289900, 2023, 41200)
    links = riddermark.find_links('<a href="/bilar/volkswagen/dde13z/">x</a>')
    assert links == {"DDE13Z": "https://www.riddermarkbil.se/bilar/volkswagen/dde13z/"}


def test_analysis_cached_until_input_changes(tmp_path):
    from idscout import analysis
    conn = db.connect(str(tmp_path / "t.db"))
    for i in range(8):
        db.upsert(conn, L(i, 300000 - i * 5000, 2021 + i % 3, 40000 + i * 7000))
    calls = []

    def fake(prompt, model):
        calls.append(prompt)
        return {"verdict": "consider", "score": 6}

    assert analysis.analyze_top(conn, scoring.score_all(conn), 3, llm=fake) == 3
    assert analysis.analyze_top(conn, scoring.score_all(conn), 3, llm=fake) == 0
    top = scoring.score_all(conn)[0]
    db.upsert(conn, L(int(top["source_id"]), top["price"] - 10000, top["year"], top["mileage_km"]))
    assert analysis.analyze_top(conn, scoring.score_all(conn), 3, llm=fake) >= 1
    assert "price_history" in calls[0]


def test_export_shape_and_same_second_drop(tmp_path):
    from idscout import export
    conn = db.connect(str(tmp_path / "t.db"))
    db.upsert(conn, L(1, 300000))
    db.upsert(conn, L(1, 280000))
    for i in range(2, 8):
        db.upsert(conn, L(i, 250000 + i * 1000, 2021 + i % 3, 40000 + i * 5000))
    car = next(c for c in export.build(conn)["cars"] if c["source_id"] == "1")
    assert car["drop"] == 20000 and len(car["history"]) == 2 and car["analysis"] is None
