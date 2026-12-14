#!/bin/sh
set -eu
[ "$(id -u)" = 0 ] || exit 1
app=/opt/qidi-child-lock
etc=/etc/qidi-child-lock
unit=/etc/systemd/system/qidi-child-lock.service
[ -f "$app/.managed" ] && [ ! -L "$app/.managed" ] && [ ! -L "$app" ] && [ ! -L "$app/qidi_child_lock" ] && [ ! -L "$etc" ] ||
    { echo "Refusing unknown installation"; exit 1; }
modules='__init__ art cli config display manager owner panel runtime safety status stop touch ui'
if [ -s "$app/.managed" ]; then
    modules=$(cat "$app/.managed")
fi
set -f
for module in $modules; do
    case "$module" in ''|[0-9]*|*[!a-zA-Z0-9_]*) echo 'Refusing unknown installation'; exit 1 ;; esac
done
systemctl disable --now qidi-child-lock.service
rm -f "$unit" /usr/local/bin/qidi-child-lock
systemctl daemon-reload
rm -f "$etc/config.json" "$etc/profile.json" "$etc/language.json"
for module in $modules; do
    rm -f "$app/qidi_child_lock/$module.py"
done
rm -f "$app/.pending.json" "$app/.previous.json" "$app/.managed"
rmdir "$app/qidi_child_lock" "$app" "$etc" || echo 'Review remaining non-project files.'
echo 'Removed guard and PIN configuration.'
