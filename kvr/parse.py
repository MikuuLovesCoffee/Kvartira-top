"""Read one rental post with fixed rules (no AI): type, who it is for, price, rooms, free places, area, conditions."""
import hashlib
import re

from . import places
from .normalize import clean, norm

PHONE = re.compile(r"(?<!\d)(?:\+? ?998[ \-.()]*)?\(?(\d{2})\)?[ \-.,]*(\d{3})[ \-.,]*(\d{2})[ \-.,]*(\d{2})(?!\d)")
CODES = {"20", "33", "50", "55", "61", "62", "65", "66", "67", "69", "70", "71", "73", "74", "75", "76", "77", "78", "79", "87", "88", "90", "91", "93", "94", "95", "97", "98", "99"}
USER = re.compile(r"(?<![\w/.])@([A-Za-z]\w{4,31})")

GIRLS = re.compile(r"\bki+z(?!il|ik)|\dki+z|taki+z|\bkz\b|devu?sh|devoch|devch|\bayol|jenshin|\bstudentk")
BOYS = re.compile(r"\bbol+a?lar(?!i\b|ni\b|im|siz|i bor|i bilan)|\bbol+ar?ga|\bbolla|\d ?(?:ta )?bol+a(?!li)|\byigit|\bparen|\bparn|rebyat|\bogil|\bugil|\berkak|mujch|molodoy chel")
FAMILY = re.compile(r"\b[oa]+[iy]la|\bsem[yi]+|\bsemey|er[ -]?h[oa]tin|kelin ?kuyov")
ANYONE = re.compile(r"farki yo|hammaga|barchaga|kimga b[ou]lsa|lyubo[my]|dlya vseh")
NOT_FAMILY = re.compile(r"[oa]ilaga (berilmaydi|emas|yok)|semya?[mi]? ne")
NOT_GIRLS = re.compile(r"ki+z\w* (berilmaydi|emas|olinmaydi)|devush\w+ ne ")
NOT_BOYS = re.compile(r"(bol+a\w*|yigit\w*) (berilmaydi|emas|olinmaydi)|parn\w+ ne ")

SALE = re.compile(r"s[oa]ti ?la?di|s[oa]tuvda|prodam|proda[yeo]t|prodaj|ip[oa]t[ei]k|\bkuplyu|s[oa]tib olam")
RENT = re.compile(r"ijara|arend|sda[yeo]|sdam|beri?ladi|sherik|podsel|kvartirant")
HOME = re.compile(r"kvart|\bkvr|\bkv\b|\bkva|\buy\b|\buyi|h[oa]na|k[oa]mn|hovli|honad|[oa]ilaga|(?:ki+z|bola|yigit|sherik)\w* (?:kerak|kere|kk)\b|turiladi|\bd[oa]m\b|\bjoy|sherik|hostel|y[oa]t[oa]kh|podsel|odnushk|dvushk|\b\d[*/]\d{1,2}[*/]\d")
NOT_HOME = re.compile(r"nejil|ofis\w* (ijara|beri)|arend\w* ofis|magazin (ijara|sotil|beri)|kommerch|tijorat|sklad\b|ish ?chi(lar)? kerak|ishga (olam|taklif|kabul)|vakans|rabota\b|odam k[ou]sh|reklama narh|ogohlantirish|kanalga odam|mebel(lar)? (buyurt|s[oa]til)")
SEEK = re.compile(
    r"izlayap|izlaym|kidir[iyu]?[ay]?[yp](?!\w*(?:siz|mi\b))|kidirm[oa]k|kidirilm|\bish[ue]m?\b|\bishu |snim[ue]|\bnujn[ao] (kv|k[oa]m|jil)|ijaraga olam|"
    r"(kv\w*|uy|joy|honadon|h[oa]na\w*) (srochn\w+ |tez(da)? )?(kerak|kere|kk)\b")
OFFER = re.compile(r"beri?ladi|joy(i|imiz|lar)? b[oa]r|j[oa]y b[ou]r|kv\w* b[oa]r|uy b[oa]r|sda[yeo]|sdam|[oa]linadi|[oa]lamiz|sherik\w* kerak|(ki+z|bola|yigit|ogil|sherik|k[iy]shi|[oa]dam)\w* (kerak|kere|kk)\b|nechi kishi kerak|narhi|tsena")
CLOSED = re.compile(r"el[oa]n yopil|t[oa]pshirildi|band b[ou]ldi|joy t[ou]ldi|akt?ual emas|ne aktual|\bsdan[oa]?\b|sdali|uje sda|berildi\b(?! ?ladi)|s[oa]tildi\b")

