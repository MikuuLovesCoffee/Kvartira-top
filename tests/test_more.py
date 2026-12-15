"""Price drops, saved ads, the same flat from several agents, district + metro together, and the group reader."""
import asyncio
import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace as N

import pytest

from kvr import cards
from kvr import groups as G
from kvr.collect import ingest
from kvr.db import DB, MAX_SAVED
from kvr.match import search
from kvr.parse import parse
from kvr.texts import t
from tests.test_bot import RATE, WHOLE, app, flow, go, marked, press  # noqa: F401

FLAT = "Chilonzor 19 kvartal 2/3/4 kvartira oilaga ijaraga beriladi, muzlatgich va kir yuvish mashinasi bor, narxi {}$ +998900000001"
ANY = dict(kind="whole", where={"mode": "any"}, days=15)


@pytest.fixture(autouse=True)
def day(monkeypatch):
    monkeypatch.setattr(cards, "night", lambda: False)


def put(db, link, text, ago=60):
    return ingest(db, f"https://t.me/{link}", int(time.time()) - ago, text, True, "x")


def texts(app, since=0):
    return [m.text for m in app.bot.sent[since:]]


# --- price drops -------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("head,was,price,cur", [
    ("📉 NARX TUSHDI: 450$ ➡ 400$", 450, 400, "USD"), ("🔥 NARXI TUSHDI: 1,200,000 so'm ➡ 1,100,000 so'm (-100,000)", 1_200_000, 1_100_000, "UZS"), ("📉 NARX TUSHDI: 900,000 ➡ 850,000 UZS", 900_000, 850_000, "UZS")])
def test_the_new_price_is_read_not_the_old_one(head, was, price, cur):
    ad = parse(head + "\n🏢 2 xonali kvartira (Ijara)\n📍 Manzil: Chilonzor tumani\n💰 Narxi: 1 $")
    assert (ad["was"], ad["price"], ad["cur"]) == (was, price, cur)


def test_floor_and_price_written_together():
    assert parse("CHILANZAR 13\n2/4/4.400$\nOILA kvartira\nHAMMA SHAROITLARI BOR")["price"] == 400


def test_edited_post_and_repost_change_the_price():
    db = DB(":memory:")
    ad_id = put(db, "a/1", FLAT.format(500), 900)[0]
    assert put(db, "a/1", FLAT.format(450)) == [] and db.ads[ad_id]["price"] == 450 and db.ads[ad_id]["was"] == 500      # edited
    assert put(db, "b/7", FLAT.format(400), 30) == [] and db.ads[ad_id]["price"] == 400 and len(db.ads) == 1                # posted again
    assert [(d["was"], d["price"]) for d in db.drops(0)] == [(450, 400), (500, 450)]
    put(db, "b/8", FLAT.format(500), 20)
    put(db, "b/9", FLAT.format(400), 10)
    assert len(db.drops(0)) == 2 and len(db.ads) == 1                                                                       # up and down again is not news
    put(db, "b/10", FLAT.format(380).replace("Chilonzor 19 kvartal", "Chilonzor 20 kvartal"), 5)
    assert len(db.ads) == 2                                                                                                 # another flat of the same agent


def test_a_misread_price_is_not_a_drop():
    db = DB(":memory:")
    text = "Arenda\nChilonzor 6 kvartal \n1.2/3/4. 600 $ ( deposit )\n2 ta qizlarga beriladi kvartira, sherikka\nArentr Qator tol Parus"
    put(db, "a/1", text, 900)
    put(db, "a/1", text + "\n\nЭнди ҳар бир каналда фақат ўзига мос нархдаги уйлар жойланади.\n\n🏘 200$ – 450$ (Ҳамёнбоп уйлар)")
    assert [a["price"] for a in db.ads.values()] == [600] and not db.drops(0)
    put(db, "a/1", text.replace("600", "200"))
    assert not db.drops(0)


def test_drop_alert_comes_once_and_only_when_it_fits(app):
    ad_id = put(app.db, "a/1", FLAT.format(500), 900)[0]
    flow(app, 1, "a:kind:whole", "a:place:m_any", "a:budget:400USD", "a:budget:ok", "a:rooms:ok", "a:extras:ok", "a:days:d15", "a:confirm:go")
    press(app, 1, 0, "s:on")
    n = len(app.bot.sent)
    asyncio.run(app.alerts())
    put(app.db, "a/1", FLAT.format(450))
    asyncio.run(app.alerts())
    assert len(app.bot.sent) == n                     # cheaper, but still over the budget
    put(app.db, "a/1", FLAT.format(390))
    asyncio.run(app.alerts())
    asyncio.run(app.alerts())
    assert len(app.bot.sent) == n + 1 and "$450 → $390" in texts(app)[-1] and t("was", "uz", "$450") in texts(app)[-1] and app.db.ads[ad_id]["price"] == 390


