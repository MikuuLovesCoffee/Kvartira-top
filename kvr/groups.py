"""Read public rental GROUPS. Their posts are not on t.me/s/, so this needs a Telegram account; see login.py.

The account only reads: it joins nothing, writes nothing, and every request that is not in ALLOWED is refused.
Without a login this part sleeps and the rest of the bot works as before."""
import asyncio
import json
import logging
import os
import re
import time

from .collect import BACK_DAYS, EVERY, ingest
from .parse import parse, split

log = logging.getLogger("groups")
ALLOWED = {"GetHistoryRequest", "SearchRequest", "ResolveUsernameRequest", "GetUsersRequest", "GetStateRequest", "GetDifferenceRequest"}  # the last two: Telethon asks them when it connects
LOST = ("AuthKeyUnregisteredError", "AuthKeyDuplicatedError", "SessionRevokedError", "SessionExpiredError", "UserDeactivatedError", "UserDeactivatedBanError", "UnauthorizedError")
WORDS = ("ijara toshkent", "kvartira toshkent", "kvartira ijara", "arenda kvartira", "аренда ташкент", "квартира ташкент", "ижара квартира", "ijara chilonzor", "ijara yunusobod",
         "ijara sergeli", "sherik kerak", "sheriklikka", "qizlarga kvartira", "maklersiz ijara", "bezmakler kvartira", "talabalarga ijara")
TITLE = re.compile(r"ijar|kvar|kvr|arend|аренд|квар|ижар|sherik|шерик|makler|макл|подсел", re.I)
MAX_GROUPS = 60
LOOK_EVERY = 86400       # search for new groups once a day
AGAIN = 14 * 86400       # a group that did not fit is checked again after this


def folder():
    return os.environ.get("READER_DIR") or os.path.dirname(os.path.abspath(os.environ.get("DB_PATH", "kvr.db")))


def make_client(path, api_id, api_hash):
    from telethon import TelegramClient

    class ReadOnly(TelegramClient):
        async def __call__(self, request, *a, **kw):
            for r in request if isinstance(request, (list, tuple)) else [request]:
                if type(r).__name__ not in ALLOWED:
                    raise RuntimeError(f"refused, read-only: {type(r).__name__}")
            return await super().__call__(request, *a, **kw)

    return ReadOnly(path, api_id, api_hash, receive_updates=False, flood_sleep_threshold=30, device_model="Kvartira Top reader")


