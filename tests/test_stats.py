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
SEARCH = ("a:kind:share", "a:who:girls", "a:people:2", "a:place:m_metro", "a:metro:novza", "a:metro:ok", "a:budget:1000000UZS", "a:budget:ok", "a:extras:ok", "a:days:d3", "a:confirm:go")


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


def test_people_list_is_for_the_owner_only(app):
    async def get_chat(uid):
        if uid == 41:
            raise RuntimeError("chat not found")
        return N(full_name="Old User", username=None)
    app.bot.get_chat = get_chat
    day = stats.today().isoformat()
    app.db.touch(7, day, "Ali <b>&", "ali_test")
    app.db.touch(8, day, "Noname", None)
    app.db.user(40)
    app.db.user(41)
    assert say(app, 7, "/users", app.on_users) == [t("use_buttons", "uz")]
    press(app, 7, 0, "u:0")
    assert not app.bot.sent
    say(app, 1, f"/admin {CODE}", app.on_admin)
    say(app, 1, "/users", app.on_users)
    text = app.bot.sent[-1].text
    assert 'href="https://t.me/ali_test">Ali &lt;b&gt;&amp;</a> @ali_test' in text and 'href="tg://user?id=8">Noname' in text
    assert "Old User" in text and "tg://user?id=41" in text and "id=1\"" not in text
    for uid in range(100, 130):
        app.db.touch(uid, day, "X" * 64, "u" * 32)
    press(app, 1, 0, "u:0")
    assert [b.callback_data for b in app.bot.sent[-1].kb[0]] == ["u:20"] and len(app.bot.sent[-1].text) <= 4096
    press(app, 1, 0, "u:20")
    assert [b.callback_data for b in app.bot.sent[-1].kb[0]] == ["u:0"]
    app.db.forget(7)
    assert "ali_test" not in str([tuple(r) for r in app.db.people(1, 0, 99)])


def test_old_database_gets_the_new_columns(tmp_path):
    import sqlite3
    c = sqlite3.connect(tmp_path / "old.db")
    c.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, lang TEXT DEFAULT 'uz', step TEXT, msg INTEGER, draft TEXT DEFAULT '{}', query TEXT, alerts INTEGER DEFAULT 0, alert_from INTEGER DEFAULT 0, created INTEGER)")
    c.execute("INSERT INTO users(id, created) VALUES(5, 1)")
    c.commit()
    c.close()
    db = DB(str(tmp_path / "old.db"))
    db.touch(5, "2026-12-14", "Ali", None)
    assert db.user(5)["name"] == "Ali"
