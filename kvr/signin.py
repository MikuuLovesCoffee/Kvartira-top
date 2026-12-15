"""Connect the account that reads groups from the owner's chat with the bot: phone, code on buttons, cloud password if there is one.

The code is tapped on buttons and never written as a message: Telegram cancels a login code that appears in a chat.
A typed cloud password is deleted from the chat at once, and neither is stored or logged."""
import html
import json
import logging
import os
import time

from aiogram.types import InlineKeyboardButton as B

from .groups import folder
from .texts import t

log = logging.getLogger("signin")
KEEP = 900            # an unfinished login is closed after this many seconds
KEEP_PASSWORD = 7200  # longer when only the password is missing: people have to look for it


def make_client(path, api_id, api_hash):
    from telethon import TelegramClient
    return TelegramClient(path, api_id, api_hash, receive_updates=False, device_model="Kvartira Top reader")


class SignIn:
    def __init__(self, admin):
        self.admin, self.db = admin, admin.db
        self.client = None
        self.clear()

    def clear(self):
        self.phone, self.hash, self.length, self.code, self.session, self.began, self.busy, self.locked = "", "", 5, "", "", 0, False, False

    async def say(self, key, *args, rows=()):
        return await self.admin.say(t(key, self.admin.lang(), *args), *rows)

    def retry(self):
        return [[self.admin.b("si_again", "si:again"), self.admin.b("ad_cancel", "si:stop")]]

    @property
    def wants_password(self):
        """Stays true whatever other buttons the owner taps meanwhile."""
        return bool(self.client and self.locked)

    async def ask_password(self):
        hint = ""
        try:
            from telethon.tl.functions.account import GetPasswordRequest
            hint = (await self.client(GetPasswordRequest())).hint or ""
        except Exception as e:
            log.info("no password hint: %s", type(e).__name__)
        hint = t("si_hint", self.admin.lang(), html.escape(hint, quote=False)) if hint else ""
        await self.admin.say(t("si_password", self.admin.lang()) + hint, [self.admin.b("ad_cancel", "si:stop")])

    async def stop(self, keep=False):
        """Close the unfinished login and remove its file."""
        client, session = self.client, self.session
        self.client = None
        if client:
            await client.disconnect()
        if session and not keep:
            for end in (".session", ".session-journal"):
                path = os.path.join(folder(), session + end)
                if os.path.exists(path):
                    os.remove(path)

    async def tick(self):
        """Called by the bot every minute: a login asked for on the server, and cleaning up."""
        phone = self.db.get("signin_phone")
        if phone and self.admin.owner:
            self.db.put("signin_phone", None)
            await self.start(phone)
        elif self.client and time.time() - self.began > (KEEP_PASSWORD if self.locked else KEEP):
            await self.stop()
            self.clear()

    async def start(self, phone):
        digits = "".join(c for c in phone if c.isdigit())
        if not 9 <= len(digits) <= 15:
            return await self.say("si_bad_phone")
        path = os.path.join(folder(), "api.json")
        if not os.path.exists(path):
            return await self.say("si_no_api")
        with open(path) as f:
            api = json.load(f)
        await self.stop()
        self.clear()
        self.phone, self.began, self.session = "+" + digits, time.time(), f"reader-{int(time.time())}"
        try:
            self.client = make_client(os.path.join(folder(), self.session), api["api_id"], api["api_hash"])
            await self.client.connect()
            sent = await self.client.send_code_request(self.phone)
        except Exception as e:
            return await self.failed(e)
        self.hash, self.length = sent.phone_code_hash, getattr(sent.type, "length", None) or 5
        kind = type(sent.type).__name__
        log.info("login code sent: %s, %d digits", kind, self.length)
        await self.say("si_code", self.phone, t("si_app" if kind == "SentCodeTypeApp" else "si_sms", self.admin.lang()), self.length, rows=self.pad())

    def pad(self):
        key = lambda n: B(text=str(n), callback_data=f"m:si:{n}")
        return [[key(n) for n in row] for row in ((1, 2, 3), (4, 5, 6), (7, 8, 9))] + [[B(text="⌫", callback_data="m:si:del"), key(0), self.admin.b("ad_cancel", "si:stop")]]

    async def button(self, what):
        if what == "stop":
            await self.stop()
            self.clear()
            return await self.say("si_stopped")
        if what == "again":
            return await self.start(self.phone) if self.phone else await self.ask()
        if what == "new":
            return await self.ask()
        if self.wants_password:
            return await self.ask_password()
        if not self.client or not self.hash:
            return await self.say("si_over")
        if self.busy:
            return
        if what == "del":
            self.code = self.code[:-1]
        elif what.isdigit() and len(self.code) < self.length:
            self.code += what
        if len(self.code) == self.length:
            self.busy = True
            try:
                await self.enter()
            finally:
                self.busy = False

    def typed(self):
        """Shown as a small pop-up: how many digits are in, not which."""
        return "● " * len(self.code) + "○ " * (self.length - len(self.code)) if self.client and self.hash and not self.locked else None

    async def ask(self):
        self.admin.step("si_phone")
        await self.say("si_phone", rows=[[self.admin.b("back", "src")]])

    async def enter(self):
        code, self.code = self.code, ""
        try:
            await self.client.sign_in(self.phone, code, phone_code_hash=self.hash)
        except Exception as e:
            if type(e).__name__ == "SessionPasswordNeededError":
                self.locked = True
                return await self.ask_password()
            return await self.failed(e)
        await self.done()

    async def password(self, m):
        text = m.text or ""
        try:
            await m.delete()
        except Exception:
            await self.say("si_delete")
        if not self.client:
            return await self.say("si_over")
        try:
            await self.client.sign_in(password=text)
        except Exception as e:
            return await self.failed(e)
        await self.done()

    async def failed(self, e):
        name = type(e).__name__
        log.warning("login step failed: %s", name)
        if name == "PhoneCodeInvalidError":
            return await self.say("si_wrong", rows=self.pad())
        if name == "PasswordHashInvalidError":
            return await self.say("si_wrong_password")
        await self.stop()
        self.locked = False
        if hasattr(e, "seconds"):
            return await self.say("si_wait", max(1, e.seconds // 60))
        known = {"PhoneCodeExpiredError": "si_expired", "PhoneNumberUnoccupiedError": "si_nobody", "PhoneNumberInvalidError": "si_bad_phone", "SendCodeUnavailableError": "si_later"}
        if name in known:
            return await self.say(known[name], rows=self.retry())
        await self.say("si_error", name, rows=self.retry())

    async def done(self):
        me = await self.client.get_me()
        session = self.session
        await self.stop(keep=True)
        with open(os.path.join(folder(), "api.json")) as f:
            api = json.load(f)
        path = os.path.join(folder(), "reader.json")
        fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"session": session, **api}, f)
        os.chmod(os.path.join(folder(), session + ".session"), 0o600)
        os.replace(path + ".new", path)
        self.clear()
        log.info("reader account connected")
        await self.say("si_done", (me.first_name or "-").replace("<", "").replace("&", ""))
