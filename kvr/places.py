"""Tashkent places: districts, metro stations, landmarks and universities.

Station and university positions come from OpenStreetMap. Landmark positions are approximate (a few hundred metres).
Patterns are matched against normalize.norm() text (q->k, x->h, w->sh, no apostrophes).
"""
import math
import re

DISTRICTS = {  # key: (uz, ru, pattern)
    "chilonzor": ("Chilonzor", "Чиланзар", r"ch[ie]l[oa]n[zs][oa]r"),
    "yunusobod": ("Yunusobod", "Юнусабад", r"\b[yi]?u?nu[sz][oa]b[oa]d"),
    "ulugbek": ("Mirzo Ulug'bek", "Мирзо-Улугбек", r"ulug ?bek(?! metr)|\bttz\b|\bm\.? ?u(lugbek)? (tuman|rayon)"),
    "yakkasaroy": ("Yakkasaroy", "Яккасарай", r"yakk?a ?sar[oa]"),
    "mirobod": ("Mirobod", "Мирабад", r"mir[oa]b[oa]d"),
    "shayxontohur": ("Shayxontohur", "Шайхантахур", r"sha?[yi]?ho?a?nt[oa]?h?[ou]?[hv][ou]r|shayhont"),
    "olmazor": ("Olmazor", "Алмазар", r"[oa]lmaz[oa]r(?! ?(metro|city|siti))"),
    "uchtepa": ("Uchtepa", "Учтепа", r"uch ?tep"),
    "yashnobod": ("Yashnobod", "Яшнабад", r"yashn[oa]b[oa]d|hamza tuman|hamzinsk"),
    "sergeli": ("Sergeli", "Сергели", r"serg[ei]l[iy]"),
    "yangihayot": ("Yangihayot", "Янгихаёт", r"yangi ?ha[yi]?[oy]+[oa]?t|yangi ?darh[oa]n|sputnik"),
    "bektemir": ("Bektemir", "Бектемир", r"b[ei]kt[ei]mir"),
    "atrof": ("Toshkent atrofi", "Пригород", r"kibray|zangi ?[oa]ta|keles\b|nazarbek|eshang?uz|yangi ?b[oa]zor|chirchik|nurafsh[oa]n"),
}

