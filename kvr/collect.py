"""Read public channel pages (t.me/s/<channel>) without any Telegram account and turn posts into ads."""
import asyncio
import html
import logging
import os
import re
import time
from datetime import datetime

import aiohttp

from .normalize import norm
from .parse import CLOSED, VERSION, keys, parse, split

log = logging.getLogger("collect")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; KvartiraTopBot/1.0)"}
EVERY = int(os.environ.get("COLLECT_EVERY", "1800"))
BACK_DAYS = int(os.environ.get("BACK_DAYS", "15"))
SOURCES = [s.strip() for s in open(os.path.join(os.path.dirname(__file__), "sources.txt"), encoding="utf-8") if s.strip() and not s.startswith("#")]

MENTION = re.compile(r"(?:t|telegram)\.me/(?:s/)?([A-Za-z]\w{4,31})\b|(?<![\w/.])@([A-Za-z]\w{4,31})\b")
MAX_SOURCES = 300
CHECK_AGAIN = 14 * 86400


def to_text(fragment: str) -> str:
    fragment = re.sub(r"<br\s*/?>|</(p|div|blockquote)>", "\n", fragment)
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def read_page(page: str):
    """[(link, unix time, text, has photo)] from a t.me/s/ page."""
    out = []
    for part in page.split('<div class="tgme_widget_message_wrap')[1:]:
        post = re.search(r'data-post="([^"]+)"', part)
        when = re.findall(r'<time[^>]*datetime="([^"]+)"', part)
        body = re.search(r'<div class="tgme_widget_message_text js-message_text"[^>]*>(.*?)</div>', part, re.S)
        if post and when and body:
            out.append((f"https://t.me/{post[1]}", int(datetime.fromisoformat(when[-1]).timestamp()), to_text(body[1]), "tgme_widget_message_photo_wrap" in part))
    return out


def ingest(db, link, at, text, photo, chat=""):
    """Put one post into the database. Returns ids of new ads."""
    if CLOSED.search(norm(text[:400])):
        db.gone_link(link)
        code = re.search(r"#s(\d{4,6})\b", norm(text))
        if code:
            for row in db.c.execute("SELECT id FROM ads WHERE exact=? AND gone=0", ("s" + code[1],)).fetchall():
                db.gone(row["id"])
        return []
    ads = [ad for ad in map(parse, split(text)) if ad]
    new = [db.add_ad(ad, *keys(ad), link, chat, at, photo, len(ads) == 1) for ad in ads]
    return [i for i in new if i]


def reread(db):
    """After a rule change (parse.VERSION), read the stored texts again. Returns (kept, dropped)."""
    if db.get("version") == VERSION:
        return None
    kept = dropped = 0
    db.c.execute("BEGIN")
    for ad in list(db.ads.values()):
        parts = [p for p in map(parse, split(ad["text"])) if p]
        if len(parts) == 1:
            same_price = (ad["price"], ad["cur"]) == (parts[0]["price"], parts[0]["cur"])
            db.update_ad(ad["id"], {"was": ad["was"], **parts[0]} if ad.get("was") and same_price else parts[0])
            kept += 1
            continue
        db.gone(ad["id"])
        dropped += 1
        for p in parts:
            db.add_ad(p, *keys(p), ad["link"], ad["chat"], ad["last_seen"], ad["photo"])
    db.put("version", VERSION)
    db.c.execute("COMMIT")
    return kept, dropped


