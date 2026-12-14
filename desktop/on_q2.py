"""Transferred via SSH. Windows can opt into startup, never an immediate start."""

import hashlib
import http.client
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from functools import partial
from pathlib import Path

READY_ACTIONS = ("check", "install", "update", "hardware", "enable_boot", "settings", "snapshot")


def check_idle(*, allow_ready=False):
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
    states = ("Idle", "Ready") if allow_ready else ("Idle",)
    if not (
        type(result["eventtime"]) in (int, float)
        and 0 <= time.monotonic() - result["eventtime"] < 2
        and s["webhooks"]["state"] == "ready"
        and s["print_stats"]["state"] in ("complete", "standby", "cancelled")
        and s["idle_timeout"]["state"] in states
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
        expected = " or ".join(states)
        raise ValueError(
            f"Ineligible printer state. Wait for cold {expected} and prevent remote starts."
        )


def unpack(blob, digest, root):
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError("Package integrity check failed")
    for name, value in json.loads(blob).items():
        path = root / name
        if not path.resolve().is_relative_to(root) or path == root:
            raise ValueError("Invalid package path")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode("utf-8"))


def require_inactive():
    for name, expected in [("ActiveState", "inactive"), ("UnitFileState", "disabled")]:
        state = subprocess.check_output(
            ["systemctl", "show", "-p", name, "--value", "qidi-child-lock.service"], text=True
        )
        if state.strip() != expected:
            raise ValueError("Unexpected service state. Inspect the installation.")


def save_settings(config, settings):
    dest = config.ROOT
    app = Path("/opt/qidi-child-lock")
    if (app / ".pending.json").exists() or (app / ".pending.json").is_symlink():
        raise ValueError("Recovery required")
    if (
        dest.is_symlink()
        or not dest.is_dir()
        or dest.stat().st_uid != 0
        or dest.stat().st_mode & 0o077
        or app.is_symlink()
        or not (app / ".managed").is_file()
        or config.CONFIG.is_symlink()
        or (app / "qidi_child_lock/config.py").read_bytes() != Path(config.__file__).read_bytes()
    ):
        raise ValueError("Refusing unknown installation")
    cfg = (
        config.validate(config.read(config.CONFIG))
        if config.CONFIG.exists()
        else config.DEFAULT.copy()
    )
    if settings["timeout"] is not None:
        cfg["timeout"] = settings["timeout"]
    if settings["digest"] is not None:
        cfg.update(salt=settings["salt"], digest=settings["digest"])
    require_inactive()
    config.write(cfg)
    if config.validate(config.read(config.CONFIG)) != cfg:
        raise ValueError("Settings verification failed")
    print("Settings verified.")


def save_language(root, screen):
    sys.path[:0] = [str(root / "desktop"), str(root / "src")]
    import maintenance as m

    from qidi_child_lock import language

    if screen not in language.SUPPORTED:
        raise ValueError("Invalid screen language")
    require_inactive()
    m.directories()
    with m.panel_lock():
        pending = m.APP / ".pending.json"
        if pending.exists() or pending.is_symlink():
            raise ValueError(m.RECOVERY)
        name = m.PREFIX + "language.py"
        files = m.installed(m.layout(root))
        if files.get(name) != (root / name).read_text(encoding="utf-8"):
            raise ValueError("Screen language requires an update")
        path = language.path()
        if path.exists() or path.is_symlink():
            m.trusted(path, private=True)
        require_inactive()
        m.atomic_write(path, json.dumps({"language": screen}) + "\n", 0o600)
        if json.loads(m.read_file(path, private=True)) != {"language": screen}:
            raise ValueError("Language verification failed")
    print("Screen language saved.", screen)


