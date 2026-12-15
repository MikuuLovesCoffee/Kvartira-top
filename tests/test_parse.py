"""Made-up ads that copy the way people really write them (no real phone numbers)."""
import time

import pytest

from kvr.normalize import norm
from kvr.parse import CLOSED, keys, parse, split

ADS = [
    ("2 ta qizlarga kvartira bor, Sergeli, qizlar bn sheriklikka, bezxazayka, 3 xonali. Narxi 1.1 mlndan, komunal to'lovlari ichida",
     dict(kind="share", who=["girls"], price=1_100_000, cur="UZS", rooms=3, need=2, districts=["sergeli"]), dict(nohost=True, utilities=True)),
    ("📍 Manzil: Yunusobod tumani\nKimlar uchun: bollarga\nKim bilan: Oila bilan\nNarxi: 900000\nUmumiy necha kishi turadi: 6\nNechi kishi kerak: 4\nXonalar soni: 2\nYaqin Metro: Yunusobod",
     dict(kind="share", who=["boys"], price=900_000, rooms=2, need=4), dict(host=True)),
    ("Чиланзар 1 квартал сдаётся 2-комнатная квартира для семьи. Цена: 700$ Депозит: 300$ Комиссия риэлтора: 50% +998 90 000 00 01",
     dict(kind="whole", who=["family"], price=700, cur="USD", rooms=2, phones=["900000001"]), dict(deposit=True, fee=50, broker=True)),
    ("Чилонзор 23 квартал 1/2/4 ОИЛАГА КИЗЛАРГА БОЛЛАРГА 400$ маклер 50%", dict(kind="whole", who=["boys", "family", "girls"], price=400, rooms=1), {}),
    ("Yunusobod 10 kvartal, xona 3, max 6 bola turadi, 2 taga joy bor, kamunalka ichida, narxi 900", dict(kind="share", who=["boys"], price=900_000, need=2), dict(utilities=True)),
    ("Mirzo Ulug'bek tumani, Hamid Olimjon metro yonida qizlarga 4 xona kvartira. Narxi: 150$ spalne, zal 125$", dict(kind="share", price=150), {}),
    ("Sergeli tumani 1 xonali kvartira ijaraga, zal/yotoqxona va oshxona, narxi 450$", dict(kind="whole", price=450), {}),
    ("Novza metro yaqinida kunlik kvartira, sutkasiga 250 ming, 2 xonali", dict(kind="daily", price=250_000, rooms=2, points=["novza"]), {}),
    ("Qiz bolalarga sheriklikka joy bor Chorsu metro 850 ming", dict(kind="share", who=["girls"], price=850_000, points=["chorsu"], districts=["shayxontohur"]), {}),
    ("Аренда 3-комнатная квартира Мирабадский район метро Ойбек Цена: 900 у.е. По всем вопросам пишите", dict(kind="whole", who=[], price=900, cur="USD", points=["oybek"]), {}),
    ("Chilonzor 9, qizlarga sheriklikka kvartira, maklersiz. 1 000 000 som!", dict(kind="share", price=1_000_000), dict(nobroker=True)),
    ("Yunusobod 11 kvartal qizlarga sheriklikka kvartira bor, narxi 100$, kunlik ham bor", dict(kind="share", price=100), {}),
    ("Sheriklikka 1 ta qiz kerak, Olmazor tumani, Beruniy metro, narxi 1 mln 200 ming", dict(kind="share", price=1_200_000, need=1), {}),
    ("3 комн. · Мирабад · 1 300 у.е. сдаётся квартира, этаж 2/4", dict(kind="whole", price=1300, cur="USD"), {}),
    ("Yunusobod 4 kvartal 3 xonali kvartira ijaraga\nNarxi: $1 200 / oy", dict(kind="whole", price=1200), {}),
    ("Chilonzor 19 kvartal 4 xonali kvartira 2 350$ ijaraga", dict(price=2350), {}),
    ("Yakkasaroy tumani 4 xonali kvartira ijaraga, qizlarga, narxi 150$", dict(kind="share", price=150, rooms=4), {}),
    ("Bektemir tumani 3 xonali hovli, 1 ta alohida xona ijaraga beriladi, oilaga, narxi 2 000 000 so'm", dict(kind="share", price=2_000_000), {}),
    ("Сдам комнату в 2 комн квартире, Юнусабад 13, 250$", dict(kind="share", price=250), {}),
    ("Sergeli tumani 1 xonali kvartira oilaga ijaraga beriladi narxi 200$", dict(kind="whole", price=200, rooms=1), {}),
    ("Shayxontohur tumani 3 xonali kvartira faqat oilaga ijaraga 220$", dict(kind="whole", price=220), {}),
]

