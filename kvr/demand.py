"""What people look for, for the owner: every answer added up, and the last requests one by one (without names)."""
import html
import json
import time
from collections import Counter
from datetime import datetime
from statistics import median

from . import places
from .cards import TASHKENT, budget_sum, budget_text, place_text, uzs
from .match import sides
from .texts import t

DAY = 86400
PERIODS = (7, 30, 90)
PAGE = 10


def load(db, owner, days):
    since = int(time.time()) - days * DAY
    return [(r["user"], json.loads(r["query"]), r["found"]) for r in db.c.execute("SELECT user, query, found FROM searches WHERE user<>? AND at>=?", (owner, since))]


def count(rows, values):
    """{answer: how many people gave it}. A person who repeats a search counts once."""
    return Counter(v for _, v in {(user, v) for user, q, _ in rows for v in values(q)})


def unit(q):
    return "per_day" if q["kind"] == "daily" else "per_person" if q["budget"]["per"] == "person" else "total"


def uni(q):
    w = q.get("where") or {}
    return w["keys"] if w.get("mode") == "uni" else []


def report(db, rate, lang, owner, days):
    rows = load(db, owner, days)
    lines = [f"<b>{t('dm_title', lang)}</b> · {days} {t('s_d', lang)}", ""]
    if not rows:
        return "\n".join(lines + [t("dm_empty", lang)])
    lines += [t("dm_total", lang, len({u for u, _, _ in rows}), len(rows)), f"<i>{t('dm_note', lang)}</i>", ""]

    def add(title, counts, name, top=12, by_value=False):
        if counts:
            items = sorted(counts.items(), key=lambda x: x[0]) if by_value else counts.most_common(top)
            more = len(counts) - len(items)
            lines.append(f"<b>{title}</b>\n" + " · ".join(f"{html.escape(name(k), quote=False)} – {n}" for k, n in items) + (f" · +{more}" if more else ""))

    word, spot = lambda k: t(k, lang), lambda k: places.name(k, lang)
    add(t("f_kind", lang), count(rows, lambda q: [q["kind"]]), word)
    add(t("f_who", lang), count(rows, lambda q: [q["who"]] if q.get("who") else []), word)
    add(t("f_people", lang), count(rows, lambda q: [q["people"]] if q.get("people") else []), lambda n: t("dm_people", lang, f"{n}+" if n >= 6 else n), by_value=True)
    lines.append("")
    add(t("m_district", lang), count(rows, lambda q: sides(q.get("where"))[0] or []), spot)
    add(t("m_metro", lang), count(rows, lambda q: sides(q.get("where"))[1] or []), spot)
    add(t("m_uni", lang), count(rows, uni), spot)
    add(t("dm_loc", lang), count(rows, lambda q: [q["where"].get("near") or ""] if (q.get("where") or {}).get("mode") == "loc" else []), lambda k: spot(k) if k else t("dm_unknown", lang))
    anywhere = count(rows, lambda q: ["any"] if (q.get("where") or {}).get("mode", "any") == "any" else [])
    add(t("m_any", lang), anywhere, lambda k: t("dm_chose", lang))
    lines.append("")
    for u in ("per_person", "total", "per_day"):
        mine = [r for r in rows if r[1].get("budget") and unit(r[1]) == u]
        if mine:
            middle = median(q["budget"]["max"] * (rate if q["budget"]["cur"] == "USD" else 1) for _, q, _ in mine)
            add(f"{t('f_budget', lang)} ({t(u, lang)}), {t('dm_middle', lang, uzs(middle, lang))}", count(mine, lambda q: [(q["budget"].get("min"), q["budget"]["max"], q["budget"]["cur"])]), lambda k: budget_sum(dict(zip(("min", "max", "cur"), k)), lang), top=10)
    add(t("f_budget", lang), count(rows, lambda q: [] if q.get("budget") else ["any"]), lambda k: t("any_budget", lang))
    add(t("f_rooms", lang), count(rows, lambda q: q.get("rooms") or []), lambda n: t("rooms_n", lang, f"{n}+" if n == 4 else n), by_value=True)
    add(t("f_extras", lang), count(rows, lambda q: q.get("extras") or []), word)
    add(t("f_days", lang), count(rows, lambda q: [q.get("days", 15)]), lambda d: t(f"d{d}", lang), by_value=True)
    lines.append("")
    missed = [r for r in rows if not r[2]]
    add(t("dm_missed", lang), count(missed, lambda q: [f"{t(q['kind'], lang)}, {place_text(q.get('where'), lang)}"]), str, top=6)
    users = {r["id"]: r for r in db.c.execute("SELECT id, lang, source FROM users")}
    people = [users[u] for u in {u for u, _, _ in rows} if u in users]
    add(t("dm_source", lang), Counter(r["source"] or "" for r in people), lambda s: s or t("ad_direct", lang), top=8)
    add(t("dm_lang", lang), Counter(r["lang"] for r in people), lambda s: {"uz": "O'zbekcha", "ru": "Русский"}.get(s, s))
    text = "\n".join(lines)
    while len(text) > 4000:  # Telegram's limit is 4096: drop whole lines from the end
        lines.pop()
        text = "\n".join(lines)
    return text


def one(r, lang):
    q = json.loads(r["query"])
    out = [t(q["kind"], lang)]
    if q.get("who"):
        out.append(t(q["who"], lang) + (f" ×{q['people']}" if q.get("people") else ""))
    where_ = q.get("where") or {}
    out.append(t("near", lang, places.name(where_["near"], lang)) if where_.get("near") else place_text(where_, lang))
    out.append(budget_text(q.get("budget"), lang, q["kind"] == "daily") if q.get("budget") else f"{t('f_budget', lang)}: {t('any_budget', lang)}")
    if q.get("rooms"):
        out.append(t("rooms_n", lang, ", ".join(f"{n}+" if n == 4 else str(n) for n in sorted(q["rooms"]))))
    out += [t(e, lang) for e in q.get("extras") or []]
    out.append(t(f"d{q.get('days', 15)}", lang))
    at = datetime.fromtimestamp(r["at"], TASHKENT)
    return f"<b>{at:%d.%m %H:%M}</b> · {t('dm_found', lang, r['found'])}\n" + html.escape(" · ".join(out), quote=False)


def requests(db, lang, owner, offset):
    """(text, is there an older page)"""
    rows = db.c.execute("SELECT at, query, found FROM searches WHERE user<>? ORDER BY at DESC, rowid DESC LIMIT ? OFFSET ?", (owner, PAGE + 1, offset)).fetchall()
    parts = [f"<b>{t('dm_last', lang)}</b>"] + ([one(r, lang) for r in rows[:PAGE]] or [t("dm_empty", lang)])
    while len("\n\n".join(parts)) > 4000:
        longest = max(range(1, len(parts)), key=lambda i: len(parts[i]))
        parts[longest] = html.escape(html.unescape(parts[longest].split("\n", 1)[1])[:150], quote=False) + "…"
    return "\n\n".join(parts), len(rows) > PAGE