# key: (uz, ru, lat, lon, district, pattern)
METRO = {
    "olmazor_m": ("Olmazor", "Алмазар", 41.2567, 69.1961, "chilonzor", r"[oa]lmaz[oa]r metr|metr\w*:? ?\w* ?[oa]lmaz[oa]r\b|sobir rahim"),
    "chilonzor_m": ("Chilonzor", "Чиланзар", 41.2744, 69.2050, "chilonzor", r"ch[ie]l[oa]nz[oa]r metr|metr\w* ch[ie]l[oa]nz[oa]r|yakin metro:? ch[ie]l[oa]nz"),
    "ulugbek_m": ("Mirzo Ulug'bek", "Мирзо Улугбек", 41.2820, 69.2126, "chilonzor", r"ulug ?bek metr|metr\w*:? (mirzo )?ulug ?bek"),
    "novza": ("Novza", "Новза", 41.2919, 69.2236, "chilonzor", r"\bn[oa]v?za|hamza metr|metr\w* hamza"),
    "milliy_bog": ("Milliy bog'", "Миллий бог", 41.3034, 69.2357, "chilonzor", r"mill?i?y? ?bo[gk]"),
    "xalqlar": ("Xalqlar do'stligi", "Дружба народов", 41.3119, 69.2431, "shayxontohur", r"hal[kq]?lar d[ou]s|drujb\w* narod|bunyodkor metr"),
    "paxtakor": ("Paxtakor", "Пахтакор", 41.3178, 69.2551, "shayxontohur", r"pahta ?k[oa]r"),
    "navoiy": ("Alisher Navoiy", "Алишер Навои", 41.3189, 69.2543, "shayxontohur", r"alisher nav|nav[oa]iy? (metr|kocha|shoh|prosp|ulits)"),
    "mustaqillik": ("Mustaqillik maydoni", "Мустакиллик майдони", 41.3149, 69.2711, "yunusobod", r"mustakill?ik"),
    "amir_temur": ("Amir Temur xiyoboni", "Сквер Амира Темура", 41.3127, 69.2833, "yunusobod", r"amir[a]? ?t[ei]mur|\bskver"),
    "hamid_olimjon": ("Hamid Olimjon", "Хамид Олимжон", 41.3182, 69.2957, "ulugbek", r"hamid\w? ?[oa]lim"),
    "pushkin": ("Pushkin", "Пушкин", 41.3219, 69.3111, "ulugbek", r"pushkin"),
    "buyuk_ipak": ("Buyuk Ipak Yo'li", "Буюк ипак йули", 41.3261, 69.3286, "ulugbek", r"bu?yuk ?ipak|ipak yol|\bgorki|gorkog"),
    "tinchlik": ("Tinchlik", "Тинчлик", 41.3323, 69.2191, "olmazor", r"tinchlik"),
    "beruniy": ("Beruniy", "Беруни", 41.3446, 69.2062, "olmazor", r"b[ei]r[ui]ni"),
    "chorsu": ("Chorsu", "Чорсу", 41.3259, 69.2368, "shayxontohur", r"ch[oa]rs[ui]"),
    "gafur_gulom": ("G'afur G'ulom", "Гафур Гулям", 41.3279, 69.2458, "shayxontohur", r"g[oa]f+ur|\bg\.? ?gul[oy]"),
    "uzbekiston": ("O'zbekiston", "Узбекистан", 41.3119, 69.2534, "shayxontohur", r"[ou]zbek[ie]st[oa]n metr|metr\w*:? ?[ou]zbek[ie]st[oa]n"),
    "kosmonavtlar": ("Kosmonavtlar", "Космонавтов", 41.3052, 69.2647, "yakkasaroy", r"k[oa]sm[oa]na[vf]t"),
    "oybek": ("Oybek", "Айбек", 41.2980, 69.2741, "mirobod", r"\b[oa]ybek"),
    "ming_orik": ("Ming O'rik", "Минг урик", 41.2997, 69.2744, "mirobod", r"ming ?[ou]ri[kg]"),
    "toshkent_m": ("Toshkent (vokzal)", "Ташкент (вокзал)", 41.2933, 69.2877, "mirobod", r"t[oa]shkent metr|metr\w*:? ?t[oa]shkent|(?<!yujniy )(?<!janubiy )vo[kg]zal"),
    "mashinasozlar": ("Mashinasozlar", "Машинасозлар", 41.2990, 69.3051, "yashnobod", r"mashinas[oa]z|tash ?selmash"),
    "dostlik": ("Do'stlik", "Дустлик", 41.2936, 69.3222, "yashnobod", r"(?<!halklar )(?<!halqlar )\bd[ou]stlik|te[hk]nopark"),
    "yunusobod_m": ("Yunusobod", "Юнусабад", 41.3668, 69.2923, "yunusobod", r"yunus[oa]b[oa]d metr|metr\w*:? ?yunus[oa]b[oa]d"),
    "turkiston": ("Turkiston", "Туркистан", 41.3775, 69.2960, "yunusobod", r"turk[ie]st[oa]n"),
    "shahriston": ("Shahriston", "Шахристан", 41.3531, 69.2881, "yunusobod", r"shahrist[oa]n"),
    "bodomzor": ("Bodomzor", "Бадамзар", 41.3372, 69.2846, "yunusobod", r"b[oa]d[oa]mz[oa]r"),
    "minor": ("Minor", "Минор", 41.3269, 69.2834, "yunusobod", r"\bmin[oa]r\b"),
    "qodiriy": ("Abdulla Qodiriy", "Абдулла Кадыри", 41.3202, 69.2818, "yunusobod", r"abdull?a k[oa]d[iy]r|k[oa]d[iy]ri?y? metr"),
    "yunus_rajabiy": ("Yunus Rajabiy", "Юнус Раджаби", 41.3139, 69.2835, "yunusobod", r"yunus ra[jd]"),
    "olmos": ("Olmos", "Олмос", 41.2817, 69.3603, "yashnobod", r"\b[oa]lm[oa]s\b"),
    "tuzel": ("Tuzel", "Тузель", 41.2920, 69.3562, "yashnobod", r"\btuzel"),
    "yashnobod_m": ("Yashnobod", "Яшнабад", 41.2976, 69.3498, "yashnobod", r"yashn[oa]b[oa]d metr|metr\w*:? ?yashn[oa]b"),
    "rohat": ("Rohat", "Рохат", 41.2653, 69.3648, "yashnobod", r"\br[oa]hat\b"),
    "yangiobod": ("Yangiobod", "Янгиабад", 41.2565, 69.3587, "yashnobod", r"yangi[oa]b[oa]d"),
    "quyliq": ("Qo'yliq", "Куйлюк", 41.2375, 69.3270, "bektemir", r"k[ou]y ?l[iyu]+k"),
    "matonat": ("Matonat", "Матонат", 41.2445, 69.3083, "mirobod", r"mat[oa]nat"),
    "qiyot": ("Qiyot", "Киёт", 41.2445, 69.2997, "mirobod", r"\bki[yo]+t\b"),
    "tolariq": ("Tolariq", "Таларык", 41.2445, 69.2850, "sergeli", r"t[oa]l ?ari[kg]"),
    "xonobod": ("Xonobod", "Ханабад", 41.2300, 69.2704, "sergeli", r"\bh[oa]n[oa]b[oa]d"),
    "quruvchilar": ("Quruvchilar", "Курувчилар", 41.2216, 69.2605, "sergeli", r"kuruvchi|stroitel metr"),
    "turon": ("Turon", "Турон", 41.2107, 69.2342, "sergeli", r"\btur[oa]n (metr|bek|tj)|metr\w*:? ?tur[oa]n\b"),
    "qipchoq": ("Qipchoq", "Кипчак", 41.2054, 69.2214, "yangihayot", r"kipch[oa]k"),
    "chinor": ("Chinor", "Чинор", 41.2067, 69.2190, "yangihayot", r"\bchin[oa]r\b"),
    "yangihayot_m": ("Yangihayot", "Янгихаёт", 41.2135, 69.2140, "yangihayot", r"yangi ?hayot metr|metr\w*:? ?yangi ?hay"),
    "ozgarish": ("O'zgarish", "Узгариш", 41.2273, 69.2040, "yangihayot", r"[ou]z ?garish"),
    "choshtepa": ("Choshtepa", "Чаштепа", 41.2382, 69.1960, "yangihayot", r"ch[oa]sh ?tep"),
}