NOT_ADS = [
    "Chilonzordan 2 xonali kvartira kerak oilaga 400$ gacha",
    "#IZLAYAPMAN kvartira kerak Chilonzor maksimal budjet 300 USD",
    "Kvartira sotiladi Chilonzor 3/4/9 narxi 65000$",
    "Чилонзор 6 квартал 1/3/4 евро мебел Нархи 63000 доллар квартира",
    "СДАЁТСЯ ОФИС В АРЕНДУ Чиланзар 65 м² 800$",
    "E'lon yopilgan. Kvartira ijaraga beriladi. Chilonzor 900 ming qizlarga",
    "Фаргона Шахар 2 хона 350$ ижарага берилади квартира",
    "Ishchilar kerak 20 yoshdan yuqori qizlar uchun Chilonzor 5 mln",
    "Salom",
    "ARENDA Chilonzorda 400$ dan, Yakkasaroyda 450$, Mirobodda 450$, Sergelida 350$, Yunusobodda 400$ kvartira bor",
]


@pytest.mark.parametrize("text,want,flags", ADS)
def test_ads(text, want, flags):
    ad = parse(text)
    assert ad, text
    assert {k: ad[k] for k in want} == want
    assert {k: ad["flags"][k] for k in flags} == flags


@pytest.mark.parametrize("text", NOT_ADS)
def test_not_ads(text):
    assert parse(text) is None


def test_spellings_are_one():
    assert norm("Чилонзор") == norm("Chilonzor") and norm("қизларга") == norm("qizlarga") == "kizlarga"


def test_closed_posts():
    assert CLOSED.search(norm("🔴 IJARAGA BERILDI (TOPSHIRILDI)")) and not CLOSED.search(norm("ijaraga beriladi"))


def test_same_ad_posted_again_has_the_same_key():
    a, b = (parse(f"{x}\nManzil: Yunusobod tumani\nqizlarga sheriklikka joy bor narxi 1 mln") for x in ("#S5361 to'liq", "Kvartira #S5361"))
    assert keys(a)[0] == keys(b)[0] == "s5361"


def test_list_post_is_cut_into_flats():
    one = "Chilonzor 2 xonali kvartira oilaga 400$ hamma sharoiti bor, metroga yaqin +998900000001"
    assert len(split(f"{one}\n➖➖➖➖➖➖➖\n{one.replace('400', '500')}")) == 2


def test_long_divider_lines_are_fast():
    start = time.time()
    parse("Chilonzor kvartira " + "— " * 1500 + "1 " * 400)
    assert time.time() - start < 1


def test_numbered_digest_is_cut():
    text = "ENG SO'NGGI E'LONLAR\n1. 🔑 №2390 · #Yunusobod (Chinobod)\n🚪 3/1/4 · 💰 500 $ · 👥 Oila, Qizlar\n2. 🔑 №2391 · #Chilonzor (Farhod)\n🚪 2/1/4 · 💰 400 $ · 👥 Oila"
    ads = [parse(p) for p in split(text)]
    assert [(a["districts"], a["price"], a["rooms"]) for a in ads if a] == [(["yunusobod"], 500, 3), (["chilonzor"], 400, 2)]
