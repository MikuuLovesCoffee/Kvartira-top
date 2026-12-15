"""Pretend clients click through the bot. No network, no Telegram."""
import asyncio
import itertools
import random
import time
from datetime import datetime, timezone
from types import SimpleNamespace as N

import pytest

from kvr import cards, places
from kvr.bot import App, typed_budget
from kvr.collect import Collector, ingest, read_page, reread
from kvr.db import DB
from kvr.match import fits, relaxed, search
from kvr.texts import T

RATE = 12_000


class FakeBot:
    def __init__(self):
        self.ids, self.sent = itertools.count(1), []

    async def send_message(self, uid, text, reply_markup=None, **kw):
        assert 0 < len(text) <= 4096, len(text)
        m = N(message_id=next(self.ids), text=text, kb=getattr(reply_markup, "inline_keyboard", None))
        for row in m.kb or []:
            for b in row:
                assert b.url or len(b.callback_data.encode()) <= 64

        async def edit_text(new, **_):
            m.text = new
        m.edit_text = edit_text
        self.sent.append(m)
        return m

    async def set_my_commands(self, commands, **kw):
        pass

    async def edit_message_text(self, text, chat_id, message_id, reply_markup):
        m = next(x for x in self.sent if x.message_id == message_id)
        m.text, m.kb = text, reply_markup.inline_keyboard
        return m


class FakeCollector:
    dead = set()

    def sources(self):
        return ["x"]

    async def alive(self, ad):
        return ad["link"] not in self.dead


def seed(db):
    now = int(time.time())
    posts = [
        ("Qizlarga sheriklikka 4 ta joy bor, Novza metro, narxi 900 ming, kommunal ichida, maklersiz", 0),
        ("Bollarga sheriklikka 2 ta joy bor, Chorsu metro, narxi 1 mln", 1),
        ("Chilonzor 5 kvartal 2 xonali kvartira oilaga ijaraga 400$ makler 50%", 2),
        ("Yunusobod 3 xonali kvartira qizlarga bollarga ijaraga beriladi 600$", 5),
        ("Mirobod tumani 2 xonali kvartira ijaraga beriladi 500$", 10),
        ("Chilonzor kunlik kvartira sutkasiga 250 ming 1 xonali", 0),
        ("Olmazor tumani hostel qizlarga joy bor 700 ming", 1),
    ]
    for i, (text, days) in enumerate(posts):
        assert ingest(db, f"https://t.me/x/{i}", now - days * 86400 - 60, text, True, "x"), text
    return db


@pytest.fixture
def app():
    return App(FakeBot(), seed(DB(":memory:")), FakeCollector())


def press(app, uid, msg_id, data):
    answers = []

    async def answer(text=None, **_):
        answers.append(text)
    asyncio.run(app.on_button(N(from_user=N(id=uid), data=data, message=N(message_id=msg_id), answer=answer)))
    return answers


def flow(app, uid, *choices):
    press(app, uid, 0, "l:uz")
    for data in choices:
        press(app, uid, app.db.user(uid)["msg"], data)


def test_texts_have_both_languages():
    assert all(len(v) == 2 and all(v) for v in T.values())


def test_full_path_gives_the_right_ad(app):
    flow(app, 1, "a:kind:share", "a:who:girls", "a:people:4", "a:place:m_metro", "a:metro:novza", "a:metro:ok", "a:budget:1000000UZS", "a:extras:ok", "a:days:d3", "a:confirm:go")
    texts = [m.text for m in app.bot.sent]
    assert any("Novza" in x and "900 ming" in x for x in texts) and not any("Chorsu" in x for x in texts)


WHOLE = ("a:kind:whole", "a:place:m_any", "a:budget:any", "a:rooms:ok", "a:extras:ok", "a:days:d15", "a:confirm:go")


def shown(app, since):
    return [m.text for m in app.bot.sent[since:] if "💰" in m.text]


def test_whole_flat_asks_no_people_and_sorts(app):
    flow(app, 1, *WHOLE)
    q = app.db.user(1)["query"]
    assert "who" not in q and "people" not in q
    prices = lambda cards_: [next(p for p in ("400", "500", "600") if f"${p}</b>" in x) for x in cards_]
    assert prices(shown(app, 0)) == ["400", "500", "600"]                    # cheapest first without asking
    for sort, want in (("new", ["400", "600", "500"]), ("cheap", ["400", "500", "600"])):
        n = len(app.bot.sent)
        press(app, 1, 0, f"o:{sort}")
        assert prices(shown(app, n)) == want and app.db.user(1)["sort"] == sort
        assert f"o:{sort}" in [b.callback_data for b in app.bot.sent[-1].kb[0] if b.text.startswith("✅")]
    assert app.db.c.execute("SELECT count(*) FROM searches").fetchone()[0] == 1   # another order is not another search