# --- saved ads ---------------------------------------------------------------------------------------------------------
def test_saved_list_and_notices(app):
    ad_id = put(app.db, "a/1", FLAT.format(500), 900)[0]
    other = put(app.db, "a/2", "Sergeli 7 mavze 3 xonali kvartira oilaga ijaraga beriladi narxi 350$ @owner_test")[0]
    assert press(app, 5, 0, f"k:add:{ad_id}") == [t("sv_done", "uz")] and press(app, 5, 0, f"k:add:{other}") and press(app, 5, 0, "k:add:99999") == [t("sv_miss", "uz")]
    press(app, 5, 0, "k:list")
    m = app.bot.sent[-1]
    assert "$500" in m.text and "+998900000001" in m.text and "@owner_test" in m.text and len(m.kb[0]) == 2
    n = len(app.bot.sent)
    asyncio.run(app.watch_saved())
    assert len(app.bot.sent) == n
    put(app.db, "a/1", FLAT.format(450))
    app.db.gone(other)
    for _ in range(2):
        asyncio.run(app.watch_saved())
    new = texts(app, n)
    assert len(new) == 2 and any("$500 → $450" in x for x in new) and any(t("sv_taken", "uz") in x and "Sergeli" in x for x in new)
    press(app, 5, 0, "k:list")
    m = app.bot.sent[-1]
    assert t("sv_gone", "uz") in m.text and "$450" in m.text
    press(app, 5, m.message_id, f"k:del:{other}")
    assert "Sergeli" not in m.text
    app.db.forget(5)
    assert not app.db.saved(5)


def test_saved_list_has_a_limit_and_fits_one_message(app):
    for i in range(MAX_SAVED + 1):
        ad_id = put(app.db, f"b/{i}", f"Sergeli {i + 1} mavze 3 xonali kvartira oilaga ijaraga beriladi narxi {300 + i}$ +9989000001{i:02}")[0]
        last = press(app, 5, 0, f"k:add:{ad_id}")
    assert last == [t("sv_full", "uz")] and len(app.db.saved(5)) == MAX_SAVED
    press(app, 5, 0, "k:list")                         # the fake bot refuses texts over 4096


# --- the same flat from several agents ---------------------------------------------------------------------------------
def test_repeats_are_one_card_with_links(app):
    put(app.db, "a/1", FLAT.format(390))
    put(app.db, "b/1", FLAT.format(390).replace("900000001", "910000002") + " @agent_two")
    put(app.db, "c/1", "Maklersiz! 2 xona, 2/3/4, Chilonzor 19 kvartal, oila uchun kvartira 390$ +998930000003")
    assert len({a["id"] for a in app.db.ads.values() if a["price"] == 390}) == 3
    found = [a for a in search(list(app.db.ads.values()), ANY, RATE, sort="cheap") if a["price"] == 390]
    assert len(found) == 1 and found[0]["flags"]["nobroker"] and len(found[0]["twins"]) == 2
    flow(app, 1, *WHOLE)
    assert len([x for x in texts(app) if "$390" in x]) == 1 and any('href="https://t.me/b/1"' in x for x in texts(app))
    n = len(app.bot.sent)
    press(app, 1, 0, "s:more")
    assert not any("$390" in x for x in texts(app, n))  # the hidden ones do not come back later


def test_different_flats_stay_apart():
    db = DB(":memory:")
    put(db, "a/1", FLAT.format(400))
    put(db, "a/2", FLAT.format(400).replace("2/3/4", "2/4/4").replace("muzlatgich", "konditsioner") + " ikkinchi uy")
    assert len(search(list(db.ads.values()), ANY, RATE)) == 2


# --- district and metro together ---------------------------------------------------------------------------------------
def test_district_or_metro(app):
    flow(app, 1, "a:kind:either", "a:who:girls", "a:people:1", "a:place:m_district", "a:district:yunusobod")
    go(app, 1, "a:district:also", "a:metro:novza", "n:metro")
    assert {t("m_district", "uz"), t("m_metro", "uz")} == set(marked(app, 1)[0])
    assert app.db.user(1)["draft"]["where"] == {"mode": "mix", "districts": ["yunusobod"], "keys": ["novza"]}
    go(app, 1, "f:place", "a:budget:any", "a:rooms:ok", "a:extras:ok", "a:days:d15")
    assert "Yunusobod yoki Novza yaqinida" in next(m.text for m in app.bot.sent if m.message_id == app.db.user(1)["msg"])
    go(app, 1, "a:confirm:go")
    found = [a["link"][-1] for a in search(list(app.db.ads.values()), app.db.user(1)["query"], RATE)]
    assert sorted(found) == ["0", "3"]                  # Novza share and the Yunusobod flat
    press(app, 1, 0, "s:edit")
    go(app, 1, "e:confirm:place", "a:place:m_metro", "a:metro:novza", "n:metro")
    assert app.db.user(1)["draft"]["where"] == {"mode": "district", "keys": ["yunusobod"]}


# --- groups ------------------------------------------------------------------------------------------------------------
class Flood(Exception):
    seconds = 100


