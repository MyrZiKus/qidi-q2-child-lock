#!/bin/sh
set -eu
[ "$(id -u)" = 0 ] || exit 1
app=/opt/qidi-child-lock
etc=/etc/qidi-child-lock
unit=/etc/systemd/system/qidi-child-lock.service
[ -f "$app/.managed" ] && [ ! -L "$app" ] && [ ! -L "$app/qidi_child_lock" ] && [ ! -L "$etc" ] ||
    { echo "Refusing unknown installation"; exit 1; }
systemctl disable --now qidi-child-lock.service
rm -f "$unit" /usr/local/bin/qidi-child-lock
systemctl daemon-reload
rm -f "$etc/config.json" "$etc/profile.json"
rm -f "$app/qidi_child_lock"/__init__.py "$app/qidi_child_lock"/art.py "$app/qidi_child_lock"/cli.py \
    "$app/qidi_child_lock"/config.py "$app/qidi_child_lock"/display.py \
    "$app/qidi_child_lock"/owner.py "$app/qidi_child_lock"/panel.py "$app/qidi_child_lock"/manager.py "$app/qidi_child_lock"/runtime.py \
    "$app/qidi_child_lock"/safety.py "$app/qidi_child_lock"/status.py \
    "$app/qidi_child_lock"/stop.py "$app/qidi_child_lock"/touch.py "$app/qidi_child_lock"/ui.py
rm -f "$app/.pending.json" "$app/.previous.json" "$app/.managed"
rmdir "$app/qidi_child_lock" "$app" "$etc" || echo 'Review remaining non-project files.'
echo 'Removed guard and PIN configuration.'