class Groups:
    def __init__(self, db, tell=None, tick=None):
        self.db, self.tell, self.tick = db, tell, tick
        self.client, self.opened, self.pause = None, None, 0

    def names(self):
        off = {n.lower() for n in self.db.get("sources_off", [])}
        return [n for n in self.db.get("groups", []) if n.lower() not in off][:MAX_GROUPS]

    @property
    def on(self):
        return self.client is not None

    @staticmethod
    def login_stamp():
        path = os.path.join(folder(), "reader.json")
        return os.path.getmtime(path) if os.path.exists(path) else None

    async def connect(self):
        """True when a logged-in reader is ready. A new login is picked up without a restart."""
        path = os.path.join(folder(), "reader.json")
        if not os.path.exists(path):
            await self.close()
            return False
        stamp = os.path.getmtime(path)
        if self.client and self.opened == stamp:
            return True
        await self.close()
        with open(path) as f:
            info = json.load(f)
        client = make_client(os.path.join(folder(), info["session"]), info["api_id"], info["api_hash"])
        try:
            await client.connect()
            ready = await client.is_user_authorized()
        except BaseException:
            await client.disconnect()
            raise
        if not ready:
            await client.disconnect()
            await self.lost("not logged in")
            return False
        self.client, self.opened = client, stamp
        log.info("group reader connected")
        return True

    async def close(self):
        if self.client:
            await self.client.disconnect()
        self.client = None

    async def lost(self, why):
        """Telegram ended the login: stop trying and tell the owner."""
        log.warning("group reader login lost: %s", why)
        await self.close()
        path = os.path.join(folder(), "reader.json")
        if os.path.exists(path):
            os.replace(path, path + ".off")
        if self.tell:
            await self.tell()

    async def messages(self, name, limit, after=0):
        """[(link, time, text, has photo, id)] newest first"""
        out = []
        async for m in self.client.iter_messages(name, limit=limit, min_id=after):
            at = int(m.date.timestamp())
            if at < time.time() - BACK_DAYS * 86400:
                break
            out.append((f"https://t.me/{name}/{m.id}", at, m.message or "", bool(m.photo), m.id))
        return out

    async def fits(self, name):
        """(posts of the last week among the last 100, rental ads among them)"""
        posts = [p for p in await self.messages(name, 100) if time.time() - p[1] < 7 * 86400]
        return len(posts), sum(any(parse(x) for x in split(p[2])) for p in posts if p[2])

    async def add(self, name):
        """The owner adds a group by hand. Returns (posts, ads), or None when it cannot be read."""
        try:
            posts, ads = await self.fits(name)
        except Exception as e:
            log.info("group not readable: %r", e)
            return None
        if name.lower() not in {n.lower() for n in self.db.get("groups", [])}:
            self.db.put("groups", self.db.get("groups", []) + [name])
        return posts, ads

    async def find(self):
        """Telegram's own search for rental groups. A group joins when at least 5 of its recent posts, and one in five, are Tashkent rental ads."""
        if time.time() - self.db.get("groups_looked", 0) < LOOK_EVERY:
            return []
        from telethon.tl.functions.contacts import SearchRequest
        self.db.put("groups_looked", int(time.time()))
        refused = {k: v for k, v in self.db.get("groups_refused", {}).items() if time.time() - v < AGAIN}
        known = {n.lower() for n in self.db.get("groups", []) + self.db.get("sources_off", [])} | set(refused)
        seen, found = {}, []
        for q in WORDS:
            for ch in (await self.client(SearchRequest(q=q, limit=50))).chats:
                if getattr(ch, "megagroup", False) and getattr(ch, "username", None) and TITLE.search(ch.title or ""):
                    seen[ch.username.lower()] = ch.username
            await asyncio.sleep(2)
        for low, name in seen.items():
            if low in known or len(self.db.get("groups", [])) >= MAX_GROUPS:
                continue
            posts, ads = await self.fits(name)
            if ads >= 5 and ads >= 0.2 * posts:
                self.db.put("groups", self.db.get("groups", []) + [name])
                found.append(name)
            else:
                refused[low] = int(time.time())
                self.db.put("groups_refused", refused)
            await asyncio.sleep(2)
        log.info("groups found: %d of %d", len(found), len(seen))
        return found

    async def read(self, name):
        mark, new = self.db.get("gmark:" + name, 0), []
        posts = await self.messages(name, 500 if mark else 1000, mark)
        for link, at, text, photo, _ in reversed(posts):
            if text:
                new += ingest(self.db, link, at, text, photo, name)
            await asyncio.sleep(0)  # let the bot answer people in between
        if posts:
            self.db.put("gmark:" + name, posts[0][4])
        return new

    async def round(self):
        """Returns how many new ads came."""
        if time.time() < self.pause or not await self.connect():
            return 0
        new = bad = 0
        try:
            await self.find()
            for name in self.names():
                try:
                    new += len(await self.read(name))
                except Exception as e:
                    if type(e).__name__ in LOST or hasattr(e, "seconds"):
                        raise
                    bad += 1  # renamed, deleted or closed
                    log.info("group skipped: %r", e)
                await asyncio.sleep(1.5)
        except Exception as e:
            if type(e).__name__ in LOST:
                await self.lost(type(e).__name__)
            elif hasattr(e, "seconds"):  # Telegram asks to slow down
                self.pause = time.time() + e.seconds + 60
                log.warning("groups pause for %d s", e.seconds)
            else:
                raise
        log.info("groups round: %d groups, %d new ads, %d skipped", len(self.names()), new, bad)
        return new

    async def forever(self):
        """Looks for a login every minute, reads the groups every EVERY seconds."""
        due, last = 0, None
        while True:
            try:
                if self.tick:
                    await self.tick()
                stamp = self.login_stamp()
                if time.time() >= due or stamp != last:  # a new login is read at once
                    last, due = stamp, time.time() + EVERY
                    await self.round()
            except Exception:
                log.exception("groups round failed")
            await asyncio.sleep(60)
