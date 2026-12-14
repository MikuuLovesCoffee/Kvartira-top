#!/bin/bash
# Run as root with a public key on stdin. That key can only run the deploy script, nothing else.
set -euo pipefail
read -r key
install -d -o root -g kvrbot -m 750 /var/lib/kvrbot/.ssh
echo "restrict,command=\"/usr/local/bin/kvrbot-deploy\" $key" > /var/lib/kvrbot/.ssh/authorized_keys
chown root:kvrbot /var/lib/kvrbot/.ssh/authorized_keys && chmod 640 /var/lib/kvrbot/.ssh/authorized_keys
