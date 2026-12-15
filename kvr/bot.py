"""The conversation: questions with buttons, results, alerts."""
import asyncio
import hmac
import logging
import os
import re
import time
from collections import defaultdict

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.types import (BotCommand, BotCommandScopeChat, CallbackQuery, InlineKeyboardButton as B, InlineKeyboardMarkup, KeyboardButton, LinkPreviewOptions,
                           Message, ReplyKeyboardMarkup, ReplyKeyboardRemove)

from . import cards, places, stats
from .admin import NAME, Admin
from .collect import EVERY, Collector, reread
from .db import DB
from .match import SORTS, fits, relaxed, search
from .normalize import norm
from .parse import money
from .texts import t

log = logging.getLogger("bot")
PAGE = 5
ADVERTISE = False  # /reklama for users: switched off for now. True brings back the command and its menu line.
EXTRAS = {"share": ["nobroker", "nohost", "utilities", "photo", "washer", "wifi", "aircon"], "whole": ["nobroker", "photo", "washer", "wifi", "aircon"]}
EXTRAS |= {"either": EXTRAS["share"], "hostel": ["utilities", "photo", "wifi", "washer"], "daily": ["nobroker", "photo", "washer", "wifi", "aircon"]}
BUDGET = {"person": [(700_000, "UZS"), (800_000, "UZS"), (1_000_000, "UZS"), (1_200_000, "UZS"), (1_500_000, "UZS"), (2_000_000, "UZS")],
          "total": [(250, "USD"), (300, "USD"), (400, "USD"), (500, "USD"), (600, "USD"), (800, "USD")],
          "day": [(150_000, "UZS"), (250_000, "UZS"), (400_000, "UZS"), (600_000, "UZS"), (1_000_000, "UZS")]}


def steps(q):
    """Almost no post about a whole flat says how many people may live there, so who and how many are asked only for the other kinds."""
    out = ["kind"] + ([] if q.get("kind") == "whole" else ["who", "people"]) + ["place", "budget"]
    if q.get("kind") in ("whole", "either", "daily"):
        out.append("rooms")
    return out + ["extras", "days", "confirm"]


def rows(buttons, width):
    return [buttons[i:i + width] for i in range(0, len(buttons), width)]


def budget_mode(q):
    return "day" if q["kind"] == "daily" else q.get("bper") or ("total" if q["kind"] == "whole" else "person")


def typed_budget(text, mode):
    """'900', '1.2', '350$', '900 ming' -> (amount, currency) or None."""
    n = norm(text)
    found = money(n, 50_000 if mode == "day" else 300_000, 10)
    if found:
        return found[0]
    m = re.fullmatch(r"\D{0,3}(\d+(?:[.,]\d+)?)\D{0,3}", n.strip())
    if not m:
        return None
    v = float(m[1].replace(",", "."))
    if v == 0:
        return None
    if v < 20:
        return round(v * 1e6), "UZS"
    if mode == "day":
        return (round(v * 1000), "UZS") if 50 <= v < 5000 else None
    if v <= 300 or mode == "total" and v <= 5000:
        return round(v), "USD"
    return (round(v * 1000), "UZS") if v < 5000 else None