def execute(
    action, variant, root, settings=None, *, stream=False, screen=None, lang="en", startup=False
):
    commands = {
        "hardware": None,
        "diagnose": None,
        "check": ["scripts/install.sh"],
        "install": [
            "scripts/install.sh",
            "--install-with-stop" if variant == "stop" else "--install",
        ],
        "remove": ["scripts/uninstall.sh"],
        "settings": None,
        "language": None,
        "update": None,
        "rollback": None,
        "snapshot": None,
        "prepare": None,
        "enable_boot": None,
        "disable_boot": None,
    }
    if action not in commands or variant not in ("standard", "stop"):
        raise ValueError("Unknown request")
    if lang not in ("ru", "en") or (screen is not None and action not in ("install", "language")):
        raise ValueError("Invalid language request")
    if (screen is not None or action == "language") and screen not in ("ru", "en"):
        raise ValueError("Invalid screen language")
    if action == "settings" and settings is None:
        raise ValueError("Missing settings")
    if action in ("enable_boot", "disable_boot", "hardware") and not stream:
        raise ValueError("Unknown request")
    if not (stream and action == "update"):
        if startup is None:
            raise ValueError("Invalid startup request")
        if startup and (
            action != "install" or not stream or not settings or not settings.get("digest")
        ):
            raise ValueError("Startup requires a new PIN")
    if action in ("snapshot", "prepare"):
        if not stream or (action == "prepare") != (settings is not None):
            raise ValueError("Invalid preparation request")
    elif settings is not None:
        if action not in ("settings", "install"):
            raise ValueError("Unexpected settings")
        sys.path.insert(0, str(root / "src"))
        from qidi_child_lock import config

        check = settings
        if action == "settings" and settings["timeout"] is None:
            check = dict(settings, timeout=config.DEFAULT["timeout"])
        if config.validate(check)["auto"]:
            raise ValueError("Auto-lock must stay disabled")
    if action == "diagnose":
        sys.path[:0] = [str(root / "desktop"), str(root / "src")]
        import diagnostics
        import inspection

        report = inspection.collect(root)
        print(
            diagnostics.PREFIX + json.dumps(report)
            if stream
            else diagnostics.render(report, int(lang == "en"))
        )
        return
    if platform.machine() != "aarch64":
        raise ValueError("Requires Q2 ARM64")
    try:
        package = subprocess.check_output(
            ["dpkg-query", "-W", "-f=${Status}", "qd-q2-system"], text=True
        )
    except subprocess.CalledProcessError as exc:
        if exc.returncode != 1:
            raise
        raise ValueError("Q2 firmware package missing") from None
    if package.strip() != "install ok installed":
        raise ValueError("Q2 firmware package missing")
    # Keep the same policy for every recheck within the requested operation.
    check_state = partial(check_idle, allow_ready=True) if action in READY_ACTIONS else check_idle
    check_state()
    if action == "hardware":
        sys.path[:0] = [str(root / "desktop"), str(root / "src")]
        import qualification

        qualification.run(root, check_state)
        return
    if action == "check":
        sys.path[:0] = [str(root / "desktop"), str(root / "src")]
        import diagnostics
        import inspection

        report = inspection.collect(root)
        if report["files"] != "absent":
            # Never run the fresh-install collision check against an installed
            # copy. A running guard can own the display plane needed by probe.
            if (
                report["files"] in ("same", "other")
                and report["pending"] == "absent"
                and report["guard"] == "inactive"
            ):
                subprocess.run(
                    ["/bin/sh", "scripts/install.sh", "--check-update"], cwd=root, check=True
                )
            print(
                diagnostics.PREFIX + json.dumps(report)
                if stream
                else diagnostics.render(report, int(lang == "en"))
            )
            return
    if action == "language":
        save_language(root, screen)
        return
    if action in ("snapshot", "prepare"):
        sys.path[:0] = [str(root / "desktop"), str(root / "src")]
        import firmware
        import recovery

        if action == "snapshot":
            print(recovery.PREFIX + json.dumps(firmware.snapshot(root)))
        else:
            firmware.prepare(root, settings, check_state, require_inactive)
        return
    if action in ("enable_boot", "disable_boot"):
        sys.path[:0] = [str(root / "desktop"), str(root / "src")]
        import firmware

        if action == "enable_boot":
            firmware.enable_startup(root, check_state, require_inactive)
        else:
            firmware.disable_startup(root, check_state, require_inactive, recover_failed=True)
        return
    if action in ("update", "rollback"):
        sys.path[:0] = [str(root / "desktop"), str(root / "src")]
        import firmware
        import maintenance

        if stream and action == "update":
            firmware.update(root, check_state, require_inactive, startup)
            return
        maintenance.perform(root, action, check_state, require_inactive)
        return
    if action != "settings":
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
        require_inactive()
        print(
            f"Verified {len(pairs)} files. Service inactive and disabled. Touchscreen remains unlocked."
        )
    if settings is not None:
        save_settings(config, settings)
    if screen is not None:
        save_language(root, screen)
    if startup:
        sys.path[:0] = [str(root / "desktop"), str(root / "src")]
        import firmware

        firmware.enable_startup(root, check_state, require_inactive)


def options(args):
    result = {}
    for token in args:
        name, sep, value = token.partition("=")
        if token in ("startup=on", "startup=keep") and "startup" not in result:
            result["startup"] = True if value == "on" else None
            continue
        if not sep or name not in ("screen", "lang") or value not in ("ru", "en") or name in result:
            raise ValueError("Invalid language request")
        result[name] = value
    return result


def execute_locked(
    action,
    variant,
    root,
    settings,
    *,
    stream,
    lock_path=Path("/run/qidi-child-lock-setup.lock"),
    screen=None,
    lang="en",
    startup=False,
):
    # Even the first diagnostic after boot must serialize with replacements.
    import fcntl

    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Setup already running") from None
        execute(
            action,
            variant,
            root,
            settings,
            stream=stream,
            screen=screen,
            lang=lang,
            startup=startup,
        )
        if stream and action in ("install", "settings", "update", "enable_boot", "disable_boot"):
            # Return only the next step, under the same setup lock and SSH session.
            sys.path[:0] = [str(root / "desktop"), str(root / "src")]
            import diagnostics
            import inspection

            step = diagnostics.panel_action(inspection.collect(root))
            if step:
                print("Q2-NEXT", step)
    finally:
        os.close(fd)


if __name__ == "__main__":
    if os.geteuid() != 0 or sys.version_info < (3, 9):
        sys.exit("Requires root and Python 3.9+ on Q2")
    try:
        with tempfile.TemporaryDirectory(prefix="q2-guard-", dir="/tmp") as tmp:
            directory = Path(tmp).resolve()
            settings = None
            stream = sys.argv[4:5] == ["stream"]
            languages = options(sys.argv[5:] if stream else sys.argv[4:])
            if stream:
                print("Q2-READY", flush=True)
                settings = json.loads(sys.stdin.buffer.readline(2048))
            # The guided session keeps stdin open for one decision per stage.
            size = 512 * 1024
            if stream and sys.argv[2] == "hardware":
                if type(settings) is not int or not 0 < settings < size:
                    raise ValueError("Invalid bundle length")
                size, settings = settings, None
            unpack(sys.stdin.buffer.read(size), sys.argv[1], directory)
            execute_locked(
                sys.argv[2], sys.argv[3], directory, settings, stream=stream, **languages
            )
            if stream:
                print("Q2-DONE", flush=True)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.CalledProcessError,
        http.client.HTTPException,
    ) as exc:
        sys.exit(f"Operation failed: {exc}")
