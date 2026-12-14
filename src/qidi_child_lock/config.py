"""Local configuration. No factory PIN or implicit hardware approval."""

import hashlib
import hmac
import json
import math
import os
import re
import tempfile
from pathlib import Path

ROOT = Path("/etc/qidi-child-lock")
CONFIG = ROOT / "config.json"
PROFILE = ROOT / "profile.json"
DEFAULT = dict(auto=False, timeout=60, salt=None, digest=None)


def digest(pin, salt):
    if not re.fullmatch("[0-9]{4}", pin):
        raise ValueError("Four ASCII digits required")
    return hashlib.pbkdf2_hmac("sha256", pin.encode("ascii"), bytes.fromhex(salt), 200000).hex()


def change_pin(cfg, pin):
    salt = os.urandom(16).hex()
    return dict(cfg, salt=salt, digest=digest(pin, salt))


def verify(cfg, pin):
    return bool(cfg["digest"]) and hmac.compare_digest(cfg["digest"], digest(pin, cfg["salt"]))


def validate(cfg):
    if (
        type(cfg) is not dict
        or cfg.keys() != DEFAULT.keys()
        or type(cfg["auto"]) is not bool
        or type(cfg["timeout"]) is not int
        or not 1 <= cfg["timeout"] <= 86400
    ):
        raise ValueError("Invalid configuration")
    if cfg["salt"] is None and cfg["digest"] is None and not cfg["auto"]:
        return cfg
    for key, size in (("salt", 32), ("digest", 64)):
        if type(cfg[key]) is not str or not re.fullmatch("[0-9a-f]{%d}" % size, cfg[key]):
            raise ValueError("Invalid verifier")
    return cfg


def read(path):
    stat = path.stat()
    if (
        path.is_symlink()
        or stat.st_size > 4096
        or stat.st_uid != 0
        or stat.st_mode & 0o077
        or not path.is_file()
    ):
        raise ValueError("Expected private root-owned regular file")
    return json.loads(path.read_text(encoding="ascii"))


def write(cfg):
    data = json.dumps(validate(cfg)) + "\n"
    with tempfile.NamedTemporaryFile(mode="w", dir=ROOT, delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, CONFIG)
        finally:
            Path(f.name).unlink(missing_ok=True)


PROFILE_FIELDS = {
    "firmware",
    "mode",
    "stop_button",
    "allow_continuous_with_panel_stop",
    "emergency_route_verified",
    "active_states_verified",
    "matrix",
    "plane",
    "input_verified",
    "overlay_verified",
}


def profile_options(data, stage):
    # Reject stale profiles instead of inheriting approval across schema changes.
    if type(data) is not dict or data.keys() - PROFILE_FIELDS:
        raise ValueError("Unsupported profile fields")
    mode = data.get("mode", "cold-idle")
    if type(data.get("stop_button", False)) is not bool:
        raise ValueError("Invalid stop button option")
    allow_panel_stop = data.get("allow_continuous_with_panel_stop", False)
    if type(allow_panel_stop) is not bool:
        raise ValueError("Invalid panel STOP opt-in")
    if allow_panel_stop and (
        stage != "daemon" or mode != "continuous" or data.get("stop_button") is not True
    ):
        raise ValueError("Panel STOP opt-in requires the continuous daemon with STOP enabled")
    if mode not in ("cold-idle", "continuous"):
        raise ValueError("Unknown lock mode")
    return mode, allow_panel_stop


def validate_matrix(m):
    if (
        type(m) is not list
        or len(m) != 6
        or not all(type(v) in (float, int) and math.isfinite(v) and abs(v) <= 5000 for v in m)
        or abs(m[0] * m[4] - m[1] * m[3]) < 0.0001
    ):
        raise ValueError("Unverified touch or display")


def profile(data, version, stage):
    mode, allow_panel_stop = profile_options(data, stage)
    if (
        not version
        or not re.fullmatch(r"[0-9][0-9A-Za-z.+:~-]{1,63}", version)
        or data.get("firmware") != version
    ):
        raise ValueError("Unverified firmware")
    # Exclusive grabs consume stock STOP touches. The opt-in selects the overlay STOP instead.
    if not allow_panel_stop and data.get("emergency_route_verified") is not True:
        raise ValueError("Unverified access to stock emergency controls")
    if stage == "local-test" and mode != "continuous":
        raise ValueError("Local trial requires a qualified continuous profile")
    if mode == "continuous" and (
        stage not in ("daemon", "local-test")
        or (not allow_panel_stop and data.get("active_states_verified") is not True)
    ):
        raise ValueError("Continuous operation has not been qualified")
    if stage == "poc":
        return data
    validate_matrix(data["matrix"])
    if (
        type(data["plane"]) is not int
        or not 0 < data["plane"] < 2**32
        or data["input_verified"] is not True
        or (stage != "display-test" and data["overlay_verified"] is not True)
    ):
        raise ValueError("Unverified touch or display")
    return data
