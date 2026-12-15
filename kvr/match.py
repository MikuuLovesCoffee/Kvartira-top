"""Compare one ad with what the client asked for.

Rule: an ad is dropped only when it clearly does NOT fit. When the post just does not say something
(price, who for, free places), it stays and the card shows "not stated".
"""
import time

from . import places

DAY = 86400
NEAR_KM = 1.6      # metro chosen: a place this close counts as near
AROUND_KM = 3.0    # university or own location chosen
STEPS = {"days": 15}
SORTS = ("cheap", "new", "best")  # the first one is what everybody starts with


def usd_to(ad, rate):
    if not ad.get("price"):
        return None
    return ad["price"] * rate if ad["cur"] == "USD" else ad["price"]


def per_person(ad, q, rate):
    total = usd_to(ad, rate)
    if total is None:
        return None
    return total / max(1, q.get("people") or 1) if ad["kind"] in ("whole", "daily") else total


def who_ok(ad, want):
    who = set(ad["who"])
    if not want or not who:
        return True
    if want in ("family", "couple"):
        return "family" in who
    if want == "mixed":  # girls and boys together
        return {"girls", "boys"} <= who
    return want in who


def sides(w):
    """(districts, metro stations) of a request; both can be chosen together."""
    w = w or {}
    return {"district": (w.get("keys"), []), "metro": ([], w.get("keys")), "mix": (w.get("districts"), w.get("keys"))}.get(w.get("mode"), ([], []))


def join(districts, metro):
    """The other way round; None when nothing is chosen."""
    if districts and metro:
        return {"mode": "mix", "districts": districts, "keys": metro}
    return {"mode": "district", "keys": districts} if districts else {"mode": "metro", "keys": metro} if metro else None


def where(ad, q):
    """None = does not fit, else (rank, km): 0 = that very place, 1 = near it, 2 = only the same district is known."""
    w = q.get("where") or {}
    mode = w.get("mode", "any")
    if mode == "mix":  # one of the two is enough
        found = [f for f in (where(ad, {"where": join(w["districts"], [])}), where(ad, {"where": join([], w["keys"])})) if f]
        return min(found, key=lambda f: f[0]) if found else None
    if mode == "any":
        return 0, None
    if mode == "district":
        return (0, None) if set(w["keys"]) & set(ad["districts"]) else None
    targets = [places.POINTS[k] for k in w.get("keys", []) if k in places.POINTS] or ([tuple(w["point"])] if w.get("point") else [])
    limit = NEAR_KM if mode == "metro" else AROUND_KM
    if set(w.get("keys", [])) & set(ad["points"]):
        return 0, 0.0
    spots = [places.POINTS[p] for p in ad["points"] if p not in places.UNIS] or [places.POINTS[p] for p in ad["points"]]
    if spots:
        d = min(places.km(a, b) for a in targets for b in spots)
        return (0 if d <= 0.6 else 1, d) if d <= limit else None
    near = {(places.METRO.get(k) or places.LANDMARKS[k])[4] for k in near_keys(targets)}
    return (2, None) if near & set(ad["districts"]) else None


def near_keys(targets):
    return [k for t in targets for k, _ in places.nearest(t, 1.2)]


def extras_ok(ad, extras):
    f = ad["flags"]
    for e in extras or []:
        if e == "nobroker" and f["broker"]:
            return False
        if e == "nohost" and f["host"]:
            return False
        if e == "utilities" and f["utilities"] is False:
            return False
        if e == "photo" and not ad["photo"]:
            return False
        if e in ("washer", "wifi", "aircon") and not f[e]:
            return False
    return True