DAILY = re.compile(r"kunlik|kuniga|sut[oa]?ch?k|p[oa]s[ou]t|s[oa]atlik|s[oa]at(ga|iga)|krat?k[oa]sroch")
MONTHLY = re.compile(r"[oa]ylik|[oa]yiga|\b[oa]y\b|uzok mud|dolgosr|v mesya")
HOSTEL = re.compile(r"h[oa]stel|obshe?jit|obshag")
DORM = re.compile(r"y[oa]t[oa]kh[oa]na")                        # "yotoqxona" is a dormitory, but also just a bedroom
ONE_ROOM = re.compile(r"\bsp[ao]l\w*|\bzal(ga|da|ni)?\b")  # price of one room, not of the flat
ROOM_LET = re.compile(                                          # one room of a flat is let, not the flat
    r"\b(?:1|bir) ?(?:ta)? ?(?:al[oa]hida )?h[oa]na(?:si|sini|sida)? ?(?:ijaraga |arendaga )?beri?l|\b(?:1|bir) ?(?:ta )?h[oa]nasi(?:ga|ni)?\b|\bal[oa]hida h[oa]na (?:ijaraga |arendaga )?beri?l|"
    r"h[oa]nali (?:kv\w*|uy\w*|h[oa]vli\w*)(?:da|ni|ning) (?:1|bir) ?(?:ta)? ?h[oa]na|sda\w+ (?:\w+ )?k[oa]mnatu\b|arenda (?:\w+ )?k[oa]mnat[iu]\b|k[oa]mnat[au] v (?:\d|kv|dvuh|treh)|uy egasi bilan birga yash")
SHARE = re.compile(
    r"sherik|podsel|nechi kishi kerak|(kishi|[oa]dam)(si)? ?(b[oa]shi|uchun narh)|har bir|s cheloveka|s kajd|"
    r"\b(ki+z|bola|yigit|ogil|talaba|student|sherik)\w*( b[oa]la\w*| ayol\w*)? ?(uchun )?(\d\S* ?(ta|nafar)? )?(kerak|kere|kk|joy)\b|\d ?(ta|nafar|kishi\w*)? ?joy|joy b[oa]r|k[oa]yk[oa]|kr[oa]vat joy|koyka")
NO_BROKER = re.compile(r"be[zs] ?makl|maklers[ie]z|makl[ei]rs[ie]z|makler(lik)? ?(haki)? ?(yo|kerak ?mas|emas)|be[zs] posred|vositachis|komissiyasiz|uy egasidan|egasidan|ot hozyain|bez rielt|bez kom")
BROKER = re.compile(r"makl[ei]r|riel?[ty]|agen(t|s)|vositachi|komiss?i|uslug[ai]")
FEE = re.compile(r"(?:makl\w*|riel\w*|komis\w*|uslug\w*|agen\w*|hizmat\w*|haki)[^\n%]{0,25}?(\d{2,3}) ?(?:%|pros?t?s?ent|foiz|f\b)|(\d{2,3}) ?(?:%|foiz)")
NO_HOST = re.compile(r"be[zs] ?h[oa]z[yi]*[ay]|h[oa]z[yi]*[ayi]*[yi]*k[ae]?s[ie]z|bez hozya|egasi (yo|turmaydi)|egas[ie]z|h[oa]zyaykasi? yo")
HOST = re.compile(r"h[oa]z[yi]*[ay]*[yi]?[kn]a?[^\n]{0,12}(bilan|bn|bor|li\b)|h[oa]z[yi]*[ay]+y?kali|s h[oa]zya[yi]|uy egasi bilan|egasi bilan|kim bilan: [oa]ila")
UTIL_IN = re.compile(r"k[oa]m+[uo]n?[ae]?l\w*[^\n\d]{0,18}(ich[ik]?i?d|kirgan|vklyuch|vhodit|ichki|tekin|bepul|kirad)|vse vklyuch|k[oa]munal(ka)? vnutri")
UTIL_OUT = re.compile(r"k[oa]m+[uo]n?[ae]?l\w*[^\n]{0,18}(al[oa]hida|[oa]rtada|tashkari|tolanadi|otdel)|\+ ?(k[oa]mm?un|svet)")
WASHER = re.compile(r"kir ?(yuv|m[oa]sh)|kirm[oa]sh|stiral")
WIFI = re.compile(r"\bshi-?fi|\bvi-?fi|v[ao]y ?f[ao]y|internet")
AIRCON = re.compile(r"k[oa]nd[ei]t?s")
DEPOSIT = re.compile(r"d[ei]p[oa]z[ie]t|dip[oa]zit|garov|zal[oa]g|pr[ei]d[oa]plata|[oa]ldindan t[ou]l[oa]v")

