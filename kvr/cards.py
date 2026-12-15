"""Turn an ad or a request into text."""
import html
import re
import time
from datetime import datetime, timedelta, timezone

from . import places
from .match import per_person, where
from .texts import t

TASHKENT = timezone(timedelta(hours=5))


def uzs(v, lang):
    if v >= 1_000_000:
        return f"{v / 1e6:.2f}".rstrip("0").rstrip(".") + " " + t("mln", lang)
    return f"{v / 1000:.0f} " + t("ming", lang)


def amount(v, cur, lang):
    return f"${v:,.0f}".replace(",", " ") if cur == "USD" else uzs(v, lang)


def day(ts, lang):
    d, now = datetime.fromtimestamp(ts, TASHKENT), datetime.now(TASHKENT)
    n = (now.date() - d.date()).days
    return f"{t('today', lang)} {d:%H:%M}" if n <= 0 else f"{t('yesterday', lang)} {d:%H:%M}" if n == 1 else f"{t('days_ago', lang, n)} ({d:%d.%m})"


def card(ad, q, rate, lang, number=None):
    f, lines, ask = ad["flags"], [], []
    who = ", ".join(t("w_" + w, lang) for w in ("girls", "boys", "family") if w in ad["who"])
    lines.append(f"<b>{str(number) + '. ' if number else ''}{t('c_' + ad['kind'], lang)}{' · ' + who if who else ''}</b>")
    if ad["price"]:
        unit = t("per_day", lang) if ad["kind"] == "daily" else t("per_person", lang) if ad["kind"] == "share" else ""
        other = f" (≈ {uzs(ad['price'] * rate, lang)})" if ad["cur"] == "USD" else f" (≈ ${ad['price'] / rate:.0f})" if ad["kind"] == "whole" else ""
        line = f"💰 <b>{amount(ad['price'], ad['cur'], lang)}</b>{other} {unit}".rstrip()
        if ad["kind"] == "whole" and (q.get("people") or 1) > 1 and q.get("who") not in ("family", "couple"):
            line += " · " + t("each", lang, uzs(per_person(ad, q, rate), lang))
        if ad.get("was"):
            line += "\n📉 " + t("was", lang, amount(ad["was"], ad["cur"], lang))
        lines.append(line)
    else:
        lines.append("💰 " + t("no_price", lang))
        ask.append("a_price")
    pts = [places.name(p, lang) for p in ad["points"][:3]]
    spot = ", ".join(dict.fromkeys([places.name(d, lang) for d in ad["districts"][:2]] + pts))
    fit = where(ad, q)
    if fit and fit[0] == 2:
        spot += f" ({t('same_district', lang)})"
    elif fit and fit[1]:
        spot += f" ({t('km', lang, f'{fit[1]:.1f}')})"
    lines.append("📍 " + html.escape(spot, quote=False))
    size = [t("rooms_n", lang, ad["rooms"])] if ad["rooms"] else []
    if ad["need"]:
        size.append(t("places_n", lang, ad["need"]))
    elif ad["kind"] == "share":
        ask.append("a_people")
    if size:
        lines.append("🛏 " + " · ".join(size))
    facts = []
    if f["nobroker"]:
        facts.append(t("says_nobroker", lang))
    elif f["broker"] or f["fee"]:
        facts.append(t("has_broker", lang) + (f" {f['fee']}%" if f["fee"] else ""))
    else:
        ask.append("a_broker")
    if f["host"] or f["nohost"]:
        facts.append(t("host_yes" if f["host"] else "host_no", lang))
    elif ad["kind"] == "share":
        ask.append("a_host")
    if f["utilities"] is not None:
        facts.append(t("util_yes" if f["utilities"] else "util_no", lang))
    else:
        ask.append("a_util")
    if f["deposit"]:
        facts.append(t("deposit", lang))
    facts += [t(k, lang) for k in ("washer", "wifi", "aircon") if f[k]]
    if facts:
        lines.append("ℹ️ " + ", ".join(facts))
    if not ad["who"]:
        ask.insert(0, "a_who")
    if ask:
        lines.append(f"❔ {t('ask', lang)}: " + ", ".join(t(a, lang) for a in ask))
    lines.append("🕒 " + day(ad["last_seen"], lang) + (" · " + t("copies", lang, ad["copies"]) if ad["copies"] > 1 else ""))
    contact = ["+998" + p for p in ad["phones"]] + ["@" + u for u in ad["users"]]
    if contact:
        lines.append("📞 " + ", ".join(contact[:3]))
    if ad.get("twins"):
        links = ", ".join(f'<a href="{link}">{n}</a>' for n, (_, link) in enumerate(ad["twins"][:5], 1))
        lines.append(f"🔁 {t('twins', lang, len(ad['twins']))}: {links}")
    body = ad["text"][:700] + ("…" if len(ad["text"]) > 700 else "")
    lines.append(f"<blockquote expandable>{html.escape(body, quote=False)}</blockquote>")
    return "\n".join(lines)


