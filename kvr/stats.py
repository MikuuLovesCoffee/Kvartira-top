"""Usage numbers for the bot owner (/stats). The owner's own activity is not counted."""
import html
import json
import os
import shutil
import time
from collections import Counter
from datetime import datetime, timedelta
from statistics import median

from . import places
from .cards import TASHKENT, uzs
from .texts import t

DAY = 86400
STARTED = time.time()
PEOPLE = 20  # names on one page


def today():
    return datetime.now(TASHKENT).date()


def server(lang):
    """Memory and processor use of the bot, free memory and disk of the server (Linux only)."""
    try:
        info = {}
        for path in ("/proc/self/status", "/proc/meminfo"):
            for line in open(path):
                key, _, value = line.partition(":")
                info[key] = value.split()[0] if value.split() else "0"
        cpu = sum(os.times()[:2]) / max(1, time.time() - STARTED) * 100
        disk = shutil.disk_usage("/")
        return [f"🖥 {t('s_bot', lang)}: {int(info['VmRSS']) // 1024} MB RAM, {cpu:.1f}% CPU",
                f"{t('s_server', lang)}: {int(info['MemAvailable']) / 1048576:.1f}/{int(info['MemTotal']) / 1048576:.1f} GB RAM, {disk.free / 1e9:.0f}/{disk.total / 1e9:.0f} GB"]
    except (OSError, KeyError, ValueError):
        return []


def report(db, rate, lang, owner=0):
    one = lambda sql, *a: db.c.execute(sql, a).fetchone()[0]
    now, day0 = time.time(), today()
    start = lambda d: int(datetime(d.year, d.month, d.day, tzinfo=TASHKENT).timestamp())
    days = [day0 - timedelta(days=i) for i in range(7)]

    def new(a, b):
        return one("SELECT count(*) FROM users WHERE id<>? AND created>=? AND created<?", owner, a, b)

    def active(since):
        return one("SELECT count(DISTINCT user) FROM activity WHERE user<>? AND day>=?", owner, since.isoformat())

    lines = [f"<b>{t('s_title', lang)}</b> · {datetime.now(TASHKENT):%d.%m %H:%M}", "",
             f"👥 {t('s_users', lang)}: <b>{one('SELECT count(*) FROM users WHERE id<>?', owner)}</b>",
             f"{t('s_active', lang)}: {t('s_today', lang)} <b>{active(day0)}</b> · 7 {t('s_d', lang)} <b>{active(days[6])}</b> · 30 {t('s_d', lang)} <b>{active(day0 - timedelta(days=29))}</b>",
             f"🔁 {t('s_back', lang)}: <b>{one('SELECT count(*) FROM (SELECT user FROM activity WHERE user<>? GROUP BY user HAVING count(*)>1)', owner)}</b> · 🚫 {t('s_blocked', lang)}: <b>{one('SELECT count(*) FROM users WHERE id<>? AND blocked=1', owner)}</b>",
             f"🔔 {t('s_alerts', lang)}: <b>{one('SELECT count(*) FROM users WHERE id<>? AND alerts=1', owner)}</b>", ""]

    rows = []
    for d in days:
        a = start(d)
        act = one("SELECT count(*) FROM activity WHERE user<>? AND day=?", owner, d.isoformat())
        s = one("SELECT count(*) FROM searches WHERE user<>? AND at>=? AND at<?", owner, a, a + DAY)
        rows.append(f"{d:%d.%m} {new(a, a + DAY):>5} {act:>6} {s:>7}")
    lines += [f"<pre>{t('s_head', lang)}\n" + "\n".join(rows) + "</pre>", ""]

    qs = [(json.loads(r["query"]), r["found"]) for r in db.c.execute("SELECT query, found FROM searches WHERE user<>? AND at>=?", (owner, start(days[6])))]
    if qs:
        empty = sum(not f for _, f in qs)
        lines.append(f"🔎 {t('s_searches', lang)}: <b>{len(qs)}</b>, {t('s_empty', lang)}: <b>{empty}</b> ({100 * empty // len(qs)}%)")
        top = lambda c, name: ", ".join(f"{name(k)} {n}" for k, n in c.most_common(5))
        lines.append(f"{t('f_kind', lang)}: " + top(Counter(q["kind"] for q, _ in qs), lambda k: t(k, lang)))
        lines.append(f"{t('f_who', lang)}: " + top(Counter(q["who"] for q, _ in qs if q.get("who")), lambda k: t(k, lang)))
        spots = Counter()
        for q, _ in qs:
            w = q.get("where") or {}
            spots.update(w.get("districts", []) + w.get("keys", []) or ["loc" if w.get("point") else "any"])
        lines.append(f"{t('f_place', lang)}: " + html.escape(top(spots, lambda k: t("m_" + k, lang) if k in ("any", "loc") else places.name(k, lang)), quote=False))
        person = [b["max"] * (rate if b["cur"] == "USD" else 1) for q, _ in qs for b in [q.get("budget")] if b and b["per"] == "person" and q["kind"] != "daily"]
        if person:
            lines.append(f"{t('s_budget', lang)}: {uzs(median(person), lang)}")
        lines.append("")

    age = int((now - db.get("last_round", now)) / 60)
    reports = dict(db.c.execute("SELECT kind, count(*) FROM reports GROUP BY kind").fetchall())
    lines += [f"🏠 {t('s_ads', lang)}: <b>{len(db.ads)}</b>, {t('s_new24', lang)}: <b>{one('SELECT count(*) FROM ads WHERE gone=0 AND added>? AND first_seen>?', int(now - DAY), int(now - DAY))}</b>",
              f"🔄 {t('s_round', lang, age)}", f"❌ {t('s_reports', lang)}: {reports.get('taken', 0)} / {reports.get('wrong', 0)}"]
    lines += server(lang)
    return "\n".join(lines)


def people(rows, offset, lang):
    """Names that open the Telegram profile."""
    if not rows:
        return t("s_nobody", lang)
    out = [f"<b>{t('s_people', lang)}</b>", ""]
    for n, r in enumerate(rows, offset + 1):
        link = f"https://t.me/{r['username']}" if r["username"] else f"tg://user?id={r['id']}"
        name = html.escape(r["name"] or str(r["id"]), quote=False)
        at = f" @{r['username']}" if r["username"] else ""
        day = datetime.fromisoformat(r["last"]).date() if r["last"] else datetime.fromtimestamp(r["created"], TASHKENT).date()
        out.append(f"{n}. <a href=\"{link}\">{name}</a>{at} · {day:%d.%m} · 🔎 {r['searches']}{' · 🔔' if r['alerts'] else ''}")
    return "\n".join(out + ["", t("s_people_note", lang)])