class AuthKeyUnregisteredError(Exception):
    pass


class Reader:
    def __init__(self, chats):
        self.chats, self.fail = chats, None

    async def __call__(self, request):
        return N(chats=[N(megagroup=True, username=n, title="Ijara " + n) for n in self.chats] + [N(megagroup=False, username="chan", title="Ijara"), N(megagroup=True, username="cats", title="Mushuklar")])

    async def iter_messages(self, name, limit, min_id=0):
        if self.fail:
            raise self.fail
        for i, text in sorted(self.chats[name].items(), reverse=True)[:limit]:
            if i > min_id:
                yield N(id=i, date=datetime.fromtimestamp(time.time() - 1000 + i, timezone.utc), message=text, photo=None)

    async def disconnect(self):
        pass


@pytest.fixture
def reader(monkeypatch, tmp_path):
    pytest.importorskip("telethon")
    monkeypatch.setenv("READER_DIR", str(tmp_path))
    real = asyncio.sleep
    monkeypatch.setattr(G.asyncio, "sleep", lambda s: real(0))
    told = []

    async def tell():
        told.append(1)
    g = G.Groups(DB(":memory:"), tell)
    ads = {i: f"Qizlarga sheriklikka joy bor, Novza metro, narxi {700 + i} ming" for i in range(1, 9)}
    client = Reader({"Good_Group": ads, "Chat_Group": {i: "Salom hammaga" for i in range(1, 30)}})
    return N(g=g, client=client, told=told, path=tmp_path / "reader.json")


def ready(r):
    r.path.write_text(json.dumps({"session": "x", "api_id": 1, "api_hash": "h"}))
    r.g.client, r.g.opened = r.client, r.path.stat().st_mtime


def test_without_a_login_nothing_happens(reader):
    assert asyncio.run(reader.g.round()) == 0 and not reader.g.on and not reader.told


def test_groups_are_found_and_read_once(reader):
    ready(reader)
    assert asyncio.run(reader.g.round()) == 8 and reader.g.names() == ["Good_Group"]
    assert all(a["link"].startswith("https://t.me/Good_Group/") for a in reader.g.db.ads.values())
    reader.client.chats["Good_Group"][9] = "Bollarga sheriklikka joy bor, Chorsu metro, narxi 1 mln"
    assert asyncio.run(reader.g.round()) == 1 and asyncio.run(reader.g.round()) == 0
    reader.g.db.put("sources_off", ["good_group"])
    assert reader.g.names() == []


def test_slow_down_and_lost_login(reader):
    ready(reader)
    asyncio.run(reader.g.round())
    reader.client.fail = Flood()
    asyncio.run(reader.g.round())
    assert reader.g.pause > time.time() + 100 and reader.g.on and not reader.told
    reader.g.pause, reader.client.fail = 0, AuthKeyUnregisteredError()
    asyncio.run(reader.g.round())
    assert reader.told == [1] and not reader.g.on and not reader.path.exists()
    assert asyncio.run(reader.g.round()) == 0 and reader.told == [1]


def test_the_account_can_only_read(tmp_path):
    pytest.importorskip("telethon")
    from telethon.tl import functions, types

    async def check():
        client = G.make_client(str(tmp_path / "s"), 1, "h")
        for request in (functions.messages.SendMessageRequest(types.InputPeerSelf(), "x"), functions.channels.JoinChannelRequest(types.InputChannelEmpty()), functions.messages.GetDialogsRequest(None, 0, types.InputPeerSelf(), 1, 0)):
            with pytest.raises(RuntimeError, match="read-only"):
                await client(request)
        client.session.close()
    asyncio.run(check())


def test_failed_start_closes_the_connection_and_a_new_login_is_read_at_once(reader, monkeypatch):
    closed, rounds = [], []

    class Broken:
        async def connect(self):
            raise RuntimeError("no network")

        async def disconnect(self):
            closed.append(1)
    monkeypatch.setattr(G, "make_client", lambda *a: Broken())
    reader.path.write_text(json.dumps({"session": "x", "api_id": 1, "api_hash": "h"}))
    with pytest.raises(RuntimeError):
        asyncio.run(reader.g.round())
    assert closed == [1] and not reader.g.on

    reader.path.unlink()
    ticks = iter(range(5))

    async def tick():
        if (n := next(ticks)) == 2:
            reader.path.write_text("{}")
        if n == 4:
            raise asyncio.CancelledError

    async def count():
        rounds.append(reader.path.exists())
    reader.g.tick, reader.g.round = tick, count
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(reader.g.forever())
    assert rounds == [False, True]                     # once at the start, once when the login appeared, then not before EVERY


def test_the_library_may_do_what_it_needs_to_connect():
    assert {"GetStateRequest", "GetDifferenceRequest", "GetUsersRequest", "GetHistoryRequest"} <= G.ALLOWED
    assert not [n for n in G.ALLOWED if not n.startswith(("Get", "Search", "Resolve"))]