def post(ad, rate, lang="uz"):
    """Short version for the channel: no phone numbers, the original post has them."""
    f = ad["flags"]
    who = ", ".join(t("w_" + w, lang) for w in ("girls", "boys", "family") if w in ad["who"])
    other = f" (≈ {uzs(ad['price'] * rate, lang)})" if ad["cur"] == "USD" else ""
    unit = " " + t("per_person", lang) if ad["kind"] == "share" else ""
    spot = ", ".join(dict.fromkeys([places.name(d, lang) for d in ad["districts"][:2]] + [places.name(p, lang) for p in ad["points"][:2]]))
    lines = [f"<b>{t('c_' + ad['kind'], lang)} · {who}</b>", "", f"💰 <b>{amount(ad['price'], ad['cur'], lang)}</b>{other}{unit}", "📍 " + html.escape(spot, quote=False)]
    size = ([t("rooms_n", lang, ad["rooms"])] if ad["rooms"] else []) + ([t("places_n", lang, ad["need"])] if ad["need"] else [])
    if size:
        lines.append("🛏 " + " · ".join(size))
    facts = [t(k, lang) for k, on in (("says_nobroker", f["nobroker"]), ("host_no", f["nohost"]), ("util_yes", f["utilities"]), ("washer", f["washer"]), ("wifi", f["wifi"]), ("aircon", f["aircon"])) if on]
    if facts:
        lines.append("ℹ️ " + ", ".join(facts))
    tags = ["#" + re.sub(r"\W", "", places.name(d, lang)) for d in ad["districts"][:2]] + ["#" + t("w_" + w, lang) for w in ad["who"]]
    return "\n".join(lines + ["", " ".join(tags)])


def saved(rows, ads, lang):
    """The list of saved ads. ads = ads that are still up."""
    out = [f"<b>{t('sv_title', lang)}</b>"]
    for n, r in enumerate(rows, 1):
        i, live = r["info"], r["ad"] in ads
        head = [t("c_" + i["kind"], lang), amount(i["price"], i["cur"], lang) if i["price"] else t("no_price", lang)] + ([t("rooms_n", lang, i["rooms"])] if i["rooms"] else [])
        spot = ", ".join(dict.fromkeys(places.name(p, lang) for p in (i["districts"] or [])[:1] + (i["points"] or [])[:2]))
        contact = ["+998" + p for p in i["phones"] or []] + ["@" + u for u in i["users"] or []]
        text = f"{n}. {' · '.join(head)}\n📍 {html.escape(spot, quote=False)}" + (f" · 📞 {contact[0]}" if contact else "") + f"\n<a href=\"{i['link']}\">{t('sv_open', lang)}</a>"
        out.append(text if live else f"{text} · {t('sv_gone' if r['state'] == 'gone' else 'sv_old', lang)}")
    return "\n\n".join(out)


def place_text(w, lang):
    mode = (w or {}).get("mode", "any")
    if mode == "any":
        return t("m_any", lang)
    if w.get("point"):
        return "📍 " + t("near", lang, t("my_loc", lang))
    if mode == "mix":
        return t("or", lang, place_text({"mode": "district", "keys": w["districts"]}, lang), place_text({"mode": "metro", "keys": w["keys"]}, lang))
    names = ", ".join(places.name(k, lang) for k in w["keys"])
    return names if mode == "district" else t("near", lang, names)


def budget_sum(b, lang):
    high = amount(b["max"], b["cur"], lang)
    return f"{amount(b['min'], b['cur'], lang)}–{high}" if b.get("min") else t("up_to", lang, high)


def budget_text(b, lang, daily=False):
    if not b:
        return t("any_budget", lang)
    unit = "per_day" if daily else "per_person" if b["per"] == "person" else "total"
    return budget_sum(b, lang) + f" ({t(unit, lang)})"


def summary(q, lang):
    rows = [("f_kind", t(q["kind"], lang))]
    if q.get("who"):
        rows.append(("f_who", t(q["who"], lang)))
    if q.get("people"):
        rows.append(("f_people", str(q["people"]) + ("+" if q["people"] >= 6 else "")))
    rows += [("f_place", html.escape(place_text(q.get("where"), lang), quote=False)), ("f_budget", budget_text(q.get("budget"), lang, q["kind"] == "daily"))]
    if q["kind"] in ("whole", "either", "daily"):
        rows.append(("f_rooms", ", ".join(f"{r}+" if r == 4 else str(r) for r in sorted(q.get("rooms") or [])) or t("any_rooms", lang)))
    if q.get("extras"):
        rows.append(("f_extras", ", ".join(t(e, lang) for e in q["extras"])))
    rows.append(("f_days", t(f"d{q.get('days', 15)}", lang)))
    return "\n".join(f"{t(k, lang)}: <b>{v}</b>" for k, v in rows)


def night():
    return not 8 <= datetime.now(TASHKENT).hour < 23


def fresh(ad):
    return time.time() - ad["first_seen"] < 2 * 86400
