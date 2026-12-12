#!/bin/sh
# Read local metadata only. No device opens, captures, network or service changes.
set -u
export LC_ALL=C
printf 'Kernel/CPU: '
uname -srm
if [ -r /etc/os-release ]; then
    grep -E '^(NAME|VERSION_ID|PRETTY_NAME)=' /etc/os-release
fi
printf 'Init: '
cat /proc/1/comm
if command -v dpkg-query >/dev/null; then
    dpkg-query -W -f='${Package} ${Version}\n' qd-q2-system systemd libdrm2 python3 2>/dev/null ||
        echo 'One or more packages unavailable'
fi
for tool in systemctl python3 dpkg-query install; do
    command -v "$tool" || echo "Missing: $tool"
done
if [ -x /usr/bin/python3 ]; then
    /usr/bin/python3 -IB -c 'import sys,struct,hashlib,fcntl,mmap,socket,resource,http.client
print("Python",sys.version.split()[0],"event bytes",struct.calcsize("@llHHi"),"PBKDF2",hasattr(hashlib,"pbkdf2_hmac"))'
fi
for dev in /sys/class/input/event*; do
    [ -r "$dev/device/name" ] || continue
    printf '%s: ' "${dev##*/}"
    cat "$dev/device/name"
    for field in ev abs; do
        printf '  %s: ' "$field"
        cat "$dev/device/capabilities/$field" 2>/dev/null || echo unknown
    done
done
for fb in /sys/class/graphics/fb[0-9]*; do
    [ -d "$fb" ] || continue
    echo "$fb"
    for field in name virtual_size bits_per_pixel stride modes; do
        printf '  %s: ' "$field"
        cat "$fb/$field" 2>/dev/null || echo unknown
    done
done
for file in /dev/dri/card* /dev/fb* /dev/input/event* /home/mks/QD_Q2/bin/client /home/qidi/QIDI_Client/bin/qidiclient; do
    if [ -e "$file" ]; then echo "Found $file"; fi
done
for proc in /proc/[0-9]*; do
    exe=$(readlink "$proc/exe" 2>/dev/null) || continue
    case "$exe" in
        */qidiclient|*/client)
            echo "UI candidate: $exe"
            for fd in "$proc"/fd/*; do
                target=$(readlink "$fd" 2>/dev/null) || continue
                case "$target" in /dev/input/event*|/dev/fb*|/dev/dri/card*) echo "  $target";; esac
            done
            grep -Eo '/dev/(fb[0-9]+|dri/card[0-9]+)' "$proc/maps" 2>/dev/null || :
            ;;
    esac
done
if [ -d /run/systemd/system ] && command -v systemctl >/dev/null; then
    systemctl show -p Id -p LoadState -p ActiveState -p FragmentPath \
        qidi-client.service klipper.service moonraker.service KlipperScreen.service 2>/dev/null || :
fi
echo 'Metadata only. No safety or compatibility certification.'
