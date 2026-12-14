"""Finding new channels, and the owner's control over the list."""
import asyncio
import time
from datetime import datetime, timezone

import pytest

from kvr.bot import App
from kvr.collect import CHECK_AGAIN, SOURCES, Collector
from kvr.db import DB
from kvr.texts import t
from tests.test_admin import ME, Bot, last, say, tap

AD = "Qizlarga sheriklikka joy bor, Novza metro, narxi {} ming"


def page(name, texts, days=0):
    at = datetime.fromtimestamp(time.time() - days * 86400 - 60, timezone.utc).isoformat()
    return "".join(f'<div class="tgme_widget_message_wrap"><div data-post="{name}/{i}"><div class="tgme_widget_message_text js-message_text">{x}</div><time datetime="{at}">' for i, x in enumerate(texts, 1))


class Web(Collector):
    pages, asked = {}, []

    async def page(self, url):
        name = url.split("/s/")[1].split("?")[0]
        self.asked.append(name)
        return self.pages.get(name, "")


@pytest.fixture
def col():
    c = Web(DB(":memory:"))
    c.asked = []
    c.pages = {
        SOURCES[0]: page(SOURCES[0], [AD.format(900) + " @new_rent_channel @some_owner @SherikTopBot", "Boshqa kanal: t.me/shoes_shop va https://t.me/old_rent/55"]),
        "new_rent_channel": page("new_rent_channel", [AD.format(800 + i) for i in range(5)]),
        "shoes_shop": page("shoes_shop", ["Krossovka 200 ming"] * 9 + [AD.format(700)]),
        "old_rent": page("old_rent", [AD.format(800 + i) for i in range(5)], days=30)}
    return c


def test_new_rental_channel_joins_by_itself(col):
    asyncio.run(col.channel(SOURCES[0]))
    names = {r["name"] for r in col.db.c.execute("SELECT name FROM candidates")}
    assert names == {"new_rent_channel", "some_owner", "shoes_shop", "old_rent"}            # no bots, not itself
    assert asyncio.run(col.discover()) == ["new_rent_channel"]                              # not the shop, not the dead one
    assert "new_rent_channel" in col.sources() and len(col.sources()) == len(SOURCES) + 1
    asyncio.run(col.channel("new_rent_channel"))
    assert any(a["chat"] == "new_rent_channel" for a in col.db.ads.values())
    col.asked.clear()
    assert asyncio.run(col.discover()) == [] and not col.asked                              # checked names wait two weeks
    col.db.c.execute("UPDATE candidates SET checked=?", (int(time.time()) - CHECK_AGAIN - 5,))
    assert asyncio.run(col.discover()) == [] and "shoes_shop" in col.asked and "new_rent_channel" not in col.asked


def test_owner_controls_the_list(col):
    app = App(Bot(), col.db, col)
    for uid in (ME, 2):
        app.db.user(uid)
    app.db.put("owner", ME)
    tap(app, "m:srcadd")
    say(app, ME, "!!!")
    assert last(app).text == t("ad_src_bad", "uz")
    say(app, ME, "https://t.me/closed_group")
    assert last(app).text == t("ad_src_closed", "uz")
    say(app, ME, "https://t.me/new_rent_channel/12?single")
    assert last(app).text == t("ad_src_added", "uz", "new_rent_channel", 5, 5) and "new_rent_channel" in col.sources()
    tap(app, "m:srcoff")
    say(app, ME, "@New_Rent_Channel")
    assert "new_rent_channel" not in col.sources()
    col.remember("x", "@new_rent_channel")
    assert asyncio.run(col.discover()) == []                                                # switched off stays off
    tap(app, "m:srcoff")
    say(app, ME, SOURCES[1])
    assert SOURCES[1] not in col.sources()
    tap(app, "m:src")
    assert len(last(app).text) <= 4096 and str(len(SOURCES) - 1) in last(app).text
    tap(app, "m:srcadd")
    say(app, ME, "new_rent_channel")
    assert col.sources().count("new_rent_channel") == 1
    before = len(app.bot.sent)
    tap(app, "m:src", 2)
    assert len(app.bot.sent) == before


def test_restart_in_the_middle_loses_nothing(col):
    col.pages["second_rent"] = page("second_rent", [AD.format(600 + i) for i in range(5)])
    col.remember("x", "@new_rent_channel")
    col.remember("x", "@new_rent_channel @second_rent")
    look = col.look

    async def stop_at_second(name):
        if name == "second_rent":
            raise asyncio.CancelledError
        return await look(name)
    col.look = stop_at_second
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(col.discover())
    assert "new_rent_channel" in col.sources()
    col.look = look
    assert asyncio.run(col.discover()) == ["second_rent"]
