"""Transferred as trusted helper source via SSH. No service activation."""

import hashlib
import http.client
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def check_idle():
    objects = "webhooks&print_stats&idle_timeout&virtual_sdcard&pause_resume&heaters&extruder&heater_bed&heater_generic%20chamber"
    con = http.client.HTTPConnection("127.0.0.1", 7125, timeout=3)
    try:
        con.request("GET", "/printer/objects/query?" + objects)
        response = con.getresponse()
        if response.status != 200:
            raise ValueError("No current Moonraker status")
        result = json.loads(response.read(65537))["result"]
    finally:
        con.close()
    s = result["status"]
    names = ["extruder", "heater_bed", "heater_generic chamber"]
    if not (
        type(result["eventtime"]) in (int, float)
        and 0 <= time.monotonic() - result["eventtime"] < 2
        and s["webhooks"]["state"] == "ready"
        and s["print_stats"]["state"] in ("complete", "standby", "cancelled")
        and s["idle_timeout"]["state"] == "Idle"
        and s["virtual_sdcard"]["is_active"] is False
        and s["pause_resume"]["is_paused"] is False
        and sorted(s["heaters"]["available_heaters"]) == sorted(names)
        and all(
            all(type(s[n][key]) in (int, float) for key in ("temperature", "target", "power"))
            and 0 < s[n]["temperature"] < 40
            and s[n]["target"] == 0
            and s[n]["power"] == 0
            for n in names
        )
    ):
        raise ValueError("Ineligible printer state. Wait for cold Idle and prevent remote starts.")


def unpack(blob, digest, root):
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError("Package integrity check failed")
    for name, value in json.loads(blob).items():
        path = root / name
        if not path.resolve().is_relative_to(root) or path == root:
            raise ValueError("Invalid package path")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode("utf-8"))


def execute(action, variant, root):
    commands = {
        "diagnose": ["scripts/diagnose.sh"],
        "check": ["scripts/install.sh"],
        "install": [
            "scripts/install.sh",
            "--install-with-stop" if variant == "stop" else "--install",
        ],
        "remove": ["scripts/uninstall.sh"],
    }
    if action not in commands or variant not in ("standard", "stop"):
        raise ValueError("Unknown request")
    if action != "diagnose":
        if platform.machine() != "aarch64":
            raise ValueError("Requires Q2 ARM64")
        package = subprocess.check_output(
            ["dpkg-query", "-W", "-f=${Status}", "qd-q2-system"], text=True
        )
        if package.strip() != "install ok installed":
            raise ValueError("Q2 firmware package missing")
        check_idle()
    subprocess.run(["/bin/sh", *commands[action]], cwd=root, check=True)
    if action == "install":
        destination = Path("/opt/qidi-child-lock/qidi_child_lock")
        pairs = [(p, destination / p.name) for p in (root / "src/qidi_child_lock").glob("*.py")]
        pairs.extend(
            [
                (root / "scripts/qidi-child-lock", Path("/usr/local/bin/qidi-child-lock")),
                (
                    root / "service/qidi-child-lock.service",
                    Path("/etc/systemd/system/qidi-child-lock.service"),
                ),
            ]
        )
        if variant == "stop":
            pairs.append(
                (
                    root / "config/profile.stop.example.json",
                    Path("/etc/qidi-child-lock/profile.json"),
                )
            )
        if any(a.read_bytes() != b.read_bytes() for a, b in pairs):
            raise ValueError("Installed file verification failed. Do not start the service.")
        for name, expected in [("ActiveState", "inactive"), ("UnitFileState", "disabled")]:
            state = subprocess.check_output(
                ["systemctl", "show", "-p", name, "--value", "qidi-child-lock.service"], text=True
            )
            if state.strip() != expected:
                raise ValueError("Unexpected service state. Inspect the installation.")
        print(
            f"Verified {len(pairs)} files. Service inactive and disabled. Touchscreen remains unlocked."
        )


if __name__ == "__main__":
    if os.geteuid() != 0 or sys.version_info < (3, 9):
        sys.exit("Requires root and Python 3.9+ on Q2")
    try:
        with tempfile.TemporaryDirectory(prefix="q2-guard-", dir="/tmp") as tmp:
            directory = Path(tmp).resolve()
            unpack(sys.stdin.buffer.read(512 * 1024), sys.argv[1], directory)
            execute(sys.argv[2], sys.argv[3], directory)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.CalledProcessError,
        http.client.HTTPException,
    ) as exc:
        sys.exit(f"Operation failed: {exc}")