class App:
    def __init__(self, bot: Bot, db: DB, collector: Collector):
        self.bot, self.db, self.col, self.dp = bot, db, collector, Dispatcher()
        self.busy = defaultdict(asyncio.Lock)
        self.rate = 12_100
        self.admin = Admin(self)
        self.asked = defaultdict(int)  # advertising requests per person, so nobody floods the owner
        d = self.dp
        private = F.chat.type == "private"
        d.message.register(self.on_start, CommandStart(), private)
        d.message.register(self.on_start, Command("new"), private)
        d.message.register(self.on_find, Command("find"), private)
        d.message.register(self.on_stop, Command("stop"), private)
        d.message.register(self.on_lang, Command("lang"), private)
        d.message.register(self.on_help, Command("help"), private)
        d.message.register(self.on_delete, Command("delete"), private)
        d.message.register(self.on_admin, Command("admin"), private)
        d.message.register(self.on_stats, Command("stats"), private)
        d.message.register(self.on_users, Command("users"), private)
        if ADVERTISE:
            d.message.register(self.on_advertise, Command("reklama"), private)
        d.message.register(self.admin.message, private, self.admin.waiting)
        d.my_chat_member.register(self.admin.member)
        d.message.outer_middleware(self.count_visit)
        d.callback_query.outer_middleware(self.count_visit)
        d.message.register(self.on_location, F.location, private)
        d.message.register(self.on_text, private)
        d.callback_query.register(self.on_button)

    async def count_visit(self, handler, event, data):
        chat = event.chat if isinstance(event, Message) else event.message and event.message.chat
        if event.from_user and chat and chat.type == "private":
            who = event.from_user
            self.db.touch(who.id, stats.today().isoformat(), who.full_name[:64], who.username)
        return await handler(event, data)

    # --- one question ----------------------------------------------------------------------------------------------
    def screen(self, u):
        q, lang, step = u["draft"], u["lang"], u["step"]
        order = steps(q)
        base = {"district": "place", "metro": "place", "uni": "place", "loc": "place", "budget_text": "budget"}.get(step, step)
        head = f"<i>{t('step', lang, order.index(base) + 1, len(order) - 1)}</i>\n\n" if base in order and base != "confirm" else ""
        one = lambda v, label=None: B(text=label or t(v, lang), callback_data=f"a:{step}:{v}")
        sel = lambda v, label, on: B(text=("✅ " if on else "") + label, callback_data=f"a:{step}:{v}")
        back = [B(text=t("back", lang), callback_data=f"n:{step}")]
        if step == "kind":
            kb = [[one("share")], [one("whole")], [one("either")], [one("hostel")], [one("daily")]]
        elif step == "who":
            kb = rows([one(v) for v in ("girls", "boys", "family", "couple", "mixed")], 2) + [back]
        elif step == "people":
            kb = [[one("1", t("solo", lang))]] + rows([one(str(n), str(n) if n < 6 else "6+") for n in range(2, 7)], 5) + [back]
        elif step == "place":
            kb = [[one("m_district"), one("m_metro")], [one("m_uni"), one("m_loc")], [one("m_any")], back]
        elif step in ("district", "metro"):
            table, keys = (places.DISTRICTS, q.get("keys", [])) if step == "district" else (places.METRO, q.get("keys", []))
            kb = rows([sel(k, places.name(k, lang), k in keys) for k in table], 2 if step == "district" else 3)
            kb.append(back + ([B(text=t("next", lang), callback_data=f"a:{step}:ok")] if keys else []))
        elif step == "uni":
            kb = rows([one(k, places.name(k, lang)) for k in places.UNIS], 2) + [back]
        elif step in ("loc", "budget_text"):
            kb = [back]
        elif step == "budget":
            mode = budget_mode(q)
            kb = rows([one(f"{v}{c}", t("up_to", lang, cards.amount(v, c, lang))) for v, c in BUDGET[mode]], 2)
            kb += [[one("other", t("other_sum", lang)), one("any", t("any_budget", lang))]]
            if q["kind"] in ("whole", "either") and (q.get("people") or 1) > 1:
                kb.append([one("flip", t("to_person" if mode == "total" else "to_total", lang))])
            kb.append(back)
        elif step == "rooms":
            on = q.get("rooms", [])
            kb = [[sel(str(n), str(n) if n < 4 else "4+", n in on) for n in (1, 2, 3, 4)], [one("ok", t("next" if on else "any_rooms", lang))], back]
        elif step == "extras":
            on = q.get("extras", [])
            kb = rows([sel(e, t(e, lang), e in on) for e in EXTRAS[q["kind"]]], 2) + [[one("ok", t("next" if on else "skip", lang))], back]
        elif step == "days":
            kb = rows([one(v) for v in ("d1", "d3", "d7", "d15")], 2) + [back]
        else:
            return t("confirm", lang) + "\n\n" + cards.summary(q, lang), [[B(text=t("go", lang), callback_data="a:confirm:go")], [B(text=t("edit", lang), callback_data="n:confirm"), B(text=t("restart", lang), callback_data="s:new")]]
        name = {"budget": f"q_budget_{budget_mode(q)}" if step == "budget" else ""}.get(step) or f"q_{step}"
        return head + t(name, lang), kb

    async def show(self, uid, step=None, new=False, **save):
        if step:
            save["step"] = step
        if save:
            self.db.save(uid, **save)
        u = self.db.user(uid)
        text, kb = self.screen(u)
        markup = InlineKeyboardMarkup(inline_keyboard=kb)
        if u["msg"] and not new:
            try:
                return await self.bot.edit_message_text(text, chat_id=uid, message_id=u["msg"], reply_markup=markup)
            except TelegramBadRequest as e:
                if "not modified" in str(e):
                    return
        m = await self.bot.send_message(uid, text, reply_markup=markup)
        self.db.save(uid, msg=m.message_id)

    def after(self, q, step):
        order = steps(q)
        return order[order.index(step) + 1] if step in order else "place"

    # --- commands --------------------------------------------------------------------------------------------------
    async def ask_lang(self, uid):
        await self.bot.send_message(uid, t("lang", "uz"), reply_markup=InlineKeyboardMarkup(inline_keyboard=[[B(text="🇺🇿 O'zbekcha", callback_data="l:uz"), B(text="🇷🇺 Русский", callback_data="l:ru")]]))

    async def on_start(self, m: Message):
        u = self.db.user(m.from_user.id)
        source = m.text.partition(" ")[2].strip() if m.text.startswith("/start") else ""
        if NAME.fullmatch(source):
            self.db.came_from(u["id"], source)
        if m.text.startswith("/start") and not u["query"]:
            return await self.ask_lang(u["id"])
        await self.show(u["id"], "kind", new=True, draft={})

    async def on_lang(self, m: Message):
        self.db.user(m.from_user.id)
        await self.ask_lang(m.from_user.id)

    async def on_help(self, m: Message):
        await m.answer(t("help", self.db.user(m.from_user.id)["lang"]))

    async def on_stop(self, m: Message):
        u = self.db.user(m.from_user.id)
        self.db.save(u["id"], alerts=0, news=0)
        await m.answer(t("alert_is_off", u["lang"]))

    async def on_delete(self, m: Message):
        """Only the owner can delete a person's data."""
        u = self.db.user(m.from_user.id)
        if self.db.get("owner") != u["id"]:
            return await m.answer(t("use_buttons", u["lang"]))
        await self.admin.delete_ask()

    async def on_find(self, m: Message):
        u = self.db.user(m.from_user.id)
        if not u["query"]:
            return await m.answer(t("no_query", u["lang"]))
        await self.run(u["id"], fresh=True)

    async def on_admin(self, m: Message):
        """/admin CODE, once: whoever knows the code from the server becomes the owner. Later uses need the same code."""
        u, code = self.db.user(m.from_user.id), os.environ.get("ADMIN_CODE", "")
        if self.db.get("owner") == u["id"]:
            return await self.admin.menu()
        given = m.text.partition(" ")[2].strip()
        if len(code) < 16 or not hmac.compare_digest(given.encode(), code.encode()) or self.db.get("owner") not in (None, u["id"]):
            return await m.answer(t("use_buttons", u["lang"]))
        self.db.put("owner", u["id"])
        await self.owner_commands()
        await m.answer(t("s_owner", u["lang"]))
        await self.admin.menu()

    async def owner_commands(self):
        owner = self.db.get("owner")
        if owner:
            names = [("new", "Yangi qidiruv"), ("admin", "⚙️ Boshqaruv"), ("stats", "📊 Statistika"), ("users", "👤 Foydalanuvchilar"), ("find", "Oxirgi qidiruv"), ("lang", "Til / Язык"), ("help", "Yordam")]
            await self.bot.set_my_commands([BotCommand(command=c, description=d) for c, d in names], scope=BotCommandScopeChat(chat_id=owner))

    async def on_advertise(self, m: Message):
        u = self.db.user(m.from_user.id)
        self.db.save(u["id"], step="adreq")
        await m.answer(t("adreq", u["lang"]))

    async def on_stats(self, m: Message):
        u = self.db.user(m.from_user.id)
        if self.db.get("owner") != u["id"]:
            return await m.answer(t("use_buttons", u["lang"]))
        await self.send_stats(u)

    async def send_stats(self, u):
        kb = InlineKeyboardMarkup(inline_keyboard=[[B(text=t("s_refresh", u["lang"]), callback_data="s:stats"), B(text=t("s_people", u["lang"]), callback_data="u:0")], [B(text=t("dm_title", u["lang"]), callback_data="m:demand"), B(text=t("dm_last", u["lang"]), callback_data="m:asked")]])
        await self.bot.send_message(u["id"], stats.report(self.db, self.rate, u["lang"], u["id"]), reply_markup=kb)

    async def on_users(self, m: Message):
        u = self.db.user(m.from_user.id)
        if self.db.get("owner") != u["id"]:
            return await m.answer(t("use_buttons", u["lang"]))
        await self.send_people(u, 0)

    async def send_people(self, u, offset):
        rows = self.db.people(u["id"], offset, stats.PEOPLE + 1)
        for r in rows[:stats.PEOPLE]:
            if not r["name"]:  # came before names were saved: ask Telegram once
                try:
                    chat = await self.bot.get_chat(r["id"])
                    self.db.name(r["id"], (chat.full_name or "-")[:64], chat.username)
                except Exception:
                    log.info("no profile for one user")
        rows = self.db.people(u["id"], offset, stats.PEOPLE + 1)
        nav = []
        if offset:
            nav.append(B(text="⬅️", callback_data=f"u:{max(0, offset - stats.PEOPLE)}"))
        if len(rows) > stats.PEOPLE:
            nav.append(B(text="➡️", callback_data=f"u:{offset + stats.PEOPLE}"))
        await self.bot.send_message(u["id"], stats.people(rows[:stats.PEOPLE], offset, u["lang"]), reply_markup=InlineKeyboardMarkup(inline_keyboard=[nav]) if nav else None,
                                    link_preview_options=LinkPreviewOptions(is_disabled=True))

    # --- typed answers ---------------------------------------------------------------------------------------------
    async def on_location(self, m: Message):
        u = self.db.user(m.from_user.id)
        if u["step"] not in ("place", "loc", "district", "metro", "uni"):
            return await m.answer(t("use_buttons", u["lang"]), reply_markup=ReplyKeyboardRemove())
        q = {**u["draft"], "where": {"mode": "loc", "point": [m.location.latitude, m.location.longitude]}}
        await m.answer("👌", reply_markup=ReplyKeyboardRemove())
        await self.show(u["id"], "budget", new=True, draft=q)

    async def on_text(self, m: Message):
        u = self.db.user(m.from_user.id)
        q, lang, text = u["draft"], u["lang"], (m.text or "")[:100]
        if ADVERTISE and u["step"] == "adreq" and m.text:
            self.db.save(u["id"], step=None)
            self.asked[u["id"]] += 1
            if self.db.get("owner") and self.asked[u["id"]] <= 3:
                await self.admin.ad_request(m.from_user, m.text)
            return await m.answer(t("adreq_ok", lang))
        if u["step"] in ("place", "district", "metro", "uni", "loc"):
            districts, points = places.find(norm(text))
            named = [d for d in districts if places._D[d].search(norm(text))]
            if points:
                w = {"mode": "uni" if points[0] in places.UNIS else "metro", "keys": points[:3]}
            elif named:
                w = {"mode": "district", "keys": named}
            else:
                return await m.answer(t("bad_place", lang))
            return await self.show(u["id"], "budget", new=True, draft={**q, "where": w})
        if u["step"] in ("budget", "budget_text"):
            got = typed_budget(text, budget_mode(q))
            if not got:
                return await m.answer(t("bad_sum", lang))
            q["budget"] = {"max": got[0], "cur": got[1], "per": "person" if budget_mode(q) == "person" else "total"}
            return await self.show(u["id"], self.after(q, "budget"), new=True, draft=q)
        await m.answer(t("use_buttons", lang))

    # --- buttons ---------------------------------------------------------------------------------------------------
    async def on_button(self, c: CallbackQuery):
        uid, (what, *rest) = c.from_user.id, c.data.split(":")
        u = self.db.user(uid)
        lang = u["lang"]
        if what == "r":  # taken / wrong on a card
            self.db.report(uid, int(rest[1]), rest[0])
            return await c.answer(t("thanks", lang))
        if what == "m":  # the owner's menu
            await c.answer()
            return await self.admin.button(u, *rest) if self.db.get("owner") == uid else None
        if what == "p":
            await c.answer()
            return await self.admin.promo_tap(uid, int(rest[0]), lang)
        if what == "w":
            self.db.save(uid, news=0)
            return await c.answer(t("news_is_off", lang), show_alert=True)
        if what == "u":
            await c.answer()
            return await self.send_people(u, int(rest[0])) if self.db.get("owner") == uid else None
        if what == "l":
            self.db.save(uid, lang=rest[0])
            await c.answer()
            await self.bot.send_message(uid, t("hello", rest[0]))
            return await self.show(uid, "kind", new=True, draft={})
        if what == "s":
            await c.answer()
            if rest[0] == "new":
                return await self.show(uid, "kind", new=True, draft={})
            if rest[0] == "stats":
                return await self.send_stats(u) if self.db.get("owner") == uid else None
            if rest[0] == "edit" and u["query"]:
                return await self.show(uid, "confirm", new=True, draft=u["query"])
            if rest[0] in ("on", "off"):
                top = max(self.db.ads, default=0)
                self.db.save(uid, alerts=int(rest[0] == "on"), alert_from=top)
                return await self.bot.send_message(uid, t("alert_is_on" if rest[0] == "on" else "alert_is_off", lang))
            return await self.run(uid) if u["query"] else await self.bot.send_message(uid, t("no_query", lang))
        if what == "o" and u["query"] and rest[0] in SORTS:
            await c.answer()
            if not self.busy[uid].locked():
                self.db.save(uid, sort=rest[0])
                await self.run(uid, fresh=True, count=False)
            return
        if what == "x" and u["query"]:
            await c.answer()
            for name, new, _ in relaxed(list(self.db.ads.values()), u["query"], self.rate):
                if name == rest[0]:
                    self.db.save(uid, query=new, draft=new)
                    return await self.run(uid, fresh=True)
            return await self.run(uid, fresh=True)
        if not c.message or c.message.message_id != u["msg"] or rest[0] != u["step"]:
            return await c.answer(t("stale", lang))
        await c.answer()
        if what == "n":
            return await self.back(u)
        await self.answer(u, rest[0], rest[1])

    async def back(self, u):
        step = u["step"]
        if step in ("district", "metro", "uni", "loc"):
            return await self.show(u["id"], "place")
        if step == "budget_text":
            return await self.show(u["id"], "budget")
        order = steps(u["draft"])
        await self.show(u["id"], order[max(0, order.index(step) - 1)] if step in order else "kind")

    async def answer(self, u, step, v):
        uid, q = u["id"], u["draft"]
        if step == "kind":
            q = {"kind": v}
        elif step == "who":
            q["who"] = v
        elif step == "people":
            q["people"] = int(v)
        elif step == "place":
            if v == "m_any":
                q["where"] = {"mode": "any"}
            else:
                q["keys"] = []
                if v == "m_loc":
                    kb = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=t("send_loc", u["lang"]), request_location=True)]], resize_keyboard=True, one_time_keyboard=True)
                    await self.bot.send_message(uid, "📍", reply_markup=kb)
                return await self.show(uid, v[2:], draft=q, new=v == "m_loc")
        elif step in ("district", "metro"):
            keys = q.setdefault("keys", [])
            if v != "ok":
                keys.remove(v) if v in keys else keys.append(v)
                return await self.show(uid, draft=q)
            q["where"] = {"mode": step, "keys": keys}
            step = "place"
        elif step == "uni":
            q["where"] = {"mode": "uni", "keys": [v]}
            step = "place"
        elif step == "budget":
            if v == "other":
                return await self.show(uid, "budget_text")
            if v == "flip":
                q["bper"] = "person" if budget_mode(q) == "total" else "total"
                return await self.show(uid, draft=q)
            q["budget"] = None if v == "any" else {"max": int(v[:-3]), "cur": v[-3:], "per": "person" if budget_mode(q) == "person" else "total"}
        elif step == "rooms" and v != "ok":
            on = q.setdefault("rooms", [])
            on.remove(int(v)) if int(v) in on else on.append(int(v))
            return await self.show(uid, draft=q)
        elif step == "extras" and v != "ok":
            on = q.setdefault("extras", [])
            on.remove(v) if v in on else on.append(v)
            return await self.show(uid, draft=q)
        elif step == "days":
            q["days"] = int(v[1:])
        elif step == "confirm":
            self.db.save(uid, query=q)
            return await self.run(uid, fresh=True)
        await self.show(uid, self.after(q, step), draft=q)

    # --- results ---------------------------------------------------------------------------------------------------
    async def send_card(self, uid, ad, q, lang, title=None, number=None):
        text = (f"{title}\n" if title else "") + cards.card(ad, q, self.rate, lang, number)
        kb = [[B(text=t("open", lang), url=ad["link"])], [B(text=t("taken", lang), callback_data=f"r:taken:{ad['id']}"), B(text=t("wrong", lang), callback_data=f"r:wrong:{ad['id']}")]]
        kw = dict(reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), link_preview_options=LinkPreviewOptions(url=ad["link"], prefer_small_media=True, is_disabled=not ad["photo"]))
        try:
            await self.bot.send_message(uid, text, **kw)
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
            await self.bot.send_message(uid, text, **kw)
        self.db.mark_seen(uid, ad["id"])

    async def pick(self, found, n):
        """First n ads whose post is still up."""
        out = []
        for i in range(0, min(len(found), 60), n):
            part = found[i:i + n]
            ok = await asyncio.gather(*(self.col.alive(a) for a in part))
            out += [a for a, up in zip(part, ok) if up]
            if len(out) >= n:
                break
        return out[:n]

    async def run(self, uid, fresh=False, count=True):
        """count=False: the same search in another order, not a new one for the statistics."""
        if self.busy[uid].locked():
            return
        async with self.busy[uid]:
            u = self.db.user(uid)
            q, lang = u["query"], u["lang"]
            if fresh:
                self.db.c.execute("DELETE FROM seen WHERE user=?", (uid,))
                wait = await self.bot.send_message(uid, t("searching", lang))
            found = search(list(self.db.ads.values()), q, self.rate, self.db.seen(uid), u["sort"])
            page = await self.pick(found, PAGE)
            if fresh:
                left = len([a for a in found if a["id"] in self.db.ads])
                if count:
                    self.db.searched(uid, q, left if page else 0)
                log.info("search kind=%s who=%s where=%s sort=%s found=%d", q["kind"], q.get("who"), (q.get("where") or {}).get("mode"), u["sort"], left)
                await wait.edit_text(t("found", lang, left, t("by_" + u["sort"], lang)) + "\n\n" + t("safety", lang) if page else t("none", lang))
            if not page and fresh:
                return await self.nothing(uid, q, lang)
            for ad in page:
                await self.send_card(uid, ad, q, lang)
                await asyncio.sleep(0.05)
            if fresh and count:
                await self.admin.promo_show(uid, q.get("who"), lang)
            left = len([a for a in found if a["id"] in self.db.ads]) - len(page)
            kb = [[B(text=t("more", lang), callback_data="s:more")]] if left > 0 else []
            kb.append([B(text=("✅ " if o == u["sort"] else "") + t("o_" + o, lang), callback_data=f"o:{o}") for o in SORTS])
            await self.bot.send_message(uid, t("shown", lang, left) if left > 0 else t("shown_all", lang), reply_markup=self.tail(u, kb))

    def tail(self, u, kb):
        lang = u["lang"]
        kb.append([B(text=t("alert_off" if u["alerts"] else "alert_on", lang), callback_data="s:off" if u["alerts"] else "s:on")])
        kb.append([B(text=t("share_btn", lang), url=self.admin.share_url(lang))])
        kb.append([B(text=t("edit", lang), callback_data="s:edit"), B(text=t("restart", lang), callback_data="s:new")])
        return InlineKeyboardMarkup(inline_keyboard=kb)

    async def nothing(self, uid, q, lang):
        options = relaxed(list(self.db.ads.values()), q, self.rate)
        kb = [[B(text=f"{t('x_' + name, lang)}: {n}", callback_data=f"x:{name}")] for name, _, n in options]
        text = (t("none_hint", lang) + "\n\n" if options else "") + t("none_alert", lang)
        await self.bot.send_message(uid, text, reply_markup=self.tail(self.db.user(uid), kb))

    # --- background ------------------------------------------------------------------------------------------------
    async def alerts(self):
        if cards.night():
            return
        top = max(self.db.ads, default=0)
        for uid in self.db.alert_users():
            u = self.db.user(uid)
            seen, q, lang = self.db.seen(uid), u["query"], u["lang"]
            new = [a for a in list(self.db.ads.values()) if a["id"] > u["alert_from"] and a["id"] not in seen and cards.fresh(a) and fits(a, q, self.rate) is not None]
            try:
                for ad in await self.pick(sorted(new, key=lambda a: -a["last_seen"]), 3):
                    await self.send_card(uid, ad, q, lang, t("alert_new", lang))
                    await asyncio.sleep(0.05)
                if len(new) > 3:
                    await self.bot.send_message(uid, t("alert_more", lang, len(new) - 3), reply_markup=InlineKeyboardMarkup(inline_keyboard=[[B(text=t("more", lang), callback_data="s:more")]]))
                self.db.save(uid, alert_from=top)
            except TelegramForbiddenError:  # the user blocked the bot
                self.db.save(uid, alerts=0)
            except Exception:
                log.exception("alert failed")

    async def background(self):
        """Refresh the ads every EVERY seconds; the channel has its own, finer rhythm."""
        due = 0
        while True:
            try:
                if time.time() >= due:
                    due = time.time() + EVERY
                    self.rate = await self.col.rate()
                    await self.col.round()
                    await self.alerts()
                    await self.col.fill()
                    found = await self.col.discover()
                    if found:
                        await self.admin.found(found)
                await self.admin.channel_tick()
            except Exception:
                log.exception("background round failed")
            await asyncio.sleep(min(300, EVERY))

    async def main(self):
        await self.col.open()
        self.rate = self.db.get("rate", {"v": 12_100})["v"]
        for code, uz, ru in ((None, 0, 0), ("ru", 1, 1)):
            names = (("new", "Yangi qidiruv", "Новый поиск"), ("find", "Oxirgi qidiruv", "Повторить поиск"), ("stop", "Xabarlarni o'chirish", "Отключить уведомления"), ("lang", "Til / Язык", "Язык / Til"), *((("reklama", "Reklama berish", "Разместить рекламу"),) if ADVERTISE else ()), ("help", "Yordam", "Помощь"))
            await self.bot.set_my_commands([BotCommand(command=n[0], description=n[2 if code else 1]) for n in names], language_code=code)
        self.admin.username = (await self.bot.me()).username
        try:
            await self.owner_commands()
        except TelegramBadRequest:
            log.warning("owner menu not set")
        self.admin.resume()
        task = asyncio.create_task(self.background())
        try:
            await self.dp.start_polling(self.bot, allowed_updates=["message", "callback_query", "my_chat_member"])
        finally:
            task.cancel()
            await self.col.http.close()


def run():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    db = DB(os.environ.get("DB_PATH", "kvr.db"))
    log.info("ads: %d, read again after rule change: %s", len(db.ads), reread(db))
    bot = Bot(os.environ["BOT_TOKEN"], default=DefaultBotProperties(parse_mode="HTML"))
    asyncio.run(App(bot, db, Collector(db)).main())