_WORDNUM = {"bir": 1, "ikki": 2, "uch": 3, "tort": 4, "turt": 4, "besh": 5}


def phones(text: str):
    out = []
    for m in PHONE.finditer(text):
        if m[1] in CODES and "".join(m.groups()) not in out:
            out.append("".join(m.groups()))
    return out


def money(t: str, low=300_000, usd_low=40):
    """[(amount, 'UZS'|'USD')] in the order they appear in normalized text."""
    out = []

    def add(pos, v, cur):
        if cur == "USD" and usd_low <= v <= 6000 or cur == "UZS" and low <= v <= 80_000_000:
            out.append((pos, round(v), cur))

    used = []
    rules = (
        (r"\$ ?(\d{1,2}[.,]\d{3}|[1-5] \d{3}|\d{2,4})(?![\d.])|(?<![\d.,])(\d[.,]\d{3}|(?<![/*])(?<![/*] )[1-5] \d{3}|\d{2,4}) ?(?:-|a)? ?(?:\$|dol|doll|y\.? ?e\b|u\.? ?e\b|usd|sh\.? ?e\b|uye\b|aku?sh)", "USD"),
        (r"(?<![\d.,])(\d{1,2}(?:[.,]\d{1,3})?) ?-? ?(?:ta )?(?:mln|ml\b|mil+i[oa]n|mil+yo?n|mlyn|miln|mln\w*)(?: ?(?:u)? ?(\d{2,3})(?: ?(?:ming|min\b|k\b|000|t\b))?(?! ?(?:ta|kishi|ki+z|\d)))?", "MLN"),
        (r"(?<![\d.,])(\d{2,4}) ?-? ?(?:ming|min\b|mig\b|mng|k\b|tis|tys)", "K"),
        (r"(?<![\d.,])(\d{1,2}[ .,]\d{3}[ .,]?\d{3}|\d{2,3}[ .,]?000|\d{7})(?![\d])", "RAW"),
    )
    for rx, kind in rules:
        for m in re.finditer(rx, t):
            if any(a < m.end() and m.start() < b for a, b in used):
                continue
            raw = m[1] or (m[2] if kind == "USD" else None)
            if kind == "USD":
                v, cur = float(re.sub(r"\D", "", raw)), "USD"
            elif kind == "MLN":
                v, cur = float(raw.replace(",", ".")) * 1e6, "UZS"
                if m[2] and float(raw.replace(",", ".")).is_integer():
                    v += int(m[2]) * 1000
            elif kind == "K":
                v, cur = int(raw) * 1000.0, "UZS"
            else:
                v, cur = float(re.sub(r"\D", "", raw)), "UZS"
            used.append((m.start(), m.end()))
            add(m.start(), v, cur)
    return [(v, c) for _, v, c in sorted(out)]


_PRICE_LABEL = re.compile(r"narh\w*|tsen[ai]\w*|st[oa]im[oa]st|price|\bnarhi|oyiga|\b[oa]ylik")
_NOT_RENT = re.compile(r"(d[ei]p[oa]z[ie]t|dip[oa]zit|garov|zal[oa]g|pr[ei]d[oa]plat\w*|k[oa]m+[uo]n\w*|svet|makl(?!\w*s[ie]z)\w*|haki|riel\w*)(?:(?!narh|tsen)[^\n\d]){0,14}\$?[\d., ]{2,12}(\$|ming|mln|som|sum|000|k\b|%)?")


