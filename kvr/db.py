"""SQLite storage: ads, users, what each user already saw, and complaints about ads."""
import json
import sqlite3
import time

from . import places
from .parse import alike

SCHEMA = """
CREATE TABLE IF NOT EXISTS ads(
  id INTEGER PRIMARY KEY, exact TEXT UNIQUE, near TEXT, kind TEXT, link TEXT, chat TEXT, photo INTEGER,
  first_seen INTEGER, last_seen INTEGER, added INTEGER, copies INTEGER DEFAULT 1, gone INTEGER DEFAULT 0, data TEXT);
CREATE INDEX IF NOT EXISTS ads_near ON ads(near);
CREATE INDEX IF NOT EXISTS ads_last ON ads(last_seen);
CREATE INDEX IF NOT EXISTS ads_link ON ads(link);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, lang TEXT DEFAULT 'uz', step TEXT, msg INTEGER, draft TEXT DEFAULT '{}', query TEXT,
  alerts INTEGER DEFAULT 0, alert_from INTEGER DEFAULT 0, created INTEGER);
CREATE TABLE IF NOT EXISTS seen(user INTEGER, ad INTEGER, PRIMARY KEY(user, ad)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS reports(user INTEGER, ad INTEGER, kind TEXT, at INTEGER, PRIMARY KEY(user, ad, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS activity(user INTEGER, day TEXT, PRIMARY KEY(user, day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS searches(user INTEGER, at INTEGER, query TEXT, found INTEGER);
CREATE INDEX IF NOT EXISTS searches_at ON searches(at);
CREATE TABLE IF NOT EXISTS promos(id INTEGER PRIMARY KEY, msg INTEGER, contact TEXT, who TEXT, until INTEGER, created INTEGER, shows INTEGER DEFAULT 0, taps INTEGER DEFAULT 0, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS candidates(name TEXT PRIMARY KEY COLLATE NOCASE, seen INTEGER DEFAULT 1, checked INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS posted(ad INTEGER PRIMARY KEY, at INTEGER);
CREATE TABLE IF NOT EXISTS drops(id INTEGER PRIMARY KEY AUTOINCREMENT, ad INTEGER, was INTEGER, price INTEGER, at INTEGER, UNIQUE(ad, price));
CREATE TABLE IF NOT EXISTS saved(user INTEGER, ad INTEGER, at INTEGER, info TEXT, state TEXT DEFAULT 'live', PRIMARY KEY(user, ad)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""
KEEP_DAYS = 16
STATS_DAYS = 90
MAX_SAVED = 30
TAKEN_REPORTS = 2  # this many different people must say "taken" before an ad is hidden from everyone


class DB:
    def __init__(self, path):
        self.c = sqlite3.connect(path, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("PRAGMA synchronous=NORMAL")
        self.c.executescript(SCHEMA)
        have = {r["name"] for r in self.c.execute("PRAGMA table_info(users)")}
        for col, kind in (("name", "TEXT"), ("username", "TEXT"), ("source", "TEXT"), ("news", "INTEGER DEFAULT 1"), ("blocked", "INTEGER DEFAULT 0"), ("sort", "TEXT DEFAULT 'cheap'"), ("drop_from", "INTEGER DEFAULT 0")):
            if col not in have:
                self.c.execute(f"ALTER TABLE users ADD COLUMN {col} {kind}")
        self.ads = {}
        for row in self.c.execute("SELECT * FROM ads WHERE gone=0"):
            self._cache(row)

    def _cache(self, row):
        self.ads[row["id"]] = {**json.loads(row["data"]), **{k: row[k] for k in ("id", "link", "chat", "photo", "first_seen", "last_seen", "copies")}}

    # --- ads -------------------------------------------------------------------------------------------------------
    def add_ad(self, ad, exact, near, link, chat, at, photo, alone=False):
        """Insert a new ad or refresh the copy we already have. Returns the id only when the ad is new. alone = the only ad in its post."""
        row = self.c.execute("SELECT * FROM ads WHERE exact=? OR (near IS NOT NULL AND near=?) ORDER BY exact=? DESC LIMIT 1", (exact, near, exact)).fetchone()
        if not row and alone:  # the post was edited
            there = self.c.execute("SELECT * FROM ads WHERE link=? AND gone=0", (link,)).fetchall()
            row = there[0] if len(there) == 1 else None
        row = row or self._other_price(ad, near)
        if row:
            old, edited = json.loads(row["data"]), row["link"] == link
            changed = (old["price"], old["cur"]) != (ad["price"], ad["cur"])
            if edited and row["exact"] == exact and not changed:
                return None
            newer = at > row["last_seen"]
            if edited or newer and changed:
                self._change(row["id"], old, ad, exact, near)
            if not edited:
                self.c.execute(
                    "UPDATE ads SET copies=copies+1, first_seen=min(first_seen,?), last_seen=max(last_seen,?), link=?, chat=?, photo=max(photo,?), gone=CASE WHEN ? THEN 0 ELSE gone END WHERE id=?",
                    (at, at, link if newer else row["link"], chat if newer else row["chat"], photo, newer, row["id"]))
            row = self.c.execute("SELECT * FROM ads WHERE id=?", (row["id"],)).fetchone()
            if not row["gone"]:
                self._cache(row)
            return None
        cur = self.c.execute("INSERT INTO ads(exact,near,kind,link,chat,photo,first_seen,last_seen,added,data) VALUES(?,?,?,?,?,?,?,?,?,?)",
                             (exact, near, ad["kind"], link, chat, int(photo), at, at, int(time.time()), json.dumps(ad, ensure_ascii=False)))
        self._cache(self.c.execute("SELECT * FROM ads WHERE id=?", (cur.lastrowid,)).fetchone())
        return cur.lastrowid

    def _other_price(self, ad, near):
        """The same flat from the same phone, posted again with another price: everything else in the post must match."""
        if not near:
            return None
        mine = near.split("|")
        start = "|".join(mine[:2]) + "|"
        for row in self.c.execute("SELECT * FROM ads WHERE near>=? AND near<? AND gone=0 ORDER BY last_seen DESC", (start, start + "~")).fetchall():
            if row["near"].split("|")[3:] != mine[3:]:
                continue
            old = json.loads(row["data"])
            if old["cur"] == ad["cur"] and 0.6 <= ad["price"] / old["price"] <= 1.6 and alike(old["text"], ad["text"]) >= (0.8 if mine[4] else 0.9):
                return row
        return None

    def _change(self, ad_id, old, ad, exact, near):
        ad = dict(ad)
        if ad["price"] and old["price"] and ad["cur"] == old["cur"]:
            if old["price"] * 0.6 <= ad["price"] <= old["price"] * 0.97:  # a bigger fall is a misread post, not a discount
                ad["was"] = old["price"]
                self.c.execute("INSERT OR IGNORE INTO drops(ad, was, price, at) VALUES(?,?,?,?)", (ad_id, old["price"], ad["price"], int(time.time())))
            elif ad["price"] <= old["price"] and old.get("was"):
                ad.setdefault("was", old["was"])
        self.c.execute("UPDATE ads SET kind=?, near=?, data=? WHERE id=?", (ad["kind"], near, json.dumps(ad, ensure_ascii=False), ad_id))
        self.c.execute("UPDATE OR IGNORE ads SET exact=? WHERE id=?", (exact, ad_id))

    def update_ad(self, ad_id, ad):
        self.c.execute("UPDATE ads SET kind=?, data=? WHERE id=?", (ad["kind"], json.dumps(ad, ensure_ascii=False), ad_id))
        self._cache(self.c.execute("SELECT * FROM ads WHERE id=?", (ad_id,)).fetchone())

    def gone(self, ad_id):
        self.c.execute("UPDATE ads SET gone=1 WHERE id=?", (ad_id,))
        self.ads.pop(ad_id, None)

    def gone_link(self, link):
        for row in self.c.execute("SELECT id FROM ads WHERE link=? AND gone=0", (link,)).fetchall():
            self.gone(row["id"])

    def cleanup(self):
        old = int(time.time()) - KEEP_DAYS * 86400
        ids = [r["id"] for r in self.c.execute("SELECT id FROM ads WHERE last_seen<?", (old,))]
        for i in ids:
            self.ads.pop(i, None)
        self.c.execute("DELETE FROM ads WHERE last_seen<?", (old,))
        self.c.execute("DELETE FROM seen WHERE ad NOT IN (SELECT id FROM ads)")
        self.c.execute("DELETE FROM reports WHERE at<?", (old,))
        self.c.execute("DELETE FROM posted WHERE at<?", (old,))
        self.c.execute("DELETE FROM drops WHERE at<?", (old,))
        self.c.execute("DELETE FROM saved WHERE at<?", (int(time.time()) - STATS_DAYS * 86400,))
        self.c.execute("DELETE FROM searches WHERE at<?", (int(time.time()) - STATS_DAYS * 86400,))
        self.c.execute("DELETE FROM activity WHERE day<date('now', ?)", (f"-{STATS_DAYS} days",))
        return len(ids)

    def report(self, user, ad, kind):
        self.c.execute("INSERT OR IGNORE INTO reports VALUES(?,?,?,?)", (user, ad, kind, int(time.time())))
        n = self.c.execute("SELECT count(*) FROM reports WHERE ad=? AND kind=?", (ad, kind)).fetchone()[0]
        if kind == "taken" and n >= TAKEN_REPORTS:
            self.gone(ad)

    # --- users -----------------------------------------------------------------------------------------------------
    def user(self, uid):
        row = self.c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not row:
            self.c.execute("INSERT INTO users(id, created) VALUES(?,?)", (uid, int(time.time())))
            row = self.c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        u = dict(row)
        u["draft"] = json.loads(u["draft"] or "{}")
        u["query"] = json.loads(u["query"]) if u["query"] else None
        return u

    def save(self, uid, **f):
        for k in ("draft", "query"):
            if k in f and f[k] is not None:
                f[k] = json.dumps(f[k], ensure_ascii=False)
        self.c.execute(f"UPDATE users SET {','.join(k + '=?' for k in f)} WHERE id=?", (*f.values(), uid))

    def forget(self, uid):
        for sql in ("DELETE FROM users WHERE id=?", "DELETE FROM seen WHERE user=?", "DELETE FROM reports WHERE user=?",
                    "DELETE FROM activity WHERE user=?", "DELETE FROM searches WHERE user=?", "DELETE FROM saved WHERE user=?"):
            self.c.execute(sql, (uid,))

    def touch(self, uid, day, name=None, username=None):
        self.c.execute("INSERT OR IGNORE INTO activity VALUES(?,?)", (uid, day))
        if name:
            self.user(uid)
            self.name(uid, name, username)
            self.c.execute("UPDATE users SET blocked=0 WHERE id=? AND blocked=1", (uid,))

    def came_from(self, uid, source):
        """Only a person who has just appeared gets a source: the first link wins."""
        self.c.execute("UPDATE users SET source=? WHERE id=? AND source IS NULL AND query IS NULL AND created>?", (source, uid, int(time.time()) - 300))

    def name(self, uid, name, username):
        self.c.execute("UPDATE users SET name=?, username=? WHERE id=? AND (name IS NOT ? OR username IS NOT ?)", (name, username, uid, name, username))

    def people(self, owner, offset, limit):
        """Newest activity first. What a person searched for is not part of this list."""
        return self.c.execute("""SELECT u.id, u.name, u.username, u.lang, u.alerts, u.created,
            (SELECT max(day) FROM activity a WHERE a.user=u.id) AS last, (SELECT count(*) FROM searches s WHERE s.user=u.id) AS searches
            FROM users u WHERE u.id<>? ORDER BY coalesce(last, '') DESC, u.created DESC LIMIT ? OFFSET ?""", (owner, limit, offset)).fetchall()

    def searched(self, uid, query, found):
        """For statistics; an own location is not kept, only the metro station nearest to it."""
        q = dict(query)
        if (q.get("where") or {}).get("point"):
            key, far = places.nearest(q["where"]["point"])[0]
            q["where"] = {"mode": "loc", "point": True, **({"near": key} if far <= 5 else {})}
        self.c.execute("INSERT INTO searches VALUES(?,?,?,?)", (uid, int(time.time()), json.dumps(q, ensure_ascii=False), found))

    def seen(self, uid):
        return {r["ad"] for r in self.c.execute("SELECT ad FROM seen WHERE user=?", (uid,))}

    def mark_seen(self, uid, ad):
        self.c.execute("INSERT OR IGNORE INTO seen VALUES(?,?)", (uid, ad))

    def drops(self, since):
        return self.c.execute("SELECT * FROM drops WHERE id>? ORDER BY id DESC", (since,)).fetchall()

    def last_drop(self):
        return self.c.execute("SELECT coalesce(max(id), 0) FROM drops").fetchone()[0]

    # --- saved ads -------------------------------------------------------------------------------------------------
    def keep(self, uid, ad, at=None):
        """False when the list is full. A short copy is kept, so the list still reads well after the ad is gone."""
        if len([r for r in self.saved(uid) if r["ad"] != ad["id"]]) >= MAX_SAVED:
            return False
        info = {k: ad.get(k) for k in ("kind", "price", "cur", "rooms", "districts", "points", "phones", "users", "link")}
        self.c.execute("INSERT OR REPLACE INTO saved(user, ad, at, info) VALUES(?,?,?,?)", (uid, ad["id"], at or int(time.time()), json.dumps(info, ensure_ascii=False)))
        return True

    def saved(self, uid):
        return [{**dict(r), "info": json.loads(r["info"])} for r in self.c.execute("SELECT * FROM saved WHERE user=? ORDER BY at DESC, ad DESC", (uid,))]

    def unsave(self, uid, ad):
        self.c.execute("DELETE FROM saved WHERE user=? AND ad=?", (uid, ad))

    def alert_users(self):
        return [r["id"] for r in self.c.execute("SELECT id FROM users WHERE alerts=1 AND blocked=0 AND query IS NOT NULL")]

    # --- small values ----------------------------------------------------------------------------------------------
    def get(self, key, default=None):
        row = self.c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def put(self, key, value):
        self.c.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))
