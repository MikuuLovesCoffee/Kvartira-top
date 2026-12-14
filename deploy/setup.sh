#!/bin/bash
# One-time server setup, run as root from this folder: bash setup.sh   (then put BOT_TOKEN=... in /etc/kvrbot.env)
set -euo pipefail
id kvrbot >/dev/null 2>&1 || useradd --system --home-dir /var/lib/kvrbot --shell /bin/bash kvrbot
install -d -o kvrbot -g kvrbot -m 750 /var/lib/kvrbot
install -d -o kvrbot -g kvrbot -m 755 /opt/kvrbot /opt/kvrbot/releases
[ -x /opt/kvrbot/venv/bin/python ] || sudo -u kvrbot python3 -m venv /opt/kvrbot/venv
[ -f /etc/kvrbot.env ] || install -m 600 /dev/null /etc/kvrbot.env
install -m 755 kvrbot-deploy /usr/local/bin/kvrbot-deploy
install -m 644 kvrbot.service /etc/systemd/system/kvrbot.service
echo 'kvrbot ALL=(root) NOPASSWD: /usr/bin/systemctl restart kvrbot.service' > /etc/sudoers.d/kvrbot.tmp
chmod 440 /etc/sudoers.d/kvrbot.tmp && visudo -cqf /etc/sudoers.d/kvrbot.tmp && mv /etc/sudoers.d/kvrbot.tmp /etc/sudoers.d/kvrbot
systemctl daemon-reload
systemctl enable kvrbot.service