def price(t: str, share: bool, daily: bool):
    low, usd_low = (50_000, 8) if daily else (300_000, 40)
    t = PHONE.sub(" ", t)
    t = _NOT_RENT.sub(" ", t)
    t = re.sub(r"(\d ?/ ?\d{1,2} ?/ ?\d{1,2})[.,](?=\d{3} ?\$)", r"\1 ", t)  # "2/4/4.400$" is a floor and 400 $
    for m in _PRICE_LABEL.finditer(t):
        part = re.split(r"\n\s*\n", t[m.end():m.end() + 70])[0]
        found = money(part, low, usd_low)
        if found:
            return found[0]
        bare = re.match(r"[^\w\n]{0,8}(\d{3,4}|1[.,]\d)\b(?![ .,]?\d)", part)
        if bare:  # "Narxi: 900" or "Цена 600"
            v = float(bare[1].replace(",", "."))
            if v < 3:
                return round(v * 1e6), "UZS"
            if share and 400 <= v <= 1900:
                return round(v * 1000), "UZS"
            if not share and 150 <= v <= 5000:
                return round(v), "USD"
    found = money(t, low, usd_low)
    if not found:
        return None
    return min(found, key=lambda x: x[0] * (12_000 if x[1] == "USD" else 1)) if share else found[0]


DROP = re.compile(r"narh\w* tush\w*([^\n➡→>]{1,40})(?:➡|→|-?>)\W{0,3}([^\n(]{1,40})")


def dropped(t: str, daily: bool):
    """"NARX TUSHDI: 450$ ➡ 400$" -> (new price, old price), else None."""
    m = DROP.search(t)
    low = (50_000, 8) if daily else (300_000, 40)
    old, new = (money(x, *low) for x in m.groups()) if m else ([], [])
    return (new[0], old[0]) if old and new and old[0][1] == new[0][1] and old[0][0] * 0.6 <= new[0][0] < old[0][0] else None


def rooms(t: str):
    for rx in (r"(?:h[oa]na|k[oa]mnat)\w*(?: s[oa]ni)?\w*[ :.\-–—👉\"]*([1-9])(?!\d|[ ]?(?:kishi|ta ki+z|-?etaj|kavat))", r"(?<![\d/*])([1-9]) ?(?:-|–)?(?:ta|h|ti|yo?h|uh|ya|ta)?\.? ?-? ?(?:al[oa]hida )?(?:h[oa]na|k[oa]mn|\bkomn|hon)", r"(?<![\d/*.])([1-9]) ?(?:\* ?[1-9])? ?[/*] ?\d{1,2} ?[/*] ?\d{1,2}(?!\d)"):
        m = re.search(rx, t)
        if m:
            return int(m[1])
    m = re.search(r"\b(bir|ikki|uch|t[ou]rt|besh) ?h[oa]na", t)
    if m:
        return _WORDNUM[m[1]]
    return 1 if re.search(r"odnushk|[oa]dnokom", t) else 2 if re.search(r"dvushk|dvuhk", t) else 3 if re.search(r"treshk|tryoshk|trehk", t) else None


_PERSON = r"(?:ki+z|bol+a|yigit|ogil|ugil|kishi|[oa]dam|chelovek|devush|par[ne]|joy|talaba|student|ayol|sherik|mest)"


def free_places(t: str):
    m = re.search(r"nechi kishi kerak[ :]*(\d{1,2})", t)
    if not m:  # "2 taga joy bor", "3 ta qiz kerak": free places, better than "6 kishi turadi"
        m = re.search(r"(?<![\d./*])(\d)(?: ?[-,/] ?(\d))? ?-?(?:ta|nafar|nta)?(?:ga)? ?(?:\w+ ){0,2}?(?:joy|kerak|kere|kk|[oa]linadi|[oa]lamiz|et?ishmay)", t)
    if not m:
        m = re.search(r"(?<![\d./*])(\d{1,2})(?: ?[-,/] ?(\d))? ?-?(?:ta|nafar|nta|tagacha|kishilik)? ?(?:b[ou]sh |talaba |student )?" + _PERSON, t)
    if not m:
        m = re.search(r"\b" + _PERSON + r"\w{0,6} (\d)(?: ?[-,/] ?(\d))? ?(?:ta|kishi|nafar)", t)
    if not m:
        return None
    n = max(int(x) for x in m.groups() if x)
    return n if 1 <= n <= 12 else None


def who(t: str):
    """Set of 'girls' / 'boys' / 'family' the post names; empty = it does not say."""
    line = re.search(r"(?:kimlar ?(?:uchun|ga)|kim ?uchun|kimga|dlya kogo)\W{0,4}([^\n]{3,80})", t)
    body = line[1] if line and any(rx.search(line[1]) for rx in (GIRLS, BOYS, FAMILY, ANYONE)) else t
    body = re.sub(r"kim bilan:[^\n]*", " ", body)
    body = re.sub(r"\bki+z ?b[oa]l+a", "kiz", body)            # "qiz bola" is a girl, not a boy
    body = re.sub(r"b[oa]l+a(li|s[ie]z)\b|yosh b[oa]la\w*|[oa]ila (bilan|bn)", " ", body)
    if ANYONE.search(body):
        return {"girls", "boys", "family"}
    out = set()
    if GIRLS.search(body) and not NOT_GIRLS.search(body):
        out.add("girls")
    if BOYS.search(body) and not NOT_BOYS.search(body):
        out.add("boys")
    if FAMILY.search(body) and not NOT_FAMILY.search(body):
        out.add("family")
    return out