LANDMARKS = {
    "oloy": ("Oloy bozori", "Алайский базар", 41.3188, 69.2851, "yunusobod", r"\b[oa]loy\b|alaysk"),
    "darxon": ("Darxon", "Дархан", 41.3307, 69.3056, "ulugbek", r"(?<!yangi )(?<!yangi)\bdarh[oa]n"),
    "beshyogoch": ("Beshyog'och", "Бешагач", 41.3039, 69.2488, "yakkasaroy", r"besh ?[yi]?[oa]+g"),
    "xadra": ("Xadra", "Хадра", 41.3238, 69.2444, "shayxontohur", r"\bhadi?ra"),
    "labzak": ("Labzak", "Лабзак", 41.3272, 69.2597, "shayxontohur", r"labza[kg]"),
    "sebzor": ("Sebzor", "Себзар", 41.3348, 69.2494, "olmazor", r"s[ei]bz[oa]r"),
    "orda": ("O'rda", "Урда", 41.3224, 69.2605, "shayxontohur", r"\b(eski )?[ou]rda\b"),
    "samarqand_darvoza": ("Samarqand Darvoza", "Самарканд Дарвоза", 41.3163, 69.2311, "shayxontohur", r"samark?[ao]?nd darv"),
    "tashkent_city": ("Tashkent City", "Ташкент Сити", 41.3154, 69.2482, "shayxontohur", r"t[ao]sh?kent[ .]?(city|siti)"),
    "parkent": ("Parkent bozori", "Паркентский", 41.3146, 69.3229, "ulugbek", r"parkent"),
    "qushbegi": ("Qushbegi", "Кушбеги", 41.2678, 69.2457, "yakkasaroy", r"kushb[ei]g"),
    "bobur": ("Bobur", "Бабура", 41.2850, 69.2560, "yakkasaroy", r"\bb[oa]bur"),
    "rustaveli": ("Shota Rustaveli", "Шота Руставели", 41.2933, 69.2638, "yakkasaroy", r"rustavel"),
    "muqimiy": ("Muqimiy", "Мукими", 41.2850, 69.2350, "yakkasaroy", r"muk[iy]mi"),
    "aviasozlar": ("Aviasozlar", "Авиасозлар", 41.2951, 69.3355, "yashnobod", r"avias[oa]z|lisunov"),
    "kadisheva": ("Kadisheva", "Кадышева", 41.3000, 69.3650, "yashnobod", r"kad[ie]shev"),
    "aviagorodok": ("Aviagorodok", "Авиагородок", 41.2699, 69.2762, "mirobod", r"avi[ao]gorod"),
    "algoritm": ("Algoritm", "Алгоритм", 41.2960, 69.1720, "uchtepa", r"alg[oa]r[ie]t"),
    "farhod": ("Farhod bozori", "Фархадский базар", 41.286, 69.1851, "chilonzor", r"farh[oa]d"),
    "qatortol": ("Qatortol", "Катартал", 41.2856, 69.2046, "chilonzor", r"kat[oa]r ?t[oa]l"),
    "ippodrom": ("Ippodrom", "Ипподром", 41.2451, 69.17, "chilonzor", r"ip+[oa]dr"),
    "orikzor": ("O'rikzor", "Урикзор", 41.2780, 69.1590, "uchtepa", r"\b[ou]rikz[oa]r"),
    "vatan": ("Vatan", "Ватан", 41.2930, 69.1500, "uchtepa", r"\bvatan"),
    "qoraqamish": ("Qoraqamish", "Каракамыш", 41.3586, 69.215, "olmazor", r"k[oa]r[oa] ?kami"),
    "chimboy": ("Chimboy", "Чимбай", 41.3560, 69.2250, "olmazor", r"chimb[oa]y"),
    "beltepa": ("Beltepa", "Бельтепа", 41.3417, 69.1713, "shayxontohur", r"belt[ei]p"),
    "qoratosh": ("Qoratosh", "Караташ", 41.3140, 69.2350, "shayxontohur", r"k[oa]r[oa]t[oa]sh"),
    "kokcha": ("Ko'kcha", "Кукча", 41.3302, 69.2069, "shayxontohur", r"\bk[ou]kcha"),
    "ttz_l": ("TTZ", "ТТЗ", 41.3527, 69.387, "ulugbek", r"\bttz\b"),
    "universam": ("Universam", "Универсам", 41.3390, 69.3350, "ulugbek", r"universam"),
    "feruza": ("Feruza", "Феруза", 41.3556, 69.3639, "ulugbek", r"\bferuza m|\bferuza\b(?= \d| mas| dah)"),
    "yalangoch": ("Yalang'och", "Ялангач", 41.3501, 69.3425, "ulugbek", r"yalang"),
    "askiya": ("Askiya", "Аския", 41.2833, 69.2506, "yakkasaroy", r"\baskiya"),
    "gospital": ("Mirobod bozori", "Госпитальный", 41.2911, 69.2750, "mirobod", r"g[oa]spital|mir[oa]b[oa]d b[oa]z"),
    "janubiy": ("Janubiy vokzal", "Южный вокзал", 41.2593, 69.2262, "yakkasaroy", r"janubiy vo|yujniy vo"),
    "risoviy": ("Risoviy (Farg'ona bozori)", "Рисовый", 41.2733, 69.3109, "mirobod", r"ris[oa]vi"),
    "qorasuv": ("Qorasuv", "Карасу", 41.3266, 69.3587, "ulugbek", r"k[oa]r[oa] ?suv?\b"),
    "salar": ("Salar", "Салар", 41.3060, 69.3000, "mirobod", r"\bsal[oa]r\b"),
}

