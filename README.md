# Kvartira Top

Telegram bot [@KvartiraTopAI](https://t.me/KvartiraTopAI): asks a few questions and finds rental ads in Tashkent. No AI, only fixed rules. Uzbek and Russian.

## How it works

1. `kvr/collect.py` reads the public channels from `kvr/sources.txt` every 30 minutes (`COLLECT_EVERY`). No Telegram account is needed. Channels named in posts are checked and join by themselves when they carry Tashkent rental ads.
2. `kvr/parse.py` reads each post: type, who it is for, price, rooms, free places, area, broker, utilities.
3. `kvr/db.py` keeps one row per ad, however many times it was posted. Ads older than 16 days are deleted.
4. `kvr/match.py` compares ads with the client's answers. An ad is dropped only when it clearly does not fit. If the post does not say something, the card tells the client to ask.
5. `kvr/bot.py` asks the questions, checks that each post is still up, shows the ads (cheapest first; buttons for newest and best match) and sends alerts for new ones.

6. `kvr/groups.py` reads public rental groups. It needs a Telegram account that only reads (`python -m kvr.login` on the server, once). Without it the bot works with channels only.

Extras: alerts when a matching ad gets cheaper, saved ads (`/saved`) with a notice when one is gone, and one card for a flat posted by several agents.

## Run locally

```
pip install -r requirements.txt pytest
python -m pytest tests
BOT_TOKEN=... python -m kvr
```

Use a second test bot: one token cannot run in two places at once.

## Server

- `deploy/setup.sh` – one-time setup (user `kvrbot`, service `kvrbot`, database in `/var/lib/kvrbot`).
- Every push to `main` runs the tests and deploys. If the new version does not stay up, the old one comes back.
- Logs: `journalctl -u kvrbot -f`
- The token is only in `/etc/kvrbot.env` on the server.

## Owner menu

Put a long random `ADMIN_CODE=...` in `/etc/kvrbot.env` and restart the bot. The first person who sends `/admin CODE` to the bot becomes the owner. After that `/admin` opens a menu only they can use: statistics, what people look for (all answers added up and the last requests without names), users, tracking links, a message to everyone, promoted ads (always marked as advertising) and automatic posts to a channel.
