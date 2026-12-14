"""The owner's menu: links, message to everyone, promoted ads, channel. Nobody else can use it."""
import asyncio
import time
from types import SimpleNamespace as N

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from kvr import cards
from kvr.bot import App
from kvr.collect import ingest
from kvr.db import DB
from kvr.texts import t
from tests.test_bot import RATE, FakeBot, FakeCollector, flow, press, seed

ME, GIRL, BOY = 1, 2, 3
SEARCH = lambda who: ("a:kind:either", f"a:who:{who}", "a:people:1", "a:place:m_any", "a:budget:any", "a:rooms:ok", "a:extras:ok", "a:days:d15", "a:confirm:go")


class Bot(FakeBot):
    def __init__(self):
        super().__init__()
        self.copies, self.blocked, self.deleted = [], set(), set()

    async def send_message(self, uid, text, reply_markup=None, **kw):
        m = await super().send_message(uid, text, reply_markup, **kw)
        m.to = uid
        return m

    async def copy_message(self, to, source, msg, reply_markup=None):
        if to in self.blocked:
            raise TelegramForbiddenError(method=None, message="blocked")
        if msg in self.deleted:
            raise TelegramBadRequest(method=None, message="message to copy not found")
        self.copies.append((to, msg, reply_markup))


@pytest.fixture
def app():
    a = App(Bot(), seed(DB(":memory:")), FakeCollector())
    for uid in (ME, GIRL, BOY):
        a.db.user(uid)
    a.db.put("owner", ME)
    return a


def say(app, uid, text, mid=500):
    out = []

    async def answer(x, **_):
        out.append(x)
    m = N(from_user=N(id=uid, full_name="Ali <x>", username=None), text=text, message_id=mid, answer=answer)
    if app.admin.waiting(m):
        asyncio.run(app.admin.message(m))
    elif text.startswith("/start") or text.startswith("/new"):
        asyncio.run(app.on_start(m))
    elif text == "/reklama":
        asyncio.run(app.on_advertise(m))
    else:
        asyncio.run(app.on_text(m))
    return out


def tap(app, data, uid=ME):
    press(app, uid, 0, data)


def last(app):
    return app.bot.sent[-1]


def test_every_menu_button_is_for_the_owner_only(app):
    asyncio.run(app.admin.menu())
    for data in [b.callback_data for row in last(app).kb for b in row] + ["m:newlink", "m:newpromo", "m:send:5", "m:chon", "m:chnow", "m:pdays:3", "m:pwho:all", "m:pstop:1"]:
        before, copies = len(app.bot.sent), len(app.bot.copies)
        tap(app, data, GIRL)
        assert len(app.bot.sent) == before and len(app.bot.copies) == copies
        tap(app, data, ME)
        assert len(app.bot.sent) > before, data


def test_links_count_where_people_came_from(app):
    tap(app, "m:newlink")
    say(app, ME, "плохое имя!")
    assert last(app).text == t("ad_link_bad", "uz")
    say(app, ME, "TikTok Reklama")
    assert "start=tiktok_reklama" in last(app).text
    say(app, 50, "/start tiktok_reklama")
    say(app, 50, "/start instagram")                                   # the first link stays
    say(app, 51, "/start <script>")
    assert app.db.user(50)["source"] == "tiktok_reklama" and app.db.user(51)["source"] is None
    tap(app, "m:links")
    assert "<b>tiktok_reklama</b>: 1 / 1 / 0" in last(app).text


def test_message_to_everyone(app):
    app.bot.blocked = {BOY}
    app.db.user(4)
    press(app, 4, 0, "w:off")                                          # does not want news
    tap(app, "m:cast")
    say(app, ME, "Yangilik", 777)
    assert app.bot.copies == [(ME, 777, app.bot.copies[0][2])]          # only the preview so far

    async def go():
        await app.admin.cast_start(777)
        await app.admin.cast_start(777)                                # pressed twice
        await app.admin.task
    asyncio.run(go())
    assert [c[0] for c in app.bot.copies[1:]] == [GIRL]                 # owner and the one who opted out are skipped
    assert t("ad_cast_done", "uz", 1, 1) == last(app).text and app.db.user(BOY)["blocked"] == 1
    app.db.touch(BOY, "2026-12-14", "Vali", None)
    assert app.db.user(BOY)["blocked"] == 0                             # came back


def test_message_goes_on_after_a_restart(app):
    app.db.put("cast", {"msg": 9, "upto": GIRL, "sent": 1, "lost": 0})

    async def go():
        app.admin.resume()
        await app.admin.task
    asyncio.run(go())
    assert [c[0] for c in app.bot.copies] == [BOY] and app.db.get("cast") is None


def make_promo(app, who="girls"):
    tap(app, "m:newpromo")
    say(app, ME, "Mebel arzon!", 900)
    say(app, ME, "+998 90 000 00 01 <a>")
    tap(app, f"m:pwho:{who}")
    tap(app, "m:pdays:7")
    app.bot.copies.clear()


def test_promoted_ad_is_marked_targeted_and_counted(app):
    make_promo(app)
    flow(app, GIRL, *SEARCH("girls"))
    flow(app, BOY, *SEARCH("boys"))
    assert [c[:2] for c in app.bot.copies] == [(GIRL, 900)]
    button = app.bot.copies[0][2].inline_keyboard[0][0]
    assert "Reklama" in button.text
    tap(app, button.callback_data, GIRL)
    assert "+998 90 000 00 01 &lt;a&gt;" in last(app).text and last(app).to == GIRL
    r = app.db.c.execute("SELECT * FROM promos").fetchone()
    assert (r["shows"], r["taps"]) == (1, 1)
    tap(app, "m:pstop:1")
    app.bot.copies.clear()
    flow(app, GIRL, *SEARCH("girls"))
    assert not app.bot.copies


