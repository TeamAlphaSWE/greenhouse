#!/bin/bash
# Shared automatic server deployment; run as greenhouse, without sudo.
set -euo pipefail
cd "$(dirname "$0")/.."
exec 9>"$HOME/.greenhouse-deploy.lock"
flock -n 9 || { echo 'Another deployment is running'; exit 1; }
[ -f .env ] || { echo 'Missing ~/app/.env (database configuration)'; exit 1; }
# Use the same interpreter as systemd and never refill the download cache.
/usr/bin/python3 -m pip install --user --no-cache-dir -r backend/requirements.txt -r frontend/requirements.txt -r greenhouse_gateway/requirements.txt
mkdir -p "$HOME/.config/systemd/user" "$HOME/app/proxy/run"
# Validate before restarting the services.
/usr/sbin/nginx -t -c "$HOME/app/proxy/proxy.conf"
cp deploy/systemd/*.service deploy/systemd/*.timer "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable greenhouse-backend greenhouse-frontend greenhouse-proxy greenhouse-gateway greenhouse-broker greenhouse-notify.timer greenhouse-explain.timer
systemctl --user restart greenhouse-backend greenhouse-frontend greenhouse-proxy greenhouse-broker greenhouse-gateway
systemctl --user restart greenhouse-notify.timer greenhouse-explain.timer
failed() {
    systemctl --user --no-pager --full status greenhouse-backend greenhouse-frontend greenhouse-proxy greenhouse-broker greenhouse-gateway greenhouse-notify.timer greenhouse-explain.timer || true
    journalctl --user -u greenhouse-frontend -u greenhouse-backend -u greenhouse-proxy -u greenhouse-broker -u greenhouse-gateway -u greenhouse-notify -u greenhouse-explain -n 60 --no-pager || true
}
trap failed ERR
for attempt in {1..30}; do
    if systemctl --user is-active --quiet greenhouse-broker greenhouse-gateway &&
        ss -ltn | grep ':8883 ' >/dev/null &&
       [ "$(systemctl --user show greenhouse-broker -p NRestarts --value)" = 0 ] &&
       curl --max-time 3 -fsS http://127.0.0.1:15125/_stcore/health >/dev/null &&
       curl --max-time 3 -fsS http://127.0.0.1:15125/api/v1/health >/dev/null &&
       curl --max-time 3 -fsS -X POST http://127.0.0.1:15125/_greenhouse_transport/session \
           -H 'Content-Type: application/json' -H 'X-Greenhouse-Transport: 1' \
           --data '{"protocols":[]}' >/dev/null; then
        curl --max-time 5 -fsS http://127.0.0.1:15125/ | /usr/bin/python3 -c '
import sys
assert "/_greenhouse_transport/adapter.js" in sys.stdin.read(), "HTTP transport adapter missing"
'
        echo 'Backend and Streamlit HTTP bridge are healthy through the app proxy.'
        exit 0
    fi
    sleep 1
done
echo 'Deployment failed its health checks.'
failed
exit 1
