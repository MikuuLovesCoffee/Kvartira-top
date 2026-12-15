"""The owner's menu (/admin): statistics, users, tracking links, message to everyone, promoted ads, channel."""
import asyncio
import html
import logging
import re
import time
from datetime import datetime
from urllib.parse import quote

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton as B, InlineKeyboardMarkup, LinkPreviewOptions

from . import cards, demand
from .signin import SignIn
from .texts import t

log = logging.getLogger("admin")
DAY = 86400
NAME = re.compile(r"[A-Za-z0-9_-]{1,32}")
PER_DAY = (5, 10, 20)


def kb(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows if r])


class Admin:
    def __init__(self, app):
        self.app, self.db, self.bot = app, app.db, app.bot
        self.username = "KvartiraTopAI"
        self.task = None
        self.signin = SignIn(self)

    # --- helpers ---------------------------------------------------------------------------------------------------
    @property
    def owner(self):
        return self.db.get("owner")

    def lang(self):
        return self.db.user(self.owner)["lang"]

    def link(self, source):
        return f"https://t.me/{self.username}?start={source}"

    def share_url(self, lang):
        return f"https://t.me/share/url?url={quote(self.link('share'), safe='')}&text={quote(t('share_text', lang), safe='')}"

    def step(self, name=None, **data):
        self.db.put("admin_step", {"name": name, **data} if name else None)

    def waiting(self, m):
        """True when the owner was asked to send something and this message is the answer."""
        return bool(m.from_user and m.from_user.id == self.owner and (self.db.get("admin_step") or self.signin.wants_password) and not (m.text or "").startswith("/"))

    async def is_answer(self, m):
        """The same as a message filter. It must be async: aiogram runs a plain function in another thread, where the database cannot be used."""
        return self.waiting(m)

    async def say(self, text, *rows):
        return await self.bot.send_message(self.owner, text, reply_markup=kb(*rows) if rows else None, link_preview_options=LinkPreviewOptions(is_disabled=True))

    def b(self, key, data, *args):
        return B(text=t(key, self.lang(), *args), callback_data="m:" + data)

    # --- menu ------------------------------------------------------------------------------------------------------
    async def menu(self):
        self.step()
        await self.say(t("ad_menu", self.lang()), [self.b("s_title", "stats"), self.b("s_people", "users")], [self.b("dm_title", "demand"), self.b("dm_last", "asked")], [self.b("ad_links", "links"), self.b("ad_cast", "cast")],
                       [self.b("ad_promo", "promo"), self.b("ad_channel", "channel")], [self.b("ad_src", "src"), self.b("ad_del", "del")])

    async def button(self, u, what, arg=None, arg2=None):
        self.step()
        if what == "stats":
            return await self.app.send_stats(u)
        if what == "users":
            return await self.app.send_people(u, 0)
        page = {"menu": self.menu, "links": self.links, "cast": self.cast_ask, "promo": self.promos, "channel": self.channel, "del": self.delete_ask, "src": self.sources}.get(what)
        if page:
            return await page()
        if what == "si":
            return await self.signin.button(arg)
        if what == "demand":
            days = int(arg or 30)
            return await self.say(demand.report(self.db, self.app.rate, self.lang(), self.owner, days),
                                  [B(text=("✅ " if n == days else "") + f"{n} {t('s_d', self.lang())}", callback_data=f"m:demand:{n}") for n in demand.PERIODS], [self.b("dm_last", "asked"), self.b("back", "menu")])
        if what == "asked":
            at = int(arg or 0)
            text, more = demand.requests(self.db, self.lang(), self.owner, at)
            nav = ([B(text="⬅️", callback_data=f"m:asked:{max(0, at - demand.PAGE)}")] if at else []) + ([B(text="➡️", callback_data=f"m:asked:{at + demand.PAGE}")] if more else [])
            return await self.say(text, nav, [self.b("dm_title", "demand"), self.b("back", "menu")])
        if what in ("srcadd", "srcoff"):
            self.step(what)
            return await self.say(t("ad_" + what, self.lang()), [self.b("back", "src")])
        if what == "delgo":
            if int(arg) != self.owner:
                self.db.forget(int(arg))
            return await self.say(t("ad_del_done", self.lang()), [self.b("back", "menu")])
        if what == "newlink":
            self.step("link")
            return await self.say(t("ad_link_ask", self.lang()), [self.b("back", "links")])
        if what == "send":
            return await self.cast_start(int(arg))
        if what == "newpromo":
            self.step("promo_msg")
            return await self.say(t("ad_promo_msg", self.lang()), [self.b("back", "promo")])
        if what == "pwho":
            return await self.promo_days(arg)
        if what == "pdays":
            return await self.promo_save(int(arg))
        if what == "pstop":
            self.db.c.execute("UPDATE promos SET active=0 WHERE id=?", (int(arg),))
            return await self.promos()
        if what in ("chon", "choff", "chday", "chnow"):
            return await self.channel_button(what, arg)

    async def message(self, m):
        step = self.db.get("admin_step") or {}
        name, lang = step.get("name"), self.lang()
        if name == "link":
            src = (m.text or "").strip().lower().replace(" ", "_")
            if not NAME.fullmatch(src):
                return await self.say(t("ad_link_bad", lang))
            self.db.put("links", sorted({*self.db.get("links", []), src}))
            self.step()
            return await self.say(t("ad_link_ready", lang, src, self.link(src)), [self.b("ad_links", "links")])
        if name == "si_phone":
            self.step()
            return await self.signin.start(m.text or "")
        if name is None and self.signin.wants_password:
            return await self.signin.password(m)
        if name == "cast":
            return await self.cast_preview(m)
        if name in ("srcadd", "srcoff"):
            return await self.source_change(name, (m.text or "").strip())
        if name == "del":
            return await self.delete_sure((m.text or "").strip())
        if name == "promo_msg":
            self.step("promo_contact", msg=m.message_id)
            return await self.say(t("ad_promo_contact", lang), [self.b("back", "promo")])
        if name == "promo_contact":
            if not m.text:
                return await self.say(t("ad_promo_contact", lang))
            self.db.put("promo_draft", {"msg": step["msg"], "contact": m.text[:500]})
            self.step()
            return await self.say(t("ad_promo_who", lang), [self.b("ad_all", "pwho:all"), self.b("girls", "pwho:girls")], [self.b("boys", "pwho:boys"), self.b("family", "pwho:family")])

    # --- channels the bot reads ------------------------------------------------------------------------------------
    async def sources(self):
        lang, col = self.lang(), self.app.col
        live, extra = col.sources(), {n.lower() for n in self.db.get("sources_extra", [])}
        n = {r["chat"].lower(): r["n"] for r in self.db.c.execute("SELECT chat, count(*) AS n FROM ads WHERE gone=0 GROUP BY lower(chat)")}
        left = self.db.c.execute("SELECT count(*) FROM candidates WHERE checked=0").fetchone()[0]
        out = [t("ad_src_head", lang, len(live), sum(x.lower() in extra for x in live), left), ""]
        groups = self.app.groups
        out.insert(0, t("ad_groups_on", lang, len(groups.names())) if groups.on else t("ad_groups_off", lang))
        for x in sorted(live + (groups.names() if groups.on else []), key=lambda x: -n.get(x.lower(), 0)):
            line = f"{'🆕 ' if x.lower() in extra else ''}<a href=\"https://t.me/{x}\">{x}</a>: {n.get(x.lower(), 0)}"
            if sum(map(len, out)) + len(line) > 3700:
                out.append("…")
                break
            out.append(line)
        await self.say("\n".join(out), [self.b("ad_src_add", "srcadd"), self.b("ad_src_off", "srcoff")], [self.b("si_button", "si:new"), self.b("back", "menu")])

    async def source_change(self, what, text):
        lang = self.lang()
        name = re.sub(r"^(https?://)?(t|telegram)\.me/(s/)?|^@", "", text).split("/")[0].split("?")[0]
        if not re.fullmatch(r"[A-Za-z]\w{4,31}", name):
            return await self.say(t("ad_src_bad", lang), [self.b("back", "src")])
        extra, off = self.db.get("sources_extra", []), self.db.get("sources_off", [])
        same = lambda x: x.lower() == name.lower()
        if what == "srcoff":
            if not any(map(same, self.app.col.sources() + self.app.groups.names())):
                return await self.say(t("ad_src_unknown", lang), [self.b("back", "src")])
            self.db.put("sources_off", off + [name])
            self.step()
            return await self.say(t("ad_src_removed", lang, name), [self.b("back", "src")])
        try:
            readable, fresh, ads = await self.app.col.look(name)
        except Exception:
            readable = False
        if not readable and self.app.groups.on:  # maybe a group
            self.db.put("sources_off", [x for x in off if not same(x)])
            got = await self.app.groups.add(name)
            if got:
                self.step()
                return await self.say(t("ad_src_added", lang, "👥 " + name, *got), [self.b("back", "src")])
            self.db.put("sources_off", off)
        if not readable:
            return await self.say(t("ad_src_closed", lang), [self.b("back", "src")])
        self.db.put("sources_off", [x for x in off if not same(x)])
        if not any(map(same, self.app.col.sources())):
            self.db.put("sources_extra", extra + [name])
        self.step()
        await self.say(t("ad_src_added", lang, name, fresh, ads), [self.b("back", "src")])

    async def groups_lost(self):
        if self.owner:
            await self.say(t("ad_groups_lost", self.lang()))

    async def found(self, names):
        if self.owner:
            await self.say(t("ad_src_found", self.lang(), len(names)) + "\n" + "\n".join(f"https://t.me/{n}" for n in names), [self.b("ad_src", "src")])

    # --- delete a person -------------------------------------------------------------------------------------------
    async def delete_ask(self):
        self.step("del")
        await self.say(t("ad_del_ask", self.lang()), [self.b("back", "menu")])

    async def delete_sure(self, who):
        who = who.removeprefix("https://t.me/").lstrip("@")
        r = self.db.c.execute("SELECT id, name, username FROM users WHERE id<>? AND (id=? OR lower(username)=lower(?))", (self.owner, int(who) if who.isascii() and who.isdigit() and len(who) < 16 else -1, who)).fetchone()
        if not r:
            return await self.say(t("ad_del_none", self.lang()), [self.b("back", "menu")])
        self.step()
        await self.say(t("ad_del_sure", self.lang(), html.escape(r["name"] or "-", quote=False), r["id"]), [self.b("ad_del_go", f"delgo:{r['id']}")], [self.b("ad_cancel", "menu")])

    # --- 1. tracking links -----------------------------------------------------------------------------------------
    async def links(self):
        lang = self.lang()
        rows = {r["source"] or "": r for r in self.db.c.execute(
            "SELECT source, count(*) AS n, sum(query IS NOT NULL) AS q, sum(created>?) AS week FROM users WHERE id<>? GROUP BY source", (int(time.time()) - 7 * DAY, self.owner))}
        names = sorted({"share", "kanal", *self.db.get("links", []), *(k for k in rows if k)}, key=lambda k: -(rows[k]["n"] if k in rows else 0))
        out = [f"<b>{t('ad_links', lang)}</b>", t("ad_links_head", lang), ""]
        for k in names[:40]:
            r = rows.get(k)
            out.append(f"<b>{html.escape(k)}</b>: {r['n'] if r else 0} / {r['week'] if r else 0} / {r['q'] if r else 0}\n<code>{self.link(k)}</code>")
        if "" in rows:
            out.append(f"{t('ad_direct', lang)}: {rows['']['n']} / {rows['']['week']} / {rows['']['q']}")
        await self.say("\n".join(out)[:4000], [self.b("ad_newlink", "newlink")], [self.b("back", "menu")])

    # --- 5. message to everyone ------------------------------------------------------------------------------------
    def audience(self):
        return [r["id"] for r in self.db.c.execute("SELECT id FROM users WHERE id<>? AND news=1 AND blocked=0 ORDER BY id", (self.owner,))]

    async def cast_ask(self):
        self.step("cast")
        last = self.db.get("cast_last")
        when = cards.day(last, self.lang()) if last else "–"
        await self.say(t("ad_cast_ask", self.lang(), len(self.audience()), when), [self.b("back", "menu")])

    async def cast_preview(self, m):
        self.step()
        await self.bot.copy_message(self.owner, self.owner, m.message_id, reply_markup=self.news_kb(self.lang()))
        await self.say(t("ad_cast_sure", self.lang(), len(self.audience())), [self.b("ad_cast_go", f"send:{m.message_id}")], [self.b("ad_cancel", "menu")])

    def news_kb(self, lang):
        return kb([B(text=t("news_off", lang), callback_data="w:off")])

    async def cast_start(self, msg):
        if self.db.get("cast") or msg == self.db.get("cast_msg"):  # a second press must not send it twice
            return await self.say(t("ad_cast_busy", self.lang()))
        self.db.put("cast", {"msg": msg, "upto": 0, "sent": 0, "lost": 0})
        self.db.put("cast_msg", msg)
        self.db.put("cast_last", int(time.time()))
        await self.say(t("ad_cast_started", self.lang()))
        self.resume()

    def resume(self):
        """Also called at start: a message interrupted by a restart goes on from the same person."""
        if self.db.get("cast") and (self.task is None or self.task.done()):
            self.task = asyncio.create_task(self.cast_run())

    async def cast_run(self):
        c = self.db.get("cast")
        for uid in self.audience():
            if uid <= c["upto"]:
                continue
            c["upto"] = uid
            self.db.put("cast", c)
            for _ in range(3):
                try:
                    await self.bot.copy_message(uid, self.owner, c["msg"], reply_markup=self.news_kb(self.db.user(uid)["lang"]))
                    c["sent"] += 1
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after + 1)
                    continue
                except TelegramForbiddenError:
                    self.db.save(uid, blocked=1)
                    c["lost"] += 1
                except Exception:
                    log.exception("message to one user failed")
                    c["lost"] += 1
                break
            await asyncio.sleep(0.05)
        self.db.put("cast", None)
        await self.say(t("ad_cast_done", self.lang(), c["sent"], c["lost"]))

    # --- 7. promoted ads -------------------------------------------------------------------------------------------
    async def promos(self):
        lang, now = self.lang(), time.time()
        out, stop = [f"<b>{t('ad_promo', lang)}</b>", t("ad_promo_head", lang), ""], []
        for r in self.db.c.execute("SELECT * FROM promos ORDER BY active DESC, id DESC LIMIT 15"):
            on = r["active"] and r["until"] > now
            left = t("ad_left", lang, max(1, round((r["until"] - now) / DAY))) if on else t("ad_over", lang)
            out.append(f"{'🟢' if on else '⚪️'} #{r['id']} · {t(r['who'] if r['who'] != 'all' else 'ad_all', lang)} · {left}\n👁 {r['shows']} · 👆 {r['taps']} · {html.escape(r['contact'][:60], quote=False)}")
            if on:
                stop.append(self.b("ad_stop", f"pstop:{r['id']}", r["id"]))
        await self.say("\n".join(out), [self.b("ad_newpromo", "newpromo")], *[stop[i:i + 3] for i in range(0, len(stop), 3)], [self.b("back", "menu")])

    async def promo_days(self, who):
        d = self.db.get("promo_draft")
        if not d:
            return await self.promos()
        self.db.put("promo_draft", {**d, "who": who})
        await self.say(t("ad_promo_days", self.lang()), [B(text=str(n), callback_data=f"m:pdays:{n}") for n in (3, 7, 14, 30)])

    async def promo_save(self, days):
        d = self.db.get("promo_draft")
        if not d or "who" not in d:
            return await self.promos()
        cur = self.db.c.execute("INSERT INTO promos(msg, contact, who, until, created) VALUES(?,?,?,?,?)", (d["msg"], d["contact"], d["who"], int(time.time()) + days * DAY, int(time.time())))
        self.db.put("promo_draft", None)
        await self.say(t("ad_promo_live", self.lang()))
        await self.promo_send(self.owner, self.db.c.execute("SELECT * FROM promos WHERE id=?", (cur.lastrowid,)).fetchone(), self.lang())
        await self.promos()

    async def promo_send(self, uid, r, lang):
        await self.bot.copy_message(uid, self.owner, r["msg"], reply_markup=kb([B(text=t("promo_label", lang), callback_data=f"p:{r['id']}")]))

    async def promo_show(self, uid, who, lang):
        """One promoted ad after the first page of results, always marked as advertising."""
        want = "family" if who == "couple" else who
        r = self.db.c.execute("SELECT * FROM promos WHERE active=1 AND until>? AND who IN ('all', ?) ORDER BY shows LIMIT 1", (int(time.time()), want)).fetchone()
        if not r or not self.owner:
            return
        try:
            await self.promo_send(uid, r, lang)
            if uid != self.owner:
                self.db.c.execute("UPDATE promos SET shows=shows+1 WHERE id=?", (r["id"],))
        except TelegramBadRequest:  # the owner deleted the original message
            self.db.c.execute("UPDATE promos SET active=0 WHERE id=?", (r["id"],))
            await self.say(t("ad_promo_lost", self.lang(), r["id"]))

    async def promo_tap(self, uid, promo_id, lang):
        r = self.db.c.execute("SELECT * FROM promos WHERE id=?", (promo_id,)).fetchone()
        if not r:
            return
        if uid != self.owner:
            self.db.c.execute("UPDATE promos SET taps=taps+1 WHERE id=?", (promo_id,))
        await self.bot.send_message(uid, f"{t('promo_contact', lang)}\n{html.escape(r['contact'], quote=False)}")

    async def ad_request(self, user, text):
        """Someone wants to advertise: the owner gets the text and a link to their profile."""
        name = html.escape(user.full_name[:64], quote=False)
        link = f"https://t.me/{user.username}" if user.username else f"tg://user?id={user.id}"
        await self.say(f"{t('ad_request', self.lang())}\n<a href=\"{link}\">{name}</a>{' @' + user.username if user.username else ''}\n\n<blockquote>{html.escape(text[:1500], quote=False)}</blockquote>")

    # --- 4. channel ------------------------------------------------------------------------------------------------
    async def member(self, event):
        """The owner made the bot an admin of a channel (or removed it)."""
        chat, new = event.chat, event.new_chat_member
        if chat.type == "private":  # a person blocked the bot or came back
            self.db.c.execute("UPDATE users SET blocked=? WHERE id=?", (int(new.status == "kicked"), chat.id))
            return
        if chat.type != "channel":
            return
        ch = self.db.get("channel")
        if new.status == "administrator" and getattr(new, "can_post_messages", False):
            if event.from_user.id == self.owner:
                self.db.put("channel", {"id": chat.id, "title": chat.title, "username": chat.username, "on": False, "per_day": 10, "last": 0})
                await self.channel()
        elif ch and ch["id"] == chat.id:
            self.db.put("channel", None)
            await self.say(t("ad_ch_lost", self.lang()))

    async def channel(self):
        ch, lang = self.db.get("channel"), self.lang()
        if not ch:
            return await self.say(t("ad_ch_how", lang, self.username), [self.b("back", "menu")])
        posted = self.db.c.execute("SELECT count(*) FROM posted WHERE at>?", (int(time.time()) - DAY,)).fetchone()[0]
        await self.say(t("ad_ch_state", lang, html.escape(ch["title"] or "", quote=False), "🟢" if ch["on"] else "⚪️", ch["per_day"], posted),
                       [self.b("ad_ch_off", "choff") if ch["on"] else self.b("ad_ch_on", "chon"), self.b("ad_ch_now", "chnow")],
                       [B(text=("✅ " if n == ch["per_day"] else "") + t("ad_ch_day", lang, n), callback_data=f"m:chday:{n}") for n in PER_DAY], [self.b("back", "menu")])

    async def channel_button(self, what, arg):
        ch = self.db.get("channel")
        if not ch:
            return await self.channel()
        if what == "chnow":
            ok = await self.post(ch)
            return await self.say(t("ad_ch_posted" if ok else "ad_ch_none", self.lang()))
        if what == "chday":
            ch["per_day"] = int(arg) if int(arg) in PER_DAY else ch["per_day"]
        else:
            ch["on"] = what == "chon"
        self.db.put("channel", ch)
        await self.channel()

    def best(self):
        """Fresh ads that say the most, the ones worth showing in a channel."""
        done = {r["ad"] for r in self.db.c.execute("SELECT ad FROM posted")}
        now, out = time.time(), []
        for a in list(self.db.ads.values()):
            if a["id"] in done or now - a["last_seen"] > DAY or not cards.fresh(a) or not a["price"] or not a["who"] or a["kind"] not in ("share", "whole"):
                continue
            f = a["flags"]
            score = 3 * bool(a["photo"]) + 2 * f["nobroker"] + 2 * bool(a["points"]) + bool(a["rooms"]) + bool(a["need"]) + (f["utilities"] is True) + f["nohost"] - (now - a["last_seen"]) / (DAY / 4)
            out.append((score, a))
        out.sort(key=lambda x: -x[0])
        last = self.db.get("channel_kinds", [])   # do not repeat the same kind of ad again and again
        ads = [a for _, a in out[:40]]
        ads.sort(key=lambda a: f"{a['kind']}{a['who']}" in last)
        return ads

    async def post(self, ch):
        for ad in self.best()[:8]:
            if not await self.app.col.alive(ad):
                continue
            rows = [[B(text=t("open", "uz"), url=ad["link"])], [B(text=t("ch_find", "uz"), url=self.link("kanal"))]]
            try:
                await self.bot.send_message(ch["id"], cards.post(ad, self.app.rate), reply_markup=kb(*rows), link_preview_options=LinkPreviewOptions(url=ad["link"], prefer_large_media=True, is_disabled=not ad["photo"]))
            except (TelegramForbiddenError, TelegramBadRequest) as e:
                log.warning("channel post failed: %r", e)
                self.db.put("channel", {**ch, "on": False})
                await self.say(t("ad_ch_error", self.lang()))
                return False
            self.db.c.execute("INSERT OR IGNORE INTO posted VALUES(?,?)", (ad["id"], int(time.time())))
            self.db.put("channel_kinds", (self.db.get("channel_kinds", []) + [f"{ad['kind']}{ad['who']}"])[-3:])
            self.db.put("channel", {**(self.db.get("channel") or ch), "last": int(time.time())})
            return True
        return False

    async def channel_tick(self):
        """Called after every refresh: spread the day's posts between 09:00 and 22:00."""
        ch = self.db.get("channel")
        if ch and ch["on"] and 9 <= datetime.now(cards.TASHKENT).hour < 22 and time.time() - ch["last"] >= 13 * 3600 / ch["per_day"] - 60:
            await self.post(ch)