def test_ads_without_a_price_come_last():
    db = seed(DB(":memory:"))
    assert ingest(db, "https://t.me/x/9", int(time.time()), "Chilonzor 2 xonali kvartira oilaga ijaraga beriladi, hamma sharoiti bor", True, "x")
    q = dict(kind="whole", where={"mode": "any"}, days=15)
    assert [a["price"] for a in search(list(db.ads.values()), q, RATE, sort="cheap")] == [400, 500, 600, None]


def test_question_open_during_an_update_still_works(app):
    flow(app, 1, "a:kind:whole")
    for step, data in (("who", "a:who:girls"), ("people", "a:people:2"), ("people", "n:people")):
        app.db.save(1, step=step, draft={"kind": "whole"})
        press(app, 1, app.db.user(1)["msg"], data)
        assert app.db.user(1)["step"] in ("place", "kind")


def test_random_clients_never_get_stuck(app):
    rnd = random.Random(7)
    for uid in range(100, 220):
        press(app, uid, 0, rnd.choice(["l:uz", "l:ru"]))
        done = False
        for _ in range(60):
            u = app.db.user(uid)
            m = next(x for x in app.bot.sent if x.message_id == u["msg"])
            b = rnd.choice([b for row in m.kb for b in row])
            before = len(app.bot.sent)
            assert T["stale"][0] not in (a := press(app, uid, u["msg"], b.callback_data)) and T["stale"][1] not in a
            if b.callback_data == "a:confirm:go":
                assert len(app.bot.sent) > before
                done = True
                break
            if app.db.user(uid)["step"] in ("loc", "budget_text"):
                press(app, uid, app.db.user(uid)["msg"], f"n:{app.db.user(uid)['step']}")
        assert done or app.db.user(uid)["step"]


def test_every_combination_searches_and_explains(app):
    wheres = [{"mode": "any"}, {"mode": "district", "keys": ["chilonzor"]}, {"mode": "metro", "keys": ["novza"]}, {"mode": "uni", "keys": ["tatu"]}, {"mode": "loc", "point": [41.31, 69.28]}]
    budgets = [None, {"max": 1_000_000, "cur": "UZS", "per": "person"}, {"max": 400, "cur": "USD", "per": "total"}]
    ads, n = list(app.db.ads.values()), 0
    for kind, who, people, where, budget, extras, days, rooms in itertools.product(
            ("share", "whole", "either", "hostel", "daily"), ("girls", "boys", "family", "couple", "mixed"), (1, 2, 4, 6), wheres, budgets, ([], ["nobroker"], ["utilities", "photo"]), (1, 15), ([], [2], [4])):
        q = dict(kind=kind, who=who, people=people, where=where, budget=budget, extras=extras, days=days, rooms=rooms)
        found = search(ads, q, RATE)
        if not found:
            for _, new, count in relaxed(ads, q, RATE):
                assert count == len(search(ads, new, RATE)) > 0
        for ad in found[:2]:
            for lang in ("uz", "ru"):
                assert cards.card(ad, q, RATE, lang) and cards.summary(q, lang)
        n += 1
    assert n == 5 * 5 * 4 * 5 * 3 * 3 * 2 * 3


def test_rules():
    db = seed(DB(":memory:"))
    by = {a["link"][-1]: a for a in db.ads.values()}
    q = dict(kind="either", who="girls", people=4, where={"mode": "any"}, budget={"max": 2_000_000, "cur": "UZS", "per": "person"}, days=15)
    assert fits(by["0"], q, RATE) and fits(by["3"], q, RATE)                # 600$ / 4 girls = 1.8 mln each
    assert not fits(by["0"], {**q, "people": 5}, RATE)                      # only 4 places
    assert not fits(by["1"], q, RATE) and not fits(by["2"], q, RATE)        # boys only / family only
    assert fits(by["4"], q, RATE)                                           # does not say who: stays
    assert not fits(by["4"], {**q, "days": 7}, RATE)                        # 10 days old
    assert fits(by["3"], {**q, "kind": "whole", "who": "mixed"}, RATE) and not fits(by["1"], {**q, "kind": "share", "who": "mixed", "people": 1}, RATE)
    assert not fits(by["2"], {**q, "who": "family", "extras": ["nobroker"], "budget": None}, RATE)