UNIS = {  # key: (uz, ru, lat, lon, pattern)
    "milliy_uni": ("Milliy universitet (O'zMU)", "НУУз", 41.3499, 69.2025, r"mill?iy univer|[ou]zmu\b|nuuz|vuzgorod|talabalar shahar"),
    "tdtu": ("Texnika universiteti (ToshDTU)", "ТашГТУ (Политех)", 41.3533, 69.2054, r"t[oa]sh ?dtu|p[oa]litehnik|tehnika univ|tashgtu"),
    "turin": ("Turin universiteti", "Туринский политех", 41.3517, 69.2220, r"\bturin"),
    "tma": ("Tibbiyot akademiyasi (TMA)", "Медакадемия (ТМА)", 41.3582, 69.1765, r"t[oa]shmi\b|\btma\b|tibbiyot akad|med\w* akad"),
    "pediatriya": ("Pediatriya instituti", "Педиатрический", 41.3546, 69.3318, r"pediatr|tashpmi"),
    "stomatologiya": ("Stomatologiya instituti", "Стоматологический", 41.3092, 69.2988, r"st[oa]m[oa]t[oa]l[oa]giya inst"),
    "tatu": ("TATU (axborot texnologiyalari)", "ТУИТ", 41.3409, 69.2884, r"\btatu\b|\btuit\b|ahborot teh"),
    "tdiu": ("Iqtisodiyot universiteti (Narxoz)", "Экономический (Нархоз)", 41.3108, 69.2494, r"narhoz|\btdiu\b|ikt?isodiyot univ"),
    "ujtu": ("Jahon tillari universiteti", "Мировых языков (ИнЯз)", 41.2870, 69.1928, r"jah[oa]n til|in ?yaz|\b[ou]zdjtu|\b[ou]djtu"),
    "nizomiy": ("Nizomiy pedagogika universiteti", "Педагогический (Низами)", 41.2722, 69.2057, r"niz[oa]miy?|\btdpu\b"),
    "yuridik": ("Yuridik universitet", "Юридический", 41.3117, 69.2779, r"yuridi[kc]|\btsul\b|\btdyu"),
    "transport": ("Transport universiteti", "Транспортный", 41.2773, 69.2828, r"transport univ|temir ?yol inst|tashiit"),
    "tiiame": ("TIIAME (irrigatsiya)", "ТИИИМСХ (Ирригация)", 41.3234, 69.2952, r"irr?igat|tiiame|tik[hx]mm?i"),
    "moliya": ("Moliya instituti", "Финансовый", 41.3244, 69.2841, r"moliya inst|finansov\w* inst"),
    "westminster": ("Vestminster (WIUT)", "Вестминстер", 41.3066, 69.2818, r"[vw]estminster|\bwiut|\bshiut"),
    "inha": ("Inha universiteti", "Инха", 41.3382, 69.3353, r"\binha\b"),
    "webster": ("Webster universiteti", "Вебстер", 41.3199, 69.2616, r"[vw]ebster|shebster"),
    "sharqshunoslik": ("Sharqshunoslik universiteti", "Востоковедения", 41.2985, 69.2746, r"shark?shunos|vostokoved"),
    "kimyo": ("Kimyo-texnologiya instituti", "Химико-технологический", 41.3225, 69.2463, r"kimyo ?-?teh|himiko"),
    "kiut": ("Kimyo universiteti (KIUT)", "Кимё (KIUT)", 41.2579, 69.2209, r"\bkiut\b|kimyo inter|yeoju"),
    "singapur": ("Singapur instituti (MDIS)", "Сингапурский (MDIS)", 41.2694, 69.2035, r"singapur|\bmdis\b"),
    "millat_umidi": ("Millat Umidi", "Миллат Умиди", 41.2962, 69.2293, r"millat umid"),
    "alfraganus": ("Alfraganus universiteti", "Альфраганус", 41.3640, 69.2890, r"alfr?aganus"),
    "pdp": ("PDP universiteti", "PDP", 41.2344, 69.2159, r"\bpdp\b"),
    "islom": ("Islom akademiyasi", "Исламская академия", 41.3235, 69.2581, r"isl[oa]m akad"),
    "agrar": ("Agrar universitet", "Аграрный", 41.3625, 69.3425, r"\bagrar"),
    "arxitektura": ("Arxitektura-qurilish universiteti", "Архитектурный", 41.3605, 69.3054, r"arhitektur"),
    "toqimachilik": ("To'qimachilik instituti", "Текстильный", 41.2836, 69.2470, r"t[ou]kimachi|tekstil"),
}