def fits(ad, q, rate, now=None):
    """None or a sort key (smaller = better)."""
    now = now or time.time()
    if now - ad["last_seen"] > (q.get("days") or 15) * DAY:
        return None
    kinds = {"either": ("share", "whole")}.get(q["kind"], (q["kind"],))
    if ad["kind"] not in kinds or not who_ok(ad, q.get("who")):
        return None
    people = q.get("people") or 1
    if ad["kind"] in ("share", "hostel") and ad["need"] and ad["need"] < people:
        return None
    if ad["kind"] == "whole" and q["kind"] != "share" and q.get("rooms") and ad["rooms"]:
        if not (ad["rooms"] in q["rooms"] or (4 in q["rooms"] and ad["rooms"] >= 4)):
            return None
    b = q.get("budget")
    if b:
        have = per_person(ad, q, rate) if b["per"] == "person" else usd_to(ad, rate)
        limit = b["max"] * rate if b["cur"] == "USD" else b["max"]
        if have is not None and (have > limit * 1.02 or have < (b.get("min") or 0) * limit / b["max"] * 0.98):
            return None
    place = where(ad, q)
    if place is None or not extras_ok(ad, q.get("extras")):
        return None
    unknown = (not ad["price"]) + (not ad["who"] and bool(q.get("who")))
    return place[0], unknown, -ad["last_seen"]


def order(ad, key, q, rate, sort):
    if sort == "new":
        return -ad["last_seen"],
    if sort == "cheap":  # ads without a price come last
        price = per_person(ad, q, rate)
        return price is None, price or 0, key
    return key


def unique(ads, shown=()):
    """One ad per flat, the best of its copies (without a broker, with a contact). The rest go to "twins". Flats already shown are left out."""
    groups, by = [], {}
    for ad in shown:
        by.update(dict.fromkeys(ad.get("same", ()), None))
    for ad in ads:
        mine = ad.get("same", ())
        hit = next((k for k in mine if k in by), None)
        group = by[hit] if hit else []
        if not hit:
            groups.append(group)
        by.update((k, group) for k in mine if k not in by)
        if group is not None:
            group.append(ad)
    out = []
    for g in groups:
        best = min(g, key=lambda a: (not a["flags"]["nobroker"], not (a["phones"] or a["users"])))
        out.append({**best, "twins": [(a["id"], a["link"]) for a in g if a is not best]})
    return out


def search(ads, q, rate, skip=(), sort="best"):
    now = time.time()
    out = [(key, ad) for ad in ads if ad["id"] not in skip for key in [fits(ad, q, rate, now)] if key is not None]
    out.sort(key=lambda x: order(x[1], x[0], q, rate, sort))
    return unique([ad for _, ad in out], [ad for ad in ads if ad["id"] in skip])


def relaxed(ads, q, rate, skip=()):
    """When nothing fits: each single change that would help, with how many ads it gives."""
    tries = []
    if (q.get("days") or 15) < 15:
        tries.append(("days", {**q, "days": 15}))
    if q.get("budget"):
        tries.append(("budget", {**q, "budget": {**q["budget"], "max": round(q["budget"]["max"] * 1.25)}}))
        if q["budget"].get("min"):
            tries.append(("cheaper", {**q, "budget": {k: v for k, v in q["budget"].items() if k != "min"}}))
    if q.get("extras"):
        tries.append(("extras", {**q, "extras": []}))
    if q.get("rooms"):
        tries.append(("rooms", {**q, "rooms": []}))
    if q["kind"] in ("share", "whole") and q.get("who"):  # shared flats need to know who is asking
        tries.append(("kind", {**q, "kind": "either"}))
    if (q.get("where") or {}).get("mode", "any") != "any":
        tries.append(("where", {**q, "where": {"mode": "any"}}))
    found = [(name, new, len(search(ads, new, rate, skip))) for name, new in tries]
    found = [f for f in found if f[2]]
    if not found and len(tries) > 1:
        wide = {**q, "days": 15, "budget": None, "extras": [], "rooms": [], "where": {"mode": "any"}}
        n = len(search(ads, wide, rate, skip))
        if n:
            found = [("all", wide, n)]
    return found