def test_closed_and_taken_ads_disappear():
    db = seed(DB(":memory:"))
    first = min(db.ads)
    ingest(db, "https://t.me/x/0", int(time.time()), "E'lon yopilgan", False)
    assert first not in db.ads
    other = min(db.ads)
    db.report(1, other, "taken")
    db.report(1, other, "taken")
    assert other in db.ads           # one person is not enough
    db.report(2, other, "taken")
    assert other not in db.ads


def test_reposts_are_one_ad():
    db, now = DB(":memory:"), int(time.time())
    for i in range(5):
        ingest(db, f"https://t.me/y/{i}", now - 5 + i, "Qizlarga sheriklikka joy bor, Novza metro, narxi 900 ming", False)
    assert len(db.ads) == 1 and next(iter(db.ads.values()))["copies"] == 5 and next(iter(db.ads.values()))["link"].endswith("/4")


def test_deleted_posts_are_not_shown(app):
    app.col.dead = {"https://t.me/x/0"}
    flow(app, 2, "a:kind:share", "a:who:girls", "a:people:1", "a:place:m_any", "a:budget:any", "a:extras:ok", "a:days:d15", "a:confirm:go")
    assert not any("t.me/x/0" in str(b.url) for m in app.bot.sent for row in m.kb or [] for b in row)


@pytest.mark.parametrize("text,mode,want", [
    ("900", "person", (900_000, "UZS")), ("1.2", "person", (1_200_000, "UZS")), ("100", "person", (100, "USD")), ("350$", "total", (350, "USD")), ("450", "total", (450, "USD")),
    ("1 mln 200", "person", (1_200_000, "UZS")), ("900 тыс", "person", (900_000, "UZS")), ("200", "day", (200_000, "UZS")), ("salom", "person", None)])
def test_typed_budget(text, mode, want):
    assert typed_budget(text, mode) == want


def test_typed_place():
    from kvr.normalize import norm
    assert places.find(norm("Новза"))[1] == ["novza"] and places.find(norm("ТУИТ"))[1] == ["tatu"] and places.find(norm("чиланзар"))[0] == ["chilonzor"]


def test_read_channel_page():
    page = ('<div class="tgme_widget_message_wrap x"><div data-post="chan/12"><a class="tgme_widget_message_photo_wrap"></a><div class="tgme_widget_message_text js-message_text" dir="auto">Salom<br/>bo&#39;sh</div>'
            '<time datetime="2026-12-14T10:00:00+00:00">')
    assert read_page(page) == [("https://t.me/chan/12", 1797242400, "Salom\nbo'sh", True)]


def test_rule_change_reads_stored_ads_again():
    db = seed(DB(":memory:"))
    n, some = len(db.ads), min(db.ads)
    db.update_ad(some, {**db.ads[some], "price": 1})
    assert reread(db) == (n, 0) and db.ads[some]["price"] == 900_000 and len(db.ads) == n
    assert reread(db) is None


def test_collector_reads_new_first_then_fills_older():
    now = int(time.time())

    class Pages(Collector):
        top, asked = 100, []

        async def page(self, url):
            before = int(url.split("before=")[1]) if "before=" in url else self.top + 1
            self.asked.append(before)
            out = ""
            for i in range(max(1, before - 20), before):  # one post an hour
                at = datetime.fromtimestamp(now - (self.top - i) * 3600, timezone.utc).isoformat()
                out += f'<div class="tgme_widget_message_wrap"><div data-post="c/{i}"><div class="tgme_widget_message_text js-message_text">Qizlarga sheriklikka joy bor, Novza metro, narxi {600 + i} ming</div><time datetime="{at}">'
            return out

    c = Pages(DB(":memory:"))
    assert len(asyncio.run(c.channel("c"))) == 20 and c.asked == [101]
    asyncio.run(c.older("c", pages=2))
    assert len(c.db.ads) == 60 and c.db.get("back:c") == 41
    asyncio.run(c.older("c", pages=9))
    assert len(c.db.ads) == 100 and c.db.get("back:c") == 0
    c.top, c.asked = 130, []
    assert len(asyncio.run(c.channel("c"))) == 30 and c.asked == [131, 111]