def test_promoted_ad_stops_when_time_is_over_or_message_deleted(app):
    make_promo(app, "all")
    app.bot.deleted = {900}
    flow(app, GIRL, *SEARCH("girls"))
    assert app.db.c.execute("SELECT active FROM promos").fetchone()[0] == 0
    app.bot.deleted = set()
    app.db.c.execute("UPDATE promos SET active=1, until=?", (int(time.time()) - 1,))
    flow(app, GIRL, *SEARCH("girls"))
    assert not app.bot.copies


def test_reklama_is_switched_off(app):
    assert app.on_advertise not in [h.callback for h in app.dp.message.handlers]
    assert "/reklama" not in t("help", "uz") + t("help", "ru")
    app.db.save(GIRL, step="adreq")                                     # asked before it was switched off
    assert say(app, GIRL, "Mebel") == [t("use_buttons", "uz")] and not [m for m in app.bot.sent if m.to == ME]


def test_advertisers_write_to_the_owner(app, monkeypatch):
    monkeypatch.setattr("kvr.bot.ADVERTISE", True)
    for _ in range(5):
        say(app, GIRL, "/reklama")
        assert say(app, GIRL, "Mebel <b>") == [t("adreq_ok", "uz")]
    got = [m for m in app.bot.sent if m.to == ME]
    assert len(got) == 3 and "Mebel &lt;b&gt;" in got[0].text and "tg://user?id=2" in got[0].text


def join(app, by=ME, status="administrator"):
    asyncio.run(app.admin.member(N(chat=N(type="channel", id=-100, title="Kvartira <Top>", username="kv"), from_user=N(id=by), new_chat_member=N(status=status, can_post_messages=True))))


def test_channel_posts_only_when_the_owner_says_so(app, monkeypatch):
    class Noon(cards.datetime):
        @classmethod
        def now(cls, tz=None):
            return super().now(tz).replace(hour=12)
    monkeypatch.setattr("kvr.admin.datetime", Noon)
    join(app, by=GIRL)
    assert app.db.get("channel") is None                                # someone else's channel
    join(app)
    posts = lambda: [m for m in app.bot.sent if m.to == -100]
    asyncio.run(app.admin.channel_tick())
    assert not posts()                                                  # connected but not switched on
    tap(app, "m:chon")
    asyncio.run(app.admin.channel_tick())
    asyncio.run(app.admin.channel_tick())                               # too early for the next one
    assert len(posts()) == 1
    assert [b.url for row in posts()[0].kb for b in row][1].endswith("start=kanal")
    while asyncio.run(app.admin.post(app.db.get("channel"))):
        pass
    texts = [p.text for p in posts()]
    assert len(set(texts)) == len(texts) and app.db.get("channel")["on"]
    join(app, status="left")
    assert app.db.get("channel") is None


def test_channel_post_has_no_phone_number():
    db = DB(":memory:")
    ingest(db, "https://t.me/x/1", int(time.time()), "Chilonzor tumani qizlarga sheriklikka 2 ta joy bor, narxi 900 ming, tel +998 90 000 00 01", True, "x")
    ad = next(iter(db.ads.values()))
    assert ad["phones"] and "900000001" not in cards.post(ad, RATE).replace(" ", "") and "#Chilonzor #qizlarga" in cards.post(ad, RATE)


def test_results_have_a_share_button_and_help_is_clean(app):
    flow(app, GIRL, *SEARCH("girls"))
    urls = [b.url for m in app.bot.sent for row in m.kb or [] for b in row if b.url]
    assert any(u.startswith("https://t.me/share/url?url=https%3A%2F%2Ft.me%2FKvartiraTopAI%3Fstart%3Dshare") for u in urls)
    assert "saqlayman" not in t("help", "uz") and "храню" not in t("help", "ru")


def test_no_broken_line_breaks_in_texts():
    from kvr.texts import T
    assert not [k for k, v in T.items() for x in v if "\\n" in x or x.count("<b>") != x.count("</b>")]


def test_blocking_the_bot_is_noticed_at_once(app):
    change = lambda status: asyncio.run(app.admin.member(N(chat=N(type="private", id=GIRL), from_user=N(id=GIRL), new_chat_member=N(status=status))))
    change("kicked")
    assert GIRL not in app.admin.audience()
    change("member")
    assert GIRL in app.admin.audience()


def test_only_the_owner_can_delete_a_person(app):
    app.db.touch(GIRL, "2026-12-14", "Lola", "lola_t")
    ask = lambda uid: asyncio.run(app.on_delete(N(from_user=N(id=uid), text="/delete", answer=lambda *a, **k: asyncio.sleep(0))))
    ask(GIRL)
    press(app, GIRL, 0, f"m:delgo:{BOY}")
    assert app.db.user(GIRL)["name"] == "Lola" and app.db.c.execute("SELECT count(*) FROM users").fetchone()[0] == 3
    assert "/delete" not in t("help", "uz") + t("help", "ru")
    ask(ME)
    say(app, ME, "@nobody_here")
    assert last(app).text == t("ad_del_none", "uz")
    say(app, ME, "²")
    assert last(app).text == t("ad_del_none", "uz")
    say(app, ME, "@Lola_T")
    assert "Lola" in last(app).text and app.db.user(GIRL)["name"] == "Lola"      # asks first
    tap(app, f"m:delgo:{GIRL}")
    tap(app, f"m:delgo:{ME}")                                                   # the owner cannot delete themselves
    assert [r[0] for r in app.db.c.execute("SELECT id FROM users ORDER BY id")] == [ME, BOY]
