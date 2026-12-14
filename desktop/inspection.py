"""Q2 read-only metadata collection. Never import code from the installation."""

import platform
import re
import subprocess
from pathlib import Path

import diagnostics
import maintenance as m

from qidi_child_lock import config, language, touch

SYS = Path("/sys/class")
INVALID = (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError)


def query(*args):
    try:
        return subprocess.check_output(
            args, text=True, timeout=3, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return ""


def service(name):
    data = query(
        "systemctl",
        "show",
        "--no-pager",
        "-p",
        "LoadState",
        "-p",
        "ActiveState",
        "-p",
        "UnitFileState",
        name + ".service",
    )
    fields = dict(line.split("=", 1) for line in data.splitlines() if "=" in line)
    if fields.get("LoadState") == "not-found":
        return "absent", "absent"
    if fields.get("LoadState") != "loaded":
        return "unknown", "unknown"
    state = fields.get("ActiveState")
    startup = fields.get("UnitFileState")
    return (
        state if state in ("active", "inactive", "failed") else "unknown",
        startup if startup in ("enabled", "disabled") else "unknown",
    )


def files(root, report):
    try:
        paths = (m.APP, config.ROOT, m.CLI, m.UNIT)
        if not any(path.exists() or path.is_symlink() for path in paths):
            report.update(
                files="absent",
                pin="unset",
                language="absent",
                profile="absent",
                settings="absent",
                backup="absent",
                pending="absent",
            )
            return
        layout = m.layout(root)
        current = m.installed(layout)
        report["language"] = (
            language.preference() if m.PREFIX + "language.py" in current else "legacy_ru"
        )
        report["files"] = (
            "same"
            if layout.keys() == m.program_paths(root).keys()
            and all(
                (root / name).read_text(encoding="utf-8") == data for name, data in current.items()
            )
            else "other"
        )
    except FileNotFoundError:
        report["files"] = "partial"
    except INVALID:
        report["files"] = "unsafe"


def backups(report):
    # An interrupted upgrade may leave a readable backup but an incomplete layout.
    # Validate each backup against its own protected module manifest.
    try:
        m.trusted(m.APP, directory=True, private=True)
        m.trusted(m.APP / ".managed", private=True)
    except INVALID:
        return

    for key in ("previous", "pending"):
        path = m.APP / ("." + key + ".json")
        field = "backup" if key == "previous" else key
        try:
            if not path.exists() and not path.is_symlink():
                report[field] = "absent"
            else:
                m.load_backup(path)
                report[field] = "valid"
        except INVALID:
            report[field] = "unsafe"


def profile_state(profile, firmware):
    mode, panel_stop = config.profile_options(profile, "daemon")
    config.validate_matrix(profile["matrix"])
    plane = profile["plane"]
    if type(plane) is not int or not 0 <= plane < 2**32:
        raise ValueError("Invalid plane")
    for key, value in profile.items():
        if key.endswith("_verified") and type(value) is not bool:
            raise ValueError("Invalid verification flag")
    required = ["input_verified", "overlay_verified"]
    if not panel_stop:
        required.append("emergency_route_verified")
        if mode == "continuous":
            required.append("active_states_verified")
    pending = [key for key in required if profile[key] is False]
    expected = profile["firmware"]
    if expected == "UNVERIFIED":
        return "unverified"
    if not diagnostics.firmware_version(expected):
        raise ValueError("Invalid firmware version")
    if not firmware:
        return "unknown"
    if firmware != expected:
        return "mismatch"
    if pending or plane == 0:
        return "qualifying"
    config.profile(profile, firmware, "daemon")
    return "matched"


def settings(report, firmware):
    try:
        m.trusted(config.ROOT, directory=True, private=True)
    except FileNotFoundError:
        report.update(settings="absent", profile="absent", pin="unset")
        return
    except INVALID:
        report.update(settings="unsafe", profile="unsafe")
        return
    try:
        m.trusted(config.CONFIG, private=True)
        cfg = config.validate(config.read(config.CONFIG))
        report.update(settings="valid", pin="configured" if cfg["digest"] else "unset")
    except FileNotFoundError:
        report.update(settings="absent", pin="unset")
    except INVALID:
        report["settings"] = "unsafe"
    try:
        m.trusted(config.PROFILE, private=True)
        profile = config.read(config.PROFILE)
        report["profile"] = profile_state(profile, firmware)
        expected = profile["firmware"]
        if diagnostics.allowed("expected", expected):
            report["expected"] = expected
    except FileNotFoundError:
        report["profile"] = "absent"
    except INVALID:
        report["profile"] = "unsafe"


def hardware(report):
    try:
        touch.discover(SYS / "input")
        report["touch"] = "found"
    except ValueError:
        report["touch"] = "unsupported"
    except OSError:
        pass
    try:
        (fb,) = (SYS / "graphics").glob("fb[0-9]*")
        width, height = map(int, (fb / "virtual_size").read_text().split(","))
        matches = (
            (fb / "name").read_text().strip() == "rockchipdrmfb"
            and (fb / "bits_per_pixel").read_text().strip() == "32"
            and width == 480
            and height >= 272
        )
        report["display"] = "found" if matches else "unsupported"
    except ValueError:
        report["display"] = "unsupported"
    except OSError:
        pass


def collect(root, *, for_backup=False):
    report = dict.fromkeys(diagnostics.FIELDS, "unknown")
    package = query("dpkg-query", "-W", "-f=${Status} ${Version}", "qd-q2-system")
    prefix = "install ok installed "
    firmware = package[len(prefix) :] if package.startswith(prefix) else ""
    if diagnostics.firmware_version(firmware) and (
        for_backup or diagnostics.allowed("firmware", firmware)
    ):
        report["firmware"] = firmware
    report["arch"] = "aarch64" if platform.machine() == "aarch64" else "unsupported"
    kernel = re.match(r"[0-9]+\.[0-9]+\.[0-9]+", platform.release())
    if kernel and diagnostics.allowed("kernel", kernel[0]):
        report["kernel"] = kernel[0]
    if diagnostics.allowed("python", platform.python_version()):
        report["python"] = platform.python_version()
    report["guard"], report["startup"] = service("qidi-child-lock")
    for field, name in [
        ("client", "qidi-client"),
        ("moonraker", "moonraker"),
        ("klipper", "klipper"),
    ]:
        report[field] = service(name)[0]
    hardware(report)
    files(root, report)
    if report["files"] != "absent":
        backups(report)
        settings(report, firmware)
    return report
