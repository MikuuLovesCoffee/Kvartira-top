"""What people look for: right numbers, every answer is there, no names, owner only."""
import itertools
import json

from kvr import demand, places
from kvr.bot import EXTRAS
from kvr.texts import t
from tests.test_bot import RATE, flow, press
from tests.test_stats import CODE, SEARCH, app, say  # noqa: F401

Q = dict(kind="share", who="girls", people=2, where={"mode": "metro", "keys": ["novza", "chorsu"]}, budget={"max": 900_000, "cur": "UZS", "per": "person"}, extras=["wifi"], days=3)


def test_every_answer_is_counted_once_per_person(app):
    for _ in range(3):
        app.db.searched(5, Q, 4)
    app.db.searched(6, {**Q, "where": {"mode": "metro", "keys": ["novza"]}}, 0)
    app.db.searched(7, dict(kind="whole", where={"mode": "district", "keys": ["chilonzor"]}, budget={"max": 400, "cur": "USD", "per": "total"}, rooms=[2, 4], days=15), 8)
    app.db.searched(1, {**Q, "kind": "hostel"}, 1)  # the owner is not counted
    text = demand.report(app.db, RATE, "uz", 1, 30)
    for part in ("Odamlar: <b>3</b> · qidiruvlar: <b>5</b>", "Novza – 2", "Chorsu – 1", "Chilonzor – 1", "2 kishi – 2", "900 ming gacha – 2", "$400 gacha – 1", "2 xona – 1", "4+ xona – 1", "Wi-Fi – 2", "3 kun – 2"):
        assert part in text, part
    assert t("hostel", "uz") not in text and t("dm_missed", "uz") in text


def test_location_is_kept_only_as_the_nearest_metro(app):
    app.db.searched(5, {**Q, "where": {"mode": "loc", "point": list(places.METRO["novza"][2:4])}}, 4)
    app.db.searched(6, {**Q, "where": {"mode": "loc", "point": [39.65, 66.97]}}, 0)  # Samarkand
    kept = [json.loads(r[0])["where"] for r in app.db.c.execute("SELECT query FROM searches ORDER BY user")]
    assert kept == [{"mode": "loc", "point": True, "near": "novza"}, {"mode": "loc", "point": True}]
    text = demand.report(app.db, RATE, "uz", 1, 7)
    assert "Novza – 1" in text and "noma'lum – 1" in text and "Novza" in demand.requests(app.db, "uz", 1, 0)[0]


def test_owner_pages_work_and_show_no_names(app):
    say(app, 1, f"/admin {CODE}", app.on_admin)
    for uid in range(20, 32):
        flow(app, uid, *SEARCH)
        app.db.touch(uid, "2026-12-15", f"Person{uid}", f"person_{uid}")
    n = len(app.bot.sent)
    press(app, 20, 0, "m:demand")
    press(app, 20, 0, "m:asked")
    assert len(app.bot.sent) == n                         # only the owner can open them
    for data, has in (("m:demand", "✅ 30 kun"), ("m:demand:7", "✅ 7 kun"), ("m:asked", "➡️"), ("m:asked:10", "⬅️")):
        press(app, 1, 0, data)
        m = app.bot.sent[-1]
        assert has in [b.text for row in m.kb for b in row] and "erson" not in m.text, data


def test_empty_and_very_full_fit_into_one_message(app):
    for lang in ("uz", "ru"):
        assert t("dm_empty", lang) in demand.report(app.db, RATE, lang, 1, 7) and t("dm_empty", lang) in demand.requests(app.db, lang, 1, 0)[0]
    groups = (("district", places.DISTRICTS), ("metro", places.METRO), ("uni", places.UNIS))
    for uid, (kind, (mode, table), who) in enumerate(itertools.product(EXTRAS, groups, ("girls", "boys", "family", "couple", "mixed")), 100):
        for per, cur in (("person", "UZS"), ("total", "USD")):
            app.db.searched(uid, dict(kind=kind, who=who, people=uid % 6 + 1, where={"mode": mode, "keys": list(table)}, budget={"max": 1000 + uid, "cur": cur, "per": per}, rooms=[1, 2, 3, 4], extras=EXTRAS[kind], days=15), uid % 2)
        app.db.user(uid)
        app.db.came_from(uid, "s" * 25 + str(uid))
    for lang in ("uz", "ru"):
        text = demand.report(app.db, RATE, lang, 1, 90)
        assert len(text) <= 4000 and text.count("<b>") == text.count("</b>")
        assert all(len(demand.requests(app.db, lang, 1, o)[0]) <= 4000 for o in range(0, 150, 10))
