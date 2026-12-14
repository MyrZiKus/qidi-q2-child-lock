"""Replace only files owned by an inactive, managed Q2 installation."""

import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from qidi_child_lock import config, language

APP = Path("/opt/qidi-child-lock")
MODULES = APP / "qidi_child_lock"
CLI = Path("/usr/local/bin/qidi-child-lock")
UNIT = Path("/etc/systemd/system/qidi-child-lock.service")
UNKNOWN = "Refusing unknown installation"
BAD_BACKUP = "Missing or invalid backup"
RECOVERY = "Recovery required"
MAX_SIZE = 1024 * 1024
# Empty markers were written by the original installer. Never infer ownership
# of extra Python files from their presence on disk.
LEGACY = "__init__ art cli config display manager owner panel runtime safety status stop touch ui"
PREFIX = "src/qidi_child_lock/"
LANGUAGE_MODULE = PREFIX + "language.py"


def trusted(path, directory=False, private=False):
    info = path.lstat()
    right_type = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if (
        not right_type
        or info.st_uid != os.geteuid()
        or info.st_mode & (0o077 if private else 0o022)
        or (not directory and (info.st_nlink != 1 or info.st_size > MAX_SIZE))
        or path.resolve() != path
    ):
        raise ValueError(UNKNOWN)


def read_file(path, private=False):
    trusted(path, private=private)
    return path.read_bytes().decode("utf-8")


def sync_dir(directory):
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, data, mode):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data if isinstance(data, bytes) else data.encode("utf-8"))
            handle.flush()
            os.fchmod(handle.fileno(), mode)
            os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    sync_dir(path.parent)


def paths_for(marker):
    if not isinstance(marker, str) or len(marker) > 8192:
        raise ValueError(UNKNOWN)
    names = LEGACY.split() if marker == "" else marker.splitlines()
    if (
        not {"__init__", "config"}.issubset(names)
        or len(set(names)) != len(names)
        or not all(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,62}", n) for n in names)
    ):
        raise ValueError(UNKNOWN)
    paths = {
        "scripts/qidi-child-lock": (CLI, 0o755),
        "service/qidi-child-lock.service": (UNIT, 0o644),
    }
    for name in sorted(names):
        paths[PREFIX + name + ".py"] = (MODULES / (name + ".py"), 0o644)
    return paths


def package_marker(root):
    return "".join(p.stem + "\n" for p in sorted((root / PREFIX).glob("*.py")))


def program_paths(root):
    marker = package_marker(root)
    if not marker:
        raise ValueError(UNKNOWN)
    return paths_for(marker)


def directories():
    for folder in (APP, MODULES, config.ROOT):
        trusted(folder, directory=True, private=True)
    for folder in (CLI.parent, UNIT.parent):
        trusted(folder, directory=True)
    trusted(APP / ".managed", private=True)


def layout(root):
    directories()
    paths = paths_for(read_file(APP / ".managed", private=True))
    expected = {path for path, _ in paths.values() if path.parent == MODULES}
    actual = set(MODULES.glob("*.py"))
    if actual - expected:
        raise ValueError(UNKNOWN)
    if expected - actual:
        raise FileNotFoundError(UNKNOWN)
    return paths


def installed(paths):
    files = {}
    for name, (path, mode) in paths.items():
        data = read_file(path)
        if stat.S_IMODE(path.stat().st_mode) != mode:
            raise ValueError(UNKNOWN)
        files[name] = data
    return files


def private_text(path):
    if not path.exists() and not path.is_symlink():
        return None
    data = read_file(path, private=True)
    if len(data.encode()) > 4096 or not isinstance(json.loads(data), dict):
        raise ValueError(UNKNOWN)
    return data


def preset(root):
    raw = private_text(config.PROFILE)
    if raw is None:
        return None
    stop = json.loads(raw).get("stop_button", False)
    if type(stop) is not bool:
        raise ValueError(UNKNOWN)
    name = "profile.stop.example.json" if stop else "profile.example.json"
    return (root / "config" / name).read_text(encoding="utf-8")


def rollback_profile(raw):
    # Preserve the old schema and calibration, but never carry approvals to
    # another release or reinstate the continuous-mode opt-in.
    if raw is None:
        return None
    profile = json.loads(raw)
    for key in profile:
        if key.endswith("_verified") or key == "allow_continuous_with_panel_stop":
            profile[key] = False
    if "firmware" in profile:
        profile["firmware"] = "UNVERIFIED"
    if "mode" in profile:
        profile["mode"] = "cold-idle"
    return json.dumps(profile) + "\n"


