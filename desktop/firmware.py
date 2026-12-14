"""Manage startup and prepare for firmware changes. Never start the service or flash the Q2."""

import hashlib
import json
import subprocess

import inspection
import maintenance as m
import recovery

from qidi_child_lock import config

GUARD = "qidi-child-lock.service"
# Exact unit shipped before the boot-time profile condition was added.
LEGACY_UNIT = "a74550807df69c7f053a909bafe8348c7aae3e33223b4bbb46a5646a8d199870"


def verify_unit(root, *, legacy=False):
    unit = m.read_file(m.UNIT)
    if (
        unit != (root / "service" / GUARD).read_text(encoding="utf-8")
        and not (legacy and hashlib.sha256(unit.encode()).hexdigest() == LEGACY_UNIT)
    ) or inspection.query("systemctl", "show", "-p", "FragmentPath", "--value", GUARD) != str(
        m.UNIT
    ):
        raise ValueError(m.UNKNOWN)


def snapshot(root, *, allow_failed=False):
    report = inspection.collect(root, for_backup=True)
    states = ("active", "inactive", "failed") if allow_failed else ("active", "inactive")
    if (
        report["files"] not in ("same", "other")
        or report["guard"] not in states
        or report["startup"] not in ("enabled", "disabled")
        or report["settings"] not in ("valid", "absent")
        or report["profile"] in ("unknown", "unsafe")
        or report["pending"] != "absent"
    ):
        raise ValueError("Refusing unknown installation")
    verify_unit(root, legacy=True)
    if report["client"] != "active":
        raise ValueError("Stock service required")
    settings = (
        config.validate(config.read(config.CONFIG))
        if report["settings"] == "valid"
        else config.DEFAULT
    )
    profile = m.preset(root)
    stop = bool(profile and json.loads(profile)["stop_button"])
    return recovery.validate(
        dict(
            timeout=settings["timeout"],
            stop=stop,
            auto=settings["auto"],
            # Keep Russian backups readable by 0.5.0, which had no language field.
            **({"language": "en"} if report["language"] == "en" else {}),
            **{k: report[k] for k in recovery.ENVIRONMENT},
        )
    )


def matches_package(root):
    return m.installed(m.layout(root)) == {
        name: (root / name).read_text(encoding="utf-8") for name in m.program_paths(root)
    }


def disable_startup(root, check_idle, require_inactive, *, recover_failed=False):
    snapshot(root, allow_failed=recover_failed)
    check_idle()
    try:
        subprocess.run(["systemctl", "disable", "--now", GUARD], check=True, timeout=20)
        if recover_failed and inspection.service("qidi-child-lock") == ("failed", "disabled"):
            subprocess.run(["systemctl", "reset-failed", GUARD], check=True, timeout=20)
        require_inactive()
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError("Stop unconfirmed") from None
    check_idle()


def startup_config():
    if not config.CONFIG.exists():
        raise ValueError("Startup requires a PIN")
    cfg = config.validate(config.read(config.CONFIG))
    if not cfg["digest"]:
        raise ValueError("Startup requires a PIN")
    return cfg


def update(root, check_idle, require_inactive, startup):
    """Keep the live boot setting unless the Windows confirmation overrides it."""
    state, boot = inspection.service("qidi-child-lock")
    if state == "failed":
        raise ValueError("Unexpected service state")
    if state == "absent":
        report = {}
        inspection.files(root, report)
        if report["files"] == "absent":
            raise ValueError("Child Lock is not installed")
        raise ValueError(m.UNKNOWN)
    if state not in ("active", "inactive") or boot not in ("enabled", "disabled"):
        raise ValueError(m.UNKNOWN)
    enable = boot == "enabled" if startup is None else startup
    pending = m.APP / ".pending.json"
    if pending.exists() or pending.is_symlink():
        raise ValueError(m.RECOVERY)
    try:
        current = matches_package(root)
    except OSError:
        raise ValueError(m.UNKNOWN) from None
    if current:
        if startup is False and (state, boot) != ("inactive", "disabled"):
            disable_startup(root, check_idle, require_inactive)
            print("Q2-STARTUP-DISABLED")
            print("Q2-STARTUP-ONLY")
        elif startup is True and (not startup_config()["auto"] or boot == "disabled"):
            # Never change auto-lock underneath a live guard.
            if (state, boot) != ("inactive", "disabled"):
                disable_startup(root, check_idle, require_inactive)
            enable_startup(root, check_idle, require_inactive)
            print("Q2-STARTUP-ONLY")
        else:
            print("Already up to date. No files changed.")
        return
    if enable:
        # A PIN entered for a failed install must not replace the printer PIN.
        startup_config()
    if (state, boot) != ("inactive", "disabled"):
        disable_startup(root, check_idle, require_inactive)
    m.perform(root, "update", check_idle, require_inactive)
    if enable:
        try:
            enable_startup(root, check_idle, require_inactive, set_auto=startup is True)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise ValueError("Updated but startup unconfirmed") from exc
    else:
        print("Q2-STARTUP-DISABLED")


def enable_startup(root, check_idle, require_inactive, *, set_auto=True):
    """Only enable an inactive, verified installation. Never qualify the panel here."""
    m.directories()
    with m.panel_lock():
        verify_unit(root)
        require_inactive()
        if not matches_package(root):
            raise ValueError("Startup requires matching files")
        pending = m.APP / ".pending.json"
        if pending.exists() or pending.is_symlink():
            raise ValueError(m.RECOVERY)
        cfg = startup_config()
        check_idle()
        try:
            if set_auto and not cfg["auto"]:
                config.write(dict(cfg, auto=True))
                if config.read(config.CONFIG) != dict(cfg, auto=True):
                    raise ValueError("Auto-lock verification failed")
            subprocess.run(["systemctl", "enable", GUARD], check=True, timeout=20)
            if inspection.service("qidi-child-lock") != ("inactive", "enabled"):
                raise ValueError("Unexpected startup state")
        except (OSError, ValueError, subprocess.SubprocessError):
            try:
                if set_auto and not cfg["auto"]:
                    config.write(cfg)
                subprocess.run(["systemctl", "disable", GUARD], check=True, timeout=20)
                require_inactive()
            except (OSError, ValueError, subprocess.SubprocessError):
                raise ValueError("Startup unconfirmed") from None
            raise ValueError("Startup cancelled") from None
    print("Q2-STARTUP-ENABLED")


def prepare(root, saved, check_idle, require_inactive):
    if snapshot(root) != recovery.validate(saved):
        raise ValueError("Recovery settings changed")
    preset = m.preset(root)
    check_idle()
    try:
        subprocess.run(
            ["systemctl", "disable", "--now", "qidi-child-lock.service"], check=True, timeout=20
        )
        require_inactive()
        with m.panel_lock():
            require_inactive()
            if m.preset(root) != preset:
                raise ValueError("Profile changed")
            if preset is not None:
                m.atomic_write(config.PROFILE, preset, 0o600)
                if m.read_file(config.PROFILE, private=True) != preset:
                    raise ValueError("Profile reset failed")
            require_inactive()
            if snapshot(root) != saved:
                raise ValueError("Unexpected settings")
            require_inactive()
            check_idle()
    except Exception:
        # Never re-enable the lock on a failure or claim physical panel access.
        raise ValueError("Preparation incomplete") from None
    print("Q2-PREPARED")