def one_person(uzs, names, n):
    """A price too low for a whole flat: "4 rooms, for girls, 150 $" is what each girl pays."""
    if names and "family" not in names:
        return uzs < 2_600_000 or uzs < 3_900_000 and (n or 1) >= 3
    return names != {"family"} and uzs < 2_600_000 and (n or 1) >= 3


def split(text: str):
    """One post can hold many flats: cut on lines without letters or digits, numbered keys, or blocks that each have a phone."""
    blocks, cur = [], []
    for line in text.split("\n"):
        s = line.strip()
        if len(s) >= 5 and not re.search(r"[^\W_]", s):
            blocks.append(cur)
            cur = []
        elif re.fullmatch(r"📍 ?#\w+", s):  # district heading inside a digest
            blocks.append(cur)
            cur = []
        elif re.match(r"\d{1,3}[.)] ?\W*(№|#)", s):  # "12. 🔑 №2390 · #Yunusobod": next flat of a digest
            blocks.append(cur)
            cur = [line]
        else:
            cur.append(line)
    blocks.append(cur)
    parts = ["\n".join(b).strip() for b in blocks]
    good = [p for p in parts if len(p) > 35 and money(PHONE.sub(" ", norm(p))) and HOME.search(norm(p))]
    if len(good) > 1:
        return good
    paras = [p.strip() for p in re.split(r"\n\s*\n", text)]
    full = [p for p in paras if len(p) > 50 and phones(p) and money(PHONE.sub(" ", norm(p))) and HOME.search(norm(p))]
    return full if len(full) > 1 else [text]


def parse(text: str):
    """dict for a rental offer in or around Tashkent, or None when the post is something else."""
    text = re.split(r"\n[^\w\n]*(?:Xavfsizlik eslatmasi|Важно:|Подать · Жалоба|(?:Энди ҳар бир|Endi har bir) )", clean(text))[0].strip()
    if not 25 <= len(text) <= 4000:
        return None
    t = norm(text)
    if NOT_HOME.search(t) or CLOSED.search(t) or not HOME.search(t):
        return None
    if SALE.search(t) and not re.search(r"ijaraga beri|arenda|sda[yeo]|oyiga", t):
        return None
    if re.search(r"(?<!\d)[1-9]\d{1,2}[ .,]?[05]00 ?(?:\$|dol|y\.? ?e\b)", t):  # 63 000 $ is a sale, whatever it says
        return None
    if SEEK.search(t) and not OFFER.search(re.sub(r"narhi[^\n]*", "", t)):
        return None
    if re.search(r"izlayapman|kvartira_kerak|kidirilmokda|talablar:", t):
        return None
    districts, points = places.find(t)
    if places.OTHER_CITIES.search(t) and not places.names_district(t):
        return None
    if not districts and not points:
        return None

    if sum(rx.search(t) is not None for rx in places._D.values()) >= 4 and not HOSTEL.search(t):  # "we have flats everywhere" advert
        return None
    daily = bool(DAILY.search(re.sub(r"kunlik(ka|iga)? h?am", " ", t))) and not MONTHLY.search(t)
    share = bool(SHARE.search(t))
    drop = dropped(t, daily)
    p = drop[0] if drop else price(t, share, daily)
    uzs = p and (p[0] * 12_000 if p[1] == "USD" else p[0])
    if not p and not RENT.search(t) and not OFFER.search(t):
        return None
    if uzs and uzs > 60_000_000:
        return None
    if HOSTEL.search(t) or DORM.search(t) and not re.search(r"kvart|\bkv\b|h[oa]nali", t):
        kind = "hostel"
    elif daily:
        kind = "daily"
    elif uzs and (uzs < 1_800_000 or uzs < 4_200_000 and (re.search(r"sherik|podsel", t) or uzs < 3_000_000 and ONE_ROOM.search(t))):
        kind = "share"
    elif uzs and one_person(uzs, who(t), rooms(t)) or (uzs or 0) < 6_000_000 and ROOM_LET.search(t):
        kind = "share"
    elif uzs and uzs >= 2_600_000:
        kind = "whole"
    else:
        kind = "share" if share else "whole"
    if not p and not phones(text) and not USER.search(text) and len(text) < 70:
        return None
    fee = FEE.search(t)
    nb = bool(NO_BROKER.search(t))
    flags = {
        "nobroker": nb, "broker": bool(BROKER.search(NO_BROKER.sub(" ", t))) and not nb,
        "fee": int(fee[1] or fee[2]) if fee and not nb and 10 <= int(fee[1] or fee[2]) <= 100 else None,
        "nohost": bool(NO_HOST.search(t)), "host": bool(HOST.search(t)) and not NO_HOST.search(t),
        "utilities": True if UTIL_IN.search(t) else False if UTIL_OUT.search(t) else None,
        "washer": bool(WASHER.search(t)), "wifi": bool(WIFI.search(t)), "aircon": bool(AIRCON.search(t)), "deposit": bool(DEPOSIT.search(t)),
    }
    w = who(t)
    ad = {
        "kind": kind, "who": sorted(w), "price": p[0] if p else None, "cur": p[1] if p else None, "rooms": rooms(t),
        "need": free_places(t), "districts": districts, "points": points, "flags": flags, "phones": phones(text)[:3],
        "users": [u for u in USER.findall(text) if not u.lower().endswith("bot")][:2], "text": text,
    }
    if drop:
        ad["was"] = drop[1][0]
    return {**ad, "same": same(ad, t)}


