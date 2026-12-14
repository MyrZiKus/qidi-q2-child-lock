"""Q2-only offline replacement of a managed, disabled installation."""

import hashlib
import json
import os
import stat
import subprocess
import tempfile
from pathlib import Path

from qidi_child_lock import config

APP = Path("/opt/qidi-child-lock")
MODULES = APP / "qidi_child_lock"
CLI = Path("/usr/local/bin/qidi-child-lock")
UNIT = Path("/etc/systemd/system/qidi-child-lock.service")
UNKNOWN = "Refusing unknown installation"
BAD_BACKUP = "Missing or invalid backup"
RECOVERY = "Recovery required"
MAX_SIZE = 1024 * 1024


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
            handle.write(data.encode("utf-8"))
            handle.flush()
            os.fchmod(handle.fileno(), mode)
            os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    sync_dir(path.parent)


def snapshot(files):
    body = json.dumps(files, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(body.encode()).hexdigest()
    return json.dumps({"sha256": digest, "files": files}, sort_keys=True, ensure_ascii=False)


def load_backup(path, names):
    try:
        data = read_file(path, private=True)
        files = json.loads(data)["files"]
        if (
            not isinstance(files, dict)
            or files.keys() != names
            or not all(isinstance(value, str) and value for value in files.values())
            or snapshot(files) != data
        ):
            raise ValueError()
        return files
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise ValueError(BAD_BACKUP) from None


def layout(root):
    # All target paths and modes come from the trusted installer, never a backup.
    for folder in (APP, MODULES, config.ROOT):
        trusted(folder, directory=True, private=True)
    for folder in (CLI.parent, UNIT.parent):
        trusted(folder, directory=True)
    trusted(APP / ".managed", private=True)
    paths = {
        "scripts/qidi-child-lock": (CLI, 0o755),
        "service/qidi-child-lock.service": (UNIT, 0o644),
    }
    sources = root / "src/qidi_child_lock"
    modules = {p.name for p in sources.glob("*.py")}
    if not modules or modules != {p.name for p in MODULES.glob("*.py")}:
        raise ValueError(UNKNOWN)
    for name in sorted(modules):
        paths["src/qidi_child_lock/" + name] = (MODULES / name, 0o644)
    return paths


def installed(paths):
    files = {}
    for name, (path, mode) in paths.items():
        data = read_file(path)
        if not data or stat.S_IMODE(path.stat().st_mode) != mode:
            raise ValueError(UNKNOWN)
        files[name] = data
    return files


def preset(root):
    # Keep only the screen choice. Never reuse calibration or hardware approvals.
    if not config.PROFILE.exists() and not config.PROFILE.is_symlink():
        return None
    profile = config.read(config.PROFILE)
    if not isinstance(profile, dict) or type(profile.get("stop_button", False)) is not bool:
        raise ValueError(UNKNOWN)
    name = "profile.stop.example.json" if profile.get("stop_button") else "profile.example.json"
    return (root / "config" / name).read_text(encoding="utf-8")


def apply(paths, files, require_inactive):
    for name, (path, mode) in paths.items():
        if read_file(path) != files[name]:
            atomic_write(path, files[name], mode)
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    require_inactive()
    if installed(paths) != files:
        raise ValueError("File verification failed")


def perform(root, action, check_idle, require_inactive):
    import fcntl

    require_inactive()
    try:
        paths = layout(root)
        current = installed(paths)
    except OSError:
        raise ValueError(UNKNOWN) from None
    # The guard holds the same directory lock while it owns the panel.
    fd = os.open(config.ROOT, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Unexpected service state") from None
        replace(root, action, check_idle, require_inactive, paths, current)
    finally:
        os.close(fd)


def replace(root, action, check_idle, require_inactive, paths, current):
    pending = APP / ".pending.json"
    previous = APP / ".previous.json"
    recovering = pending.exists() or pending.is_symlink()
    if recovering and action != "rollback":
        raise ValueError(RECOVERY)
    if previous.is_symlink() or (previous.exists() and not previous.is_file()):
        raise ValueError(BAD_BACKUP)
    if config.CONFIG.exists() or config.CONFIG.is_symlink():
        config.validate(config.read(config.CONFIG))
    profile = preset(root)
    if action == "rollback":
        target = load_backup(pending if recovering else previous, paths.keys())
    elif action == "update":
        target = {name: (root / name).read_text(encoding="utf-8") for name in paths}
    else:
        raise ValueError("Unknown request")

    subprocess.run(["/bin/sh", "scripts/install.sh", "--check-update"], cwd=root, check=True)
    if target == current and not recovering:
        print("Already up to date. No files changed.")
        return
    check_idle()
    require_inactive()
    if not recovering:
        # Keep the last known good backup until the new files pass verification.
        data = snapshot(current)
        if len(data.encode()) > MAX_SIZE:
            raise ValueError(BAD_BACKUP)
        try:
            atomic_write(pending, data, 0o600)
            if load_backup(pending, paths.keys()) != current:
                raise ValueError(BAD_BACKUP)
        except (OSError, ValueError):
            # Nothing has been replaced yet. Do not block a future update.
            pending.unlink(missing_ok=True)
            raise ValueError(BAD_BACKUP) from None

    try:
        if profile is not None:
            atomic_write(config.PROFILE, profile, 0o600)
            if read_file(config.PROFILE, private=True) != profile:
                raise ValueError("Profile verification failed")
        apply(paths, target, require_inactive)
        if recovering:
            pending.unlink()
        else:
            os.replace(pending, previous)
    except Exception:
        if recovering:
            raise ValueError(RECOVERY) from None
        try:
            apply(paths, current, require_inactive)
            pending.unlink()
            sync_dir(APP)
        except Exception:
            raise ValueError(RECOVERY) from None
        raise ValueError("Previous files restored") from None
    sync_dir(APP)
    print(
        f"Verified {len(paths)} files. Service inactive and disabled. Requalify before activation."
    )
