"""Owner statistics: right numbers, and nobody else can open them."""
import asyncio
from types import SimpleNamespace as N

import pytest

from kvr import stats
from tests.test_bot import RATE, FakeBot, FakeCollector, flow, press, seed
from kvr.bot import App
from kvr.db import DB
from kvr.texts import t

CODE = "a-long-secret-code-123"
SEARCH = ("a:kind:share", "a:who:girls", "a:people:2", "a:place:m_metro", "a:metro:novza", "a:metro:ok", "a:budget:1000000UZS", "a:extras:ok", "a:days:d3", "a:confirm:go")


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("ADMIN_CODE", CODE)
    return App(FakeBot(), seed(DB(":memory:")), FakeCollector())


def say(app, uid, text, handler):
    out = []

    async def answer(x, **_):
        out.append(x)
    asyncio.run(handler(N(from_user=N(id=uid), text=text, answer=answer)))
    return out


def test_only_the_owner_sees_statistics(app):
    refuse = [t("use_buttons", "uz")]
    assert say(app, 5, "/stats", app.on_stats) == refuse
    assert say(app, 5, "/admin wrong", app.on_admin) == refuse and say(app, 5, "/admin", app.on_admin) == refuse
    assert app.db.get("owner") is None
    assert say(app, 1, f"/admin {CODE}", app.on_admin) == [t("s_owner", "uz")]
    assert say(app, 5, f"/admin {CODE}", app.on_admin) == refuse        # the place is taken
    before = len(app.bot.sent)
    press(app, 5, 0, "s:stats")
    assert len(app.bot.sent) == before
    press(app, 1, 0, "s:stats")
    assert len(app.bot.sent) == before + 1


def test_no_code_on_the_server_means_no_owner(app, monkeypatch):
    monkeypatch.delenv("ADMIN_CODE")
    assert say(app, 5, "/admin ", app.on_admin) == [t("use_buttons", "uz")] and app.db.get("owner") is None


def test_numbers(app):
    today = stats.today().isoformat()
    for uid in (1, 2, 3):
        flow(app, uid, *SEARCH)
        app.db.touch(uid, today)
        app.db.touch(uid, today)
    app.db.save(2, alerts=1)
    for lang in ("uz", "ru"):
        text = stats.report(app.db, RATE, lang, owner=1)
        assert f"{t('s_users', lang)}: <b>2</b>" in text and f"{t('s_today', lang)} <b>2</b>" in text
        assert f"{t('s_alerts', lang)}: <b>1</b>" in text and f"{t('s_searches', lang)}: <b>2</b>" in text
        assert len(text) < 4096
    assert "Novza 2" in stats.report(app.db, RATE, "uz", owner=1) and "1 mln" in stats.report(app.db, RATE, "uz", owner=1)


def test_empty_database_works():
    assert stats.report(DB(":memory:"), RATE, "uz")


def test_location_is_not_kept_and_delete_removes_everything(app):
    app.db.user(9)
    app.db.touch(9, stats.today().isoformat())
    app.db.searched(9, {"kind": "share", "who": "girls", "where": {"mode": "loc", "point": [41.31, 69.28]}}, 3)
    assert "41.31" not in app.db.c.execute("SELECT query FROM searches").fetchone()[0]
    assert stats.report(app.db, RATE, "ru")
    app.db.forget(9)
    assert not app.db.c.execute("SELECT * FROM searches").fetchall() and not app.db.c.execute("SELECT * FROM activity").fetchall()