VERSION = 5  # raise after changing the rules: stored ads are then read again at start


_FLOOR = re.compile(r"\b(\d) ?[/*] ?(\d{1,2}) ?[/*] ?(\d{1,2})\b")
_QUARTER = re.compile(r"\b(\d{1,2}) ?-? ?(?:chi )?(?:kv|mavz|dah[ai])")
_CONTACT = re.compile(r"https?://\S+|\bt\.me/\S+|@\w+|№ ?\d+|#\w?\d+|\b(?:kod|id) ?:? ?\d+|\btel\w*|\bmakler\w*( ?\d+ ?%?)?")


def story(t: str):
    """The words about the flat itself, without contacts, links and ad numbers."""
    return _CONTACT.sub(" ", PHONE.sub(" ", t))


def same(ad: dict, t: str):
    """Ads that share one of these keys are most likely the same flat posted by different people."""
    if not ad["price"]:
        return []
    start, text = f"{ad['kind']}|{ad['price']}{ad['cur']}|{ad['rooms']}|", re.sub(r"[\W_]+", "", story(t))
    out = [start + hashlib.sha1(text[:120].encode()).hexdigest()[:16]] if len(text) >= 40 else []
    floor, quarter = _FLOOR.search(t), _QUARTER.search(t)
    if floor and ad["kind"] == "whole" and ad["districts"]:
        here = "/".join(floor.groups()) + "|" + ",".join(sorted(ad["districts"]))
        if ad["points"] or quarter:
            out.append(f"{start}{here}|{','.join(sorted(ad['points']))}|{quarter[1] if quarter else ''}")
        if len(text) >= 40:
            out.append(f"{start}{here}|{text[:40]}")
    return out


def alike(a: str, b: str):
    """0..1: how much of two posts is the same, prices and contacts aside."""
    a, b = ({w for w in re.findall(r"\w+", re.sub(r"\$ ?\d+|\d+ ?\$|\b\d{3,}\b", " ", story(norm(x)))) if w not in ("mln", "ming", "som", "sum")} for x in (a, b))
    return len(a & b) / len(a | b) if min(len(a), len(b)) >= 5 else 0


def keys(ad: dict):
    """(exact key, near key): the same ad posted again must land on the same row."""
    t = norm(ad["text"])
    code = re.search(r"#s(\d{4,6})\b", t)
    exact = "s" + code[1] if code else hashlib.sha1(re.sub(r"[\W_]+", "", t)[:160].encode()).hexdigest()
    near = None
    floor, quarter = _FLOOR.search(t), _QUARTER.search(t)
    if ad["phones"] and ad["price"]:
        near = "|".join([ad["phones"][0], ad["kind"], str(ad["price"]), str(ad["rooms"]), "".join(floor.groups()) if floor else "", quarter[1] if quarter else "", ",".join(sorted(ad["districts"])), ",".join(sorted(ad["points"])), ",".join(ad["who"])])
    return exact, near
