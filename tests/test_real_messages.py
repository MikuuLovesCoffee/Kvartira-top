"""Messages go through aiogram's own dispatcher here, the way they come from Telegram."""
import asyncio
import inspect
import time

import pytest
from aiogram import Bot
from aiogram.types import Chat, Message, Update, User

from kvr.bot import App
from kvr.db import DB
from kvr.texts import t
from tests.test_bot import FakeCollector, seed

ME, GUEST = 1, 2


class Telegram(Bot):
    """A real bot object whose requests stay here."""
    def __init__(self):
        super().__init__("1:test")
        self.out = []

    async def __call__(self, method, request_timeout=None):
        self.out.append(method)
        if type(method).__name__ in ("SendMessage", "EditMessageText"):
            return Message(message_id=100 + len(self.out), date=int(time.time()), chat=Chat(id=method.chat_id, type="private"), text=method.text)
        return True


@pytest.fixture
def app():
    a = App(Telegram(), seed(DB(":memory:")), FakeCollector())
    for uid in (ME, GUEST):
        a.db.user(uid)
    a.db.put("owner", ME)
    return a


def write(app, uid, *texts):
    async def go():
        for i, text in enumerate(texts):
            m = Message(message_id=10 + i, date=int(time.time()), chat=Chat(id=uid, type="private"), from_user=User(id=uid, is_bot=False, first_name="X"), text=text)
            await app.dp.feed_update(app.bot, Update(update_id=i + 1, message=m))
    n = len(app.bot.out)
    asyncio.run(go())
    return app.bot.out[n:]


def test_typed_place_and_budget(app):
    app.db.save(GUEST, step="place", draft={"kind": "whole"})
    write(app, GUEST, "Новза")
    u = app.db.user(GUEST)
    assert u["step"] == "budget" and u["draft"]["where"]["keys"] == ["novza"]
    write(app, GUEST, "200-400$")
    assert app.db.user(GUEST)["draft"]["budget"] == {"min": 200, "max": 400, "cur": "USD", "per": "total"}


def test_owner_answers_reach_the_menu_and_guests_do_not(app):
    app.admin.step("link")
    write(app, GUEST, "guest_link")
    assert not app.db.get("links")
    write(app, ME, "tiktok")
    assert app.db.get("links") == ["tiktok"]


def test_cloud_password_is_read_and_deleted(app):
    class Account:
        async def sign_in(self, password):
            raise type("PasswordHashInvalidError", (Exception,), {})
    app.admin.signin.client, app.admin.signin.locked = Account(), True
    out = write(app, ME, "secret")
    assert "DeleteMessage" in [type(x).__name__ for x in out] and t("si_wrong_password", "uz") in [getattr(x, "text", "") for x in out]
    assert "DeleteMessage" not in [type(x).__name__ for x in write(app, GUEST, "secret")]


def test_commands(app):
    for text in ("/start", "/new", "/find", "/saved", "/stop", "/lang", "/help", "/admin", "/stats", "/users", "hello"):
        for uid in (ME, GUEST):
            assert write(app, uid, text), text


def test_nothing_runs_in_another_thread(app):
    for observer in app.dp.observers.values():
        for h in observer.handlers:
            assert inspect.iscoroutinefunction(inspect.unwrap(h.callback))
            for f in h.filters or []:
                call = getattr(f.callback, "__func__", f.callback)
                assert f.magic or f.awaitable or not str(getattr(call, "__module__", "")).startswith("kvr"), call