def preferences(raw):
    # Stable v1 fields. Do not execute backed-up code or apply the incoming
    # release's validator to settings destined for the older program.
    cfg = json.loads(raw)
    if (
        type(cfg.get("auto")) is not bool
        or type(cfg.get("timeout")) is not int
        or not 1 <= cfg["timeout"] <= 86400
        or not {"salt", "digest"} <= cfg.keys()
    ):
        raise ValueError(UNKNOWN)
    if cfg["auto"] or cfg["salt"] is not None or cfg["digest"] is not None:
        for key, size in (("salt", 32), ("digest", 64)):
            if not isinstance(cfg[key], str) or not re.fullmatch("[0-9a-f]{%d}" % size, cfg[key]):
                raise ValueError(UNKNOWN)
    return {k: cfg[k] for k in ("timeout", "auto", "salt", "digest")}


def rollback_settings(saved, live):
    if live is None:
        if saved is not None:
            raise ValueError(UNKNOWN)
        return None
    restored = {} if saved is None else json.loads(saved)
    restored.update(preferences(live))
    return live if restored == json.loads(live) else json.dumps(restored) + "\n"


def snapshot(record):
    body = json.dumps(record, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(body.encode()).hexdigest()
    return json.dumps({"sha256": digest, "state": record}, sort_keys=True, ensure_ascii=False)


def load_backup(path):
    try:
        data = read_file(path, private=True)
        record = json.loads(data)["state"]
        if (
            not isinstance(record, dict)
            or record.keys() - {"language_hex"}
            != {"action", "files", "marker", "target", "profile", "settings"}
            or record["action"] not in ("update", "rollback")
            or (path.name == ".previous.json" and record["action"] != "update")
            or snapshot(record) != data
        ):
            raise ValueError()
        target = paths_for(record["target"])
        files = record["files"]
        if (
            not isinstance(files, dict)
            or files.keys() != paths_for(record["marker"]).keys()
            or not all(isinstance(value, str) for value in files.values())
        ):
            raise ValueError()
        for key in ("profile", "settings"):
            raw = record[key]
            if raw is not None and (
                not isinstance(raw, str)
                or len(raw.encode()) > 4096
                or not isinstance(json.loads(raw), dict)
            ):
                raise ValueError()
        if "language_hex" in record and (
            path.name != ".pending.json"
            or record["action"] != "rollback"
            or LANGUAGE_MODULE not in files
            or LANGUAGE_MODULE in target
            or not isinstance(record["language_hex"], str)
            or not re.fullmatch(r"(?:[a-f0-9]{2}){0,4096}", record["language_hex"])
        ):
            raise ValueError()
        return record
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        raise ValueError(BAD_BACKUP) from None


def write_journal(pending, record):
    data = snapshot(record)
    if len(data.encode()) > MAX_SIZE:
        raise ValueError(BAD_BACKUP)
    try:
        atomic_write(pending, data, 0o600)
        if load_backup(pending) != record:
            raise ValueError(BAD_BACKUP)
    except (ValueError, OSError):
        pending.unlink(missing_ok=True)
        raise ValueError(BAD_BACKUP) from None


def set_private(path, raw):
    if private_text(path) == raw:
        return
    if raw is None:
        path.unlink()
        sync_dir(path.parent)
    else:
        atomic_write(path, raw, 0o600)
    if private_text(path) != raw:
        raise ValueError("Settings verification failed")


def apply(root, record, other, require_inactive):
    paths = paths_for(record["marker"])
    allowed = {p for p, _ in (*paths.values(), *paths_for(other).values())}
    actual = set(MODULES.glob("*.py"))
    if actual - allowed:
        raise ValueError(UNKNOWN)
    for path in actual:
        trusted(path)
    for name, (path, mode) in paths.items():
        data = record["files"][name]
        if path.is_symlink():
            raise ValueError(UNKNOWN)
        if not path.exists() or read_file(path) != data:
            atomic_write(path, data, mode)
    for obsolete in actual - {p for p, _ in paths.values()}:
        obsolete.unlink()
        sync_dir(MODULES)
    if read_file(APP / ".managed", private=True) != record["marker"]:
        atomic_write(APP / ".managed", record["marker"], 0o600)
    if installed(layout(root)) != record["files"]:
        raise ValueError("File verification failed")
    if record.get("action") != "update":
        set_private(config.CONFIG, record["settings"])
    set_private(config.PROFILE, record["profile"])
    if "language_hex" in record:
        # A failed or interrupted downgrade must restore even a malformed preference.
        path = language.path()
        if path.exists() or path.is_symlink():
            trusted(path, private=True)
        raw = bytes.fromhex(record["language_hex"])
        if not path.exists() or path.read_bytes() != raw:
            atomic_write(path, raw, 0o600)
        if path.read_bytes() != raw:
            raise ValueError("Language recovery failed")
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    require_inactive()


@contextmanager
def panel_lock():
    import fcntl

    fd = os.open(config.ROOT, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Unexpected service state") from None
        yield fd
    finally:
        os.close(fd)


def perform(root, action, check_idle, require_inactive):
    require_inactive()
    try:
        directories()
    except OSError:
        raise ValueError(UNKNOWN) from None
    with panel_lock():
        replace(root, action, check_idle, require_inactive)


def replace(root, action, check_idle, require_inactive):
    pending = APP / ".pending.json"
    previous = APP / ".previous.json"
    recovering = pending.exists() or pending.is_symlink()
    if recovering and action != "rollback":
        raise ValueError(RECOVERY)
    if previous.is_symlink() or (previous.exists() and not previous.is_file()):
        raise ValueError(BAD_BACKUP)
    if recovering:
        journal = load_backup(pending)
        target = journal.copy()
    else:
        try:
            current = installed(layout(root))
        except OSError:
            raise ValueError(UNKNOWN) from None
        marker = read_file(APP / ".managed", private=True)
        settings = private_text(config.CONFIG)
        profile = private_text(config.PROFILE)
        archived = settings
        if action == "update":
            if settings is not None:
                prefs = config.validate(json.loads(settings))
                preferences(settings)
                archived = json.dumps(
                    {k: v for k, v in prefs.items() if k not in ("salt", "digest")}
                )
            target = dict(
                action="update",
                marker=package_marker(root),
                settings=settings,
                profile=preset(root),
                files={
                    name: (root / name).read_text(encoding="utf-8") for name in program_paths(root)
                },
            )
        elif action == "rollback":
            target = load_backup(previous)
            target["action"] = "rollback"
            target["profile"] = rollback_profile(target["profile"])
            target["settings"] = rollback_settings(target["settings"], settings)
        else:
            raise ValueError("Unknown request")
        journal = dict(
            action=action,
            files=current,
            marker=marker,
            target=target["marker"],
            profile=profile,
            settings=archived,
        )
        # A Russian-only uninstaller cannot remove language.json. Keep its exact
        # bytes only in the pending rollback journal until the downgrade commits.
        if (
            action == "rollback"
            and LANGUAGE_MODULE in current
            and LANGUAGE_MODULE not in target["files"]
        ):
            path = language.path()
            if path.exists() or path.is_symlink():
                trusted(path, private=True)
                raw = path.read_bytes()
                if len(raw) > 4096:
                    raise ValueError(UNKNOWN)
                journal["language_hex"] = raw.hex()

    subprocess.run(["/bin/sh", "scripts/install.sh", "--check-update"], cwd=root, check=True)
    if not recovering and target["files"] == current:
        print("Already up to date. No files changed.")
        return
    check_idle()
    require_inactive()
    if not recovering:
        write_journal(pending, journal)
    try:
        apply(root, target, journal["target"] if recovering else marker, require_inactive)
        if action == "update":
            os.replace(pending, previous)
        else:
            if not recovering and "language_hex" in journal:
                language.path().unlink()
                sync_dir(config.ROOT)
            pending.unlink()
    except Exception:
        if recovering:
            raise ValueError(RECOVERY) from None
        try:
            apply(root, journal, journal["target"], require_inactive)
            pending.unlink()
            sync_dir(APP)
        except Exception:
            raise ValueError(RECOVERY) from None
        raise ValueError("Previous files restored") from None
    sync_dir(APP)
    if action == "rollback" and not recovering:
        # Never rotate the displaced newer program into the rollback slot.
        previous.unlink()
        sync_dir(APP)
    print(f"Verified {len(target['files'])} files. Service inactive and disabled.")