class Collector:
    def __init__(self, db):
        self.db = db
        self.read = {}  # link -> hash of its text, so an unchanged post is not read twice
        self.http = None
        self.pages = 0
        self.gate = asyncio.Semaphore(3)
        self.live_gate = asyncio.Semaphore(10)
        self.live_cache = {}

    async def open(self):
        self.http = aiohttp.ClientSession(headers=HEADERS, timeout=aiohttp.ClientTimeout(total=20))

    async def page(self, url):
        async with self.gate:
            async with self.http.get(url) as r:
                if r.status == 429:
                    await asyncio.sleep(int(r.headers.get("Retry-After", "30")))
                r.raise_for_status()
                text = await r.text()
                self.pages += 1
            await asyncio.sleep(0.3)
            return text

    # --- which channels to read ------------------------------------------------------------------------------------
    def sources(self):
        """The fixed list plus channels found or added later, without the ones the owner switched off."""
        off = {n.lower() for n in self.db.get("sources_off", [])}
        out = {}
        for n in SOURCES + self.db.get("sources_extra", []):
            if n.lower() not in off:
                out.setdefault(n.lower(), n)
        return list(out.values())[:MAX_SOURCES]

    def remember(self, where, text):
        """Channels named in posts may be rental channels too: note them, discover() checks them later."""
        for a, b in set(MENTION.findall(text)):
            n = a or b
            if n.lower() != where.lower() and not n.lower().endswith("bot") and n.lower() not in ("joinchat", "boost", "share", "addlist", "addstickers", "proxy"):
                self.db.c.execute("INSERT INTO candidates(name) VALUES(?) ON CONFLICT(name) DO UPDATE SET seen=seen+1", (n,))

    async def look(self, name):
        """(readable without an account, posts of the last week, rental ads among them)"""
        posts = read_page(await self.page(f"https://t.me/s/{name}"))
        fresh = [p for p in posts if time.time() - p[1] < 7 * 86400]
        return bool(posts), len(fresh), sum(any(parse(x) for x in split(p[2])) for p in fresh)

    async def discover(self, limit=40):
        """Check the most mentioned names; a channel joins when at least 3 recent posts, and 40% of them, are Tashkent rental ads."""
        known = {n.lower() for n in SOURCES + self.db.get("sources_extra", []) + self.db.get("sources_off", [])}
        rows = self.db.c.execute("SELECT name FROM candidates WHERE checked<? ORDER BY checked>0, seen DESC LIMIT ?", (int(time.time()) - CHECK_AGAIN, limit)).fetchall()
        found = []
        for r in rows:
            fresh = ads = 0
            if r["name"].lower() not in known:
                try:
                    _, fresh, ads = await self.look(r["name"])
                except Exception as e:
                    log.info("candidate not checked: %r", e)
            if ads >= 3 and ads >= 0.4 * fresh:  # saved at once: a restart in the middle must not lose it
                found.append(r["name"])
                self.db.put("sources_extra", self.db.get("sources_extra", []) + [r["name"]])
            self.db.c.execute("UPDATE candidates SET checked=? WHERE name=?", (int(time.time()), r["name"]))
        if found:
            log.info("new channels: %s", ", ".join(found))
        return found

    # --- reading ---------------------------------------------------------------------------------------------------
    async def posts(self, name, before=None):
        """One page of a channel: ads go to the database. Returns (lowest id, highest id, time of the oldest post, new ads)."""
        html_page = await self.page(f"https://t.me/s/{name}" + (f"?before={before}" if before else ""))
        posts = read_page(html_page)
        if not posts:
            return None
        new, oldest = [], time.time() - BACK_DAYS * 86400
        self.remember(name, " ".join(p[2] for p in posts) + " ".join(re.findall(r'href="(https://t\.me/[^"/?]+)', html_page)))
        for link, at, text, photo in posts:
            if at >= oldest and self.read.get(link) != hash(text):  # an edited post (often "closed") is read again
                self.read[link] = hash(text)
                new += ingest(self.db, link, at, text, photo, name)
        ids = [int(p[0].rsplit("/", 1)[1]) for p in posts]
        return min(ids), max(ids), min(p[1] for p in posts), new

    async def channel(self, name):
        """New posts since the last visit (at most 10 pages)."""
        mark, before, top, new = self.db.get("mark:" + name, 0), None, 0, []
        for _ in range(10 if mark else 1):
            page = await self.posts(name, before)
            if not page:
                break
            low, high, _, ads = page
            new += ads
            top = max(top, high)
            if not mark:
                self.db.put("back:" + name, low)  # first visit: older posts are read later, see older()
            if low <= mark or low == before:
                break
            before = low
        if top > mark:
            self.db.put("mark:" + name, top)
        return new

    async def older(self, name, pages=6):
        """Fill in the last BACK_DAYS of a channel a few pages at a time; the place is remembered across restarts."""
        before = self.db.get("back:" + name, 0)
        while before and pages:
            page = await self.posts(name, before)
            done = not page or page[0] >= before or page[2] < time.time() - BACK_DAYS * 86400
            before = 0 if done else page[0]
            self.db.put("back:" + name, before)
            pages -= 1

    async def round(self):
        new, bad, began, cpu, pages = [], 0, time.time(), time.process_time(), self.pages
        for res in await asyncio.gather(*(self.channel(n) for n in self.sources()), return_exceptions=True):
            if isinstance(res, Exception):
                bad += 1
                log.warning("channel failed: %r", res)
            else:
                new += res
        old = self.db.cleanup()
        if len(self.read) > 100_000:
            self.read.clear()
        self.db.put("last_round", int(time.time()))
        log.info("round done: %d new ads, %d active, %d expired, %d channels failed, %d pages, %.0f s, %.1f s of processor",
                 len(new), len(self.db.ads), old, bad, self.pages - pages, time.time() - began, time.process_time() - cpu)
        return new

    async def fill(self):
        for res in await asyncio.gather(*(self.older(n) for n in self.sources()), return_exceptions=True):
            if isinstance(res, Exception):
                log.warning("older posts failed: %r", res)

    async def rate(self):
        """Official dollar rate (cbu.uz), refreshed twice a day."""
        saved = self.db.get("rate", {"v": 12_100, "at": 0})
        if time.time() - saved["at"] > 43200:
            try:
                async with self.http.get("https://cbu.uz/uz/arkhiv-kursov-valyut/json/USD/") as r:
                    v = float((await r.json(content_type=None))[0]["Rate"])
                if 5_000 < v < 50_000:
                    saved = {"v": v, "at": time.time()}
                    self.db.put("rate", saved)
            except Exception as e:  # keep the old rate
                log.warning("rate failed: %r", e)
        return saved["v"]

    async def alive(self, ad):
        """False when the post was deleted or edited to 'closed'. If Telegram does not answer, the ad stays."""
        hit = self.live_cache.get(ad["link"])
        if hit and time.time() - hit[0] < 1200:
            return hit[1]
        try:
            async with self.live_gate, self.http.get(ad["link"] + "?embed=1&mode=tme", timeout=aiohttp.ClientTimeout(total=7)) as r:
                page = await r.text()
        except Exception:
            return True
        ok = "Post not found" not in page
        body = re.search(r'<div class="tgme_widget_message_text js-message_text"[^>]*>(.*?)</div>', page, re.S)
        if ok and body and CLOSED.search(norm(to_text(body[1])[:400])):
            ok = False
        if len(self.live_cache) > 5000:
            self.live_cache.clear()
        self.live_cache[ad["link"]] = (time.time(), ok)
        if not ok:
            self.db.gone(ad["id"])
        return ok
