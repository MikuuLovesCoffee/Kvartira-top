"""Connecting the reader account from the owner's chat. No network: a pretend Telegram account."""
import asyncio
import json
from types import SimpleNamespace as N

import pytest

from kvr import signin
from kvr.bot import App
from kvr.db import DB
from kvr.texts import t
from tests.test_bot import FakeBot, FakeCollector, press

ME, SECRET = 1, "my cloud secret"


class SentCodeTypeApp:
    length = 5


class PhoneCodeInvalidError(Exception):
    pass


class PhoneCodeExpiredError(Exception):
    pass


class PasswordHashInvalidError(Exception):
    pass


class SessionPasswordNeededError(Exception):
    pass


class Account:
    def __init__(self, path, *_):
        self.path, self.password, self.expired, self.sent = path, None, False, []
        open(path + ".session", "w").close()

    async def connect(self):
        pass

    async def disconnect(self):
        pass

    async def __call__(self, request):
        return N(hint="dog <name>")

    async def send_code_request(self, phone):
        self.sent.append(phone)
        return N(phone_code_hash="h", type=SentCodeTypeApp())

    async def sign_in(self, phone=None, code=None, password=None, phone_code_hash=None):
        if password is not None:
            if password != SECRET:
                raise PasswordHashInvalidError
        elif self.expired:
            raise PhoneCodeExpiredError
        elif code != "12345":
            raise PhoneCodeInvalidError
        elif self.password:
            raise SessionPasswordNeededError

    async def get_me(self):
        return N(first_name="Reader")


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("READER_DIR", str(tmp_path))
    monkeypatch.setattr(signin, "make_client", Account)
    (tmp_path / "api.json").write_text('{"api_id": 1, "api_hash": "h"}')
    a = App(FakeBot(), DB(":memory:"), FakeCollector())
    a.db.user(ME)
    a.db.put("owner", ME)
    a.dir = tmp_path
    a.db.put("signin_phone", "998 90 000-00-01")
    asyncio.run(a.admin.signin.tick())
    return a


def tap(app, keys, uid=ME):
    return [press(app, uid, 0, f"m:si:{k}")[0] for k in keys]


def send(app, text):
    gone = []

    async def delete():
        gone.append(1)
    m = N(text=text, from_user=N(id=ME), message_id=5, delete=delete)
    assert app.admin.waiting(m)
    asyncio.run(app.admin.message(m))
    return gone


def last(app):
    return app.bot.sent[-1].text


def test_code_on_buttons(app):
    assert "+998900000001" in last(app) and app.db.get("signin_phone") is None
    asyncio.run(app.admin.signin.tick())
    assert app.admin.signin.client.sent == ["+998900000001"]                   # asked only once
    tap(app, "12345", uid=7)                                                   # a stranger's taps do nothing
    assert tap(app, "19") == ["● ○ ○ ○ ○ ", "● ● ○ ○ ○ "]
    tap(app, ["del", "2", "3", "4", "5"])
    assert last(app) == t("si_done", "uz", "Reader")
    info = json.loads((app.dir / "reader.json").read_text())
    assert info["api_id"] == 1 and (app.dir / (info["session"] + ".session")).exists()


def test_wrong_code_then_password(app):
    app.admin.signin.client.password = True
    tap(app, "99999")
    assert last(app) == t("si_wrong", "uz")
    tap(app, "12345")
    assert last(app).startswith(t("si_password", "uz")) and "dog &lt;name&gt;" in last(app)
    press(app, ME, 0, "m:menu")                                                # other buttons do not cancel the question
    press(app, ME, 0, "m:stats")
    tap(app, "1")
    assert last(app).startswith(t("si_password", "uz"))
    app.admin.signin.began -= signin.KEEP + 60
    asyncio.run(app.admin.signin.tick())
    assert send(app, "oops") == [1] and last(app) == t("si_wrong_password", "uz")
    assert send(app, SECRET) == [1] and last(app) == t("si_done", "uz", "Reader")
    stored = str([tuple(r) for r in app.db.c.execute("SELECT * FROM meta")]) + "".join(p.read_text() for p in app.dir.iterdir())
    assert SECRET not in stored and "12345" not in stored


def test_expired_cancel_and_clean_up(app):
    app.admin.signin.client.expired = True
    tap(app, "12345")
    assert last(app) == t("si_expired", "uz") and not list(app.dir.glob("*.session"))
    tap(app, "1")
    assert last(app) == t("si_over", "uz")
    tap(app, ["again"])
    assert "+998900000001" in last(app)
    tap(app, ["stop"])
    assert not list(app.dir.glob("*.session")) and not (app.dir / "reader.json").exists()


def test_without_api_key_it_says_so(app):
    (app.dir / "api.json").unlink()
    press(app, ME, 0, "m:si:new")
    send(app, "+998900000002")
    assert last(app) == t("si_no_api", "uz")
