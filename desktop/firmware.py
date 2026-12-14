"""Prepare Child Lock only. Never invoke firmware tools or activate the service."""

import json
import subprocess

import inspection
import maintenance as m
import recovery

from qidi_child_lock import config


def snapshot(root):
    report = inspection.collect(root, for_backup=True)
    if (
        report["files"] not in ("same", "other")
        or report["guard"] not in ("active", "inactive")
        or report["startup"] not in ("enabled", "disabled")
        or report["settings"] not in ("valid", "absent")
        or report["profile"] in ("unknown", "unsafe")
        or report["pending"] != "absent"
        or m.read_file(m.UNIT)
        != (root / "service/qidi-child-lock.service").read_text(encoding="utf-8")
        or inspection.query(
            "systemctl", "show", "-p", "FragmentPath", "--value", "qidi-child-lock.service"
        )
        != str(m.UNIT)
    ):
        raise ValueError("Refusing unknown installation")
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