OTHER_CITIES = re.compile(
    r"farg[oa]na(?! ?(y[ou]l|b[oa]z))|fergan(?!\w* (y[ou]l|shoss))|andij[oa]n|namangan|bu[hk][oa]r[oa] (shahar|gorod|vil)|navoi(y)? (shahar|gorod|vil)|karshi|kashkad|termiz|urgan[cj]h?|h[oa]razm(?!i)|horezm(?!i)|"
    r"guliston|jizz?ah|nukus shahar|k[ou]k[oa]n\b|marg[iu]l[oa]n|samark?[ao]nd(?! ?(darv|kocha|k[ou]ch))")

_D = {k: re.compile(v[2]) for k, v in DISTRICTS.items()}
_P = {k: re.compile(v[-1]) for group in (METRO, LANDMARKS, UNIS) for k, v in group.items()}
POINTS = {**{k: v[2:4] for k, v in METRO.items()}, **{k: v[2:4] for k, v in LANDMARKS.items()}, **{k: v[2:4] for k, v in UNIS.items()}}


def km(a, b) -> float:
    dy = (a[0] - b[0]) * 111.2
    dx = (a[1] - b[1]) * 111.2 * math.cos(math.radians(41.3))
    return math.hypot(dx, dy)


def name(key: str, lang: str) -> str:
    row = DISTRICTS.get(key) or METRO.get(key) or LANDMARKS.get(key) or UNIS.get(key)
    return row[1 if lang == "ru" else 0] if row else key


def names_district(text: str) -> bool:
    return any(rx.search(text) for rx in _D.values())


def find(text: str):
    """(districts, points) named in normalized text. A metro station or landmark also gives its district."""
    points = [k for k, rx in _P.items() if rx.search(text)]
    named = [k for k, rx in _D.items() if rx.search(text)]
    if "ulugbek_m" in points and not re.search(r"ulug ?bek (tuman|rayon)|ttz", text):
        named = [d for d in named if d != "ulugbek"]
    if not named:
        for p in points:
            row = METRO.get(p) or LANDMARKS.get(p)
            if row and row[4] not in named:
                named.append(row[4])
    return named, points


def nearest(point, limit=2.0):
    best = sorted((km(point, v[2:4]), k) for k, v in METRO.items())
    return [(k, d) for d, k in best if d <= limit] or [(best[0][1], best[0][0])]
