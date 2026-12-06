from idscout import db, scoring
from idscout.models import Listing
from idscout.sources import blocket, riddermark, wayke


def L(i, price, year=2022, km=50000):
    return Listing("blocket", str(i), f"u{i}", "VW ID.4", price, year, km,
                  description="Dragkrok")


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


def test_ineligible_listings_are_not_stored(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    too_far = Listing("blocket", "far", "u", "ID.4", 250000, 2022, 80010,
                      description="Dragkrok")
    no_hook = Listing("blocket", "hookless", "u", "ID.4", 250000, 2022, 50000)
    assert not db.upsert(conn, too_far)
    assert not db.upsert(conn, no_hook)
    assert conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0


def test_cheap_car_ranks_first(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    for i in range(10):
        db.upsert(conn, L(i, 300000 - i * 5000, 2021 + i % 3, 40000 + i * 7000))
    db.upsert(conn, L(99, 200000, 2022, 50000))
    assert scoring.score_all(conn)[0]["source_id"] == "99"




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


BLOCKET_CARD = (
    '<article class="sf-search-ad mobility-search-ad-card">'
    '<a href="https://www.blocket.se/mobility/item/28498154"></a>'
    '<h2>Volkswagen ID.4 GTX</h2><div>GTX 77 kWh Värmepump Dragkrok</div>'
    '<span>2022 \u2219 12\u00a0562 mil \u2219 El \u2219 474 km räckvidd</span>'
    '<div>299\u00a0800</div><div>kr</div><div>239 840 kr</div><div>exkl. moms</div>'
    '<div>Sundsvall \u2219 Någon Bil</div><div>Företag</div></article>'
    '<article class="sf-search-ad mobility-search-ad-card">'
    '<a href="https://www.blocket.se/mobility/item/1"></a><h2>Volkswagen ID.4 GTX</h2>'
    '<span>2027 \u2219 El \u2219 521 km räckvidd</span><div>5 045</div><div>kr/månad</div>'
    '</article>'
)


def test_blocket_card_parsing_skips_leasing():
    [l] = blocket.parse(BLOCKET_CARD)
    assert (l.source_id, l.price, l.year, l.mileage_km) == ("28498154", 299800, 2022, 125620)
    assert l.description == "GTX 77 kWh Värmepump Dragkrok"
    assert l.location == "Sundsvall \u2219 Någon Bil (Företag)"


def test_riddermark_next_data_parsing():
    import json
    car = {"model": "ID.4", "licenseplate": "hxh38g", "title": "Volkswagen ID.4 Pro", "price": 254900,
           "modelYear": 2022, "mileage": 14215, "isSold": False, "carName": "ID.4 Pro",
           "location": {"name": "Järfälla"}, "batteryCapacityGross": 82}
    other = {"model": "Golf", "licenseplate": "AAA111", "price": 1, "isSold": False}
    sold = {**car, "licenseplate": "SOLD01", "isSold": True}
    data = {"props": {"pageProps": {"carsJson": [car, other, sold]}}}
    html = f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'
    [l] = riddermark.parse(html)
    assert (l.source_id, l.price, l.year, l.mileage_km) == ("HXH38G", 254900, 2022, 142150)
    assert l.url.endswith("/kopa-bil/volkswagen/hxh38g/") and "82 kWh" in l.description


WAYKE_CARD = """
<article>
 <a href="/objekt/12345678-1234-1234-1234-123456789abc" title="Volkswagen ID.4 Pro Dragkrok Värmepump">Volkswagen ID.4 Pro</a>
 <h2>Volkswagen ID.4 Pro</h2><div>Dragkrok Värmepump</div>
 <dl><dt>Plats:</dt><dd>Göteborg</dd><dt>Återförsäljare:</dt><dd>Wayke Handlare</dd>
 <dt>Mätarställning:</dt><dd>6 450 mil</dd><dt>Årsmodell:</dt><dd>2023</dd></dl>
 <dt>Kontantpris</dt><dd>329 000 kr</dd>
</article>
"""


def test_wayke_card_parsing():
    [listing] = wayke.parse(WAYKE_CARD)
    assert (listing.source, listing.source_id, listing.price, listing.year,
            listing.mileage_km) == ("wayke", "12345678-1234-1234-1234-123456789abc",
                                   329000, 2023, 64500)
    assert listing.description == "Dragkrok Värmepump"
    assert listing.location == "Göteborg"


def test_parse_json_reply_handles_fences():
    from idscout.analysis import parse_json_reply
    assert parse_json_reply('```json\n{"verdict": "buy", "score": 7}\n```') == {"verdict": "buy", "score": 7}


def test_analysis_stops_after_repeated_failures(tmp_path):
    from idscout import analysis
    conn = db.connect(str(tmp_path / "t.db"))
    for i in range(8):
        db.upsert(conn, L(i, 300000 - i * 5000, 2021 + i % 3, 40000 + i * 7000))
    calls = []

    def boom(prompt, model):
        calls.append(1)
        raise RuntimeError("down")

    assert analysis.analyze_top(conn, scoring.score_all(conn), 8, llm=boom) == 0
    assert len(calls) == analysis.MAX_CONSECUTIVE_FAILURES


def test_location_normalization_and_distance(tmp_path):
    from idscout import location

    assert location.normalize("Lund ∙ Bilhandlaren (Företag)") == "Lund"
    assert location.haversine_km(*location.MALMO) < 0.01

    conn = db.connect(str(tmp_path / "t.db"))
    db.upsert(conn, Listing("blocket", "near", "u", "ID.4", 300000, 2022, 50000,
                            location="Lund ∙ Bilhandlaren (Företag)", description="Dragkrok"))

    def fake_geocoder(place, client):
        assert place == "Lund"
        return 55.7047, 13.1910, "Lund, Sweden"

    assert location.populate_cache(conn, fake_geocoder, delay=0) == 1
    assert location.populate_cache(conn, fake_geocoder, delay=0) == 0
    from idscout import export
    [car] = export.build(conn)["cars"]
    assert 10 < car["distance_km"] < 20


def test_fetch_source_retries_transient_failure():
    from idscout.cli import fetch_source
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 2:
            raise RuntimeError("temporary")
        return ["listing"]

    assert fetch_source("test", flaky, attempts=2, retry_delay=0) == ["listing"]
    assert len(calls) == 2


def test_structured_vehicle_attributes():
    from idscout.vehicles import attributes
    row = {"title": "Volkswagen ID.5 GTX", "description": "77 kWh Värmepump 4Motion VIN WVGZZZE20PE123456", "source": "wayke", "source_id": "x"}
    attrs = attributes(row)
    assert attrs["model_family"] == "ID.5"
    assert attrs["trim"] == "GTX"
    assert attrs["battery_kwh"] == 77
    assert attrs["has_heat_pump"] is True
    assert attrs["has_all_wheel_drive"] is True
    assert attrs["vin"] == "WVGZZZE20PE123456"


def test_duplicate_listings_are_scored_once(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    first = Listing("blocket", "b1", "ub1", "Volkswagen ID.4 Pro", 300000, 2022, 50000,
                    location="Lund", description="77 kWh Dragkrok")
    duplicate = Listing("wayke", "w1", "uw1", "Volkswagen ID.4 Pro", 300000, 2022, 50000,
                        location="Lund", description="77 kWh Dragkrok")
    db.upsert(conn, first)
    db.upsert(conn, duplicate)
    [car] = scoring.score_all(conn)
    assert set(car["sources"]) == {"blocket", "wayke"}
    assert len(car["source_records"]) == 2
    assert car["battery_kwh"] == 77


def test_price_metrics_report_changes_and_listing_age(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    db.upsert(conn, L(1, 300000))
    conn.execute("UPDATE price_history SET ts=datetime('now','-10 days')")
    db.upsert(conn, L(1, 290000))
    car = scoring.score_all(conn)[0]
    assert car["drop"] == 10000
    assert car["drop_pct"] == 3.3
    assert car["price_changes"] == 1
    assert car["days_listed"] >= 10


def test_source_health_tracks_latest_outcome(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    db.record_scan(conn, "wayke", db.now(), "failed", error="timeout")
    db.record_scan(conn, "wayke", db.now(), "ok", 100, 20, 1)
    [health] = db.source_health(conn)
    assert health["status"] == "ok"
    assert health["candidates_found"] == 20
    assert db.suspicious_drop(conn, "wayke", 9)
    assert not db.suspicious_drop(conn, "wayke", 10)


def test_price_cap_and_watchlist(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    over = L(1, 401000)
    assert not db.upsert(conn, over, max_price=400000)
    assert conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0
    assert db.upsert(conn, L(2, 399000), max_price=400000)
    db.set_watch_status(conn, "blocket/2", "saved", "Call dealer")
    assert db.watch_statuses(conn)["blocket/2"]["note"] == "Call dealer"
    assert conn.execute("SELECT version FROM schema_meta WHERE id=1").fetchone()[0] == db.SCHEMA_VERSION


def test_config_file_and_environment_override(tmp_path, monkeypatch):
    from idscout import config
    path = tmp_path / "config.toml"
    path.write_text('[idscout]\nmax_price=390000\nhome_name="Lund"\n', encoding="utf-8")
    values = config.load(str(path))
    assert values["max_price"] == 390000 and values["home_name"] == "Lund"
    monkeypatch.setenv("IDSCOUT_MAX_PRICE", "385000")
    assert config.load(str(path))["max_price"] == 385000


def test_analysis_rejects_invalid_reply():
    from idscout import analysis
    try:
        analysis.parse_json_reply('{"verdict":"buy","score":42}')
    except ValueError:
        return
    raise AssertionError("invalid AI score was accepted")
