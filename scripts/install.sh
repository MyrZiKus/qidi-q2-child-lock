#!/bin/sh
set -eu
[ "$(id -u)" = 0 ] || { echo "Run as root"; exit 1; }
cd "$(dirname "$0")/.."
app=/opt/qidi-child-lock
cli=/usr/local/bin/qidi-child-lock
unit=/etc/systemd/system/qidi-child-lock.service
etc=/etc/qidi-child-lock
command -v systemctl >/dev/null
command -v install >/dev/null
if [ "${1-}" != --check-update ]; then
    for path in "$app" "$cli" "$unit" "$etc"; do
        if [ -e "$path" ] || [ -L "$path" ]; then echo "Already exists: $path"; exit 1; fi
    done
    if systemctl cat qidi-child-lock.service >/dev/null 2>&1; then
        echo "Existing unit detected"; exit 1
    fi
fi
systemctl is-active --quiet qidi-client.service || { echo 'Stock service required'; exit 1; }
/usr/bin/python3 -IB -c 'import sys,hashlib
if sys.version_info < (3,9) or not hasattr(hashlib,"pbkdf2_hmac"): sys.exit("Python 3.9+ with PBKDF2 required")
sys.path.insert(0,"src")
from qidi_child_lock.runtime import run
run("probe")'
echo 'Preflight passed. No proof of hardware compatibility.'
[ "${1-}" != --check-update ] || exit 0
[ "$#" -ne 0 ] || { echo 'Use --install or --install-with-stop for inactive installation.'; exit 0; }
[ "$#" = 1 ] && { [ "$1" = --install ] || [ "$1" = --install-with-stop ]; } || exit 2
umask 077
mkdir "$app"
created_config=0
rollback() {
    if [ "$created_config" = 1 ]; then rm -f "$etc/profile.json"; fi
    rm -f "$unit" "$cli" "$app"/qidi_child_lock/*.py "$app/.managed"
    rmdir "$app/qidi_child_lock" "$app" 2>/dev/null || :
    if [ "$created_config" = 1 ]; then rmdir "$etc" 2>/dev/null || :; fi
    systemctl daemon-reload || :
}
trap rollback EXIT
trap 'exit 1' HUP INT TERM
mkdir "$app/qidi_child_lock"
mkdir "$etc"
created_config=1
if [ "$1" = --install-with-stop ]; then
    install -m 0600 config/profile.stop.example.json "$etc/profile.json"
fi
while IFS= read -r module || [ -n "$module" ]; do
    case "$module" in ''|[0-9]*|*[!a-zA-Z0-9_]*) exit 1 ;; esac
    install -m 0644 "src/qidi_child_lock/$module.py" "$app/qidi_child_lock/"
done < config/modules.txt
install -m 0755 scripts/qidi-child-lock "$cli"
install -m 0644 service/qidi-child-lock.service "$unit"
install -m 0600 config/modules.txt "$app/.managed"
systemctl daemon-reload
trap - EXIT HUP INT TERM
echo 'Installed, inactive. Read README before qualification.'
