"""Desktop entry point for Windows, Linux and macOS. Uses the system OpenSSH client."""

import argparse
import hashlib
import json
import re
import secrets
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = (
    Path(sys._MEIPASS).resolve()
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[1]
)


def read_version(root):
    path = root / "VERSION"
    if path.is_symlink() or path.resolve() != root.resolve() / "VERSION":
        raise ValueError("Unexpected version path")
    version = path.read_text(encoding="ascii").rstrip("\r\n")
    number = r"(?:0|[1-9][0-9]*)"
    if len(version) > 32 or not re.fullmatch(
        rf"{number}\.{number}\.{number}(?:(?:a|b|rc){number})?", version
    ):
        raise ValueError("Invalid release version")
    return version


VERSION = read_version(ROOT)
ARCHIVE_NAME = f"qidi-q2-child-lock-{VERSION}"
WINDOWS_NAME = f"QidiChildLock-{VERSION}-Windows"
MODULES = (ROOT / "config/modules.txt").read_text(encoding="ascii").splitlines()
if (
    len(MODULES) != len(set(MODULES))
    or not {"config", "__init__"}.issubset(MODULES)
    or not all(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,62}", name) for name in MODULES)
):
    raise ValueError("Invalid module manifest")
FILES = (
    "config/modules.txt",
    "desktop/recovery.py",
    "desktop/firmware.py",
    "desktop/diagnostics.py",
    "desktop/inspection.py",
    "desktop/maintenance.py",
    "scripts/diagnose.sh",
    "scripts/install.sh",
    "scripts/uninstall.sh",
    "scripts/qidi-child-lock",
    "service/qidi-child-lock.service",
    "config/profile.example.json",
    "config/profile.stop.example.json",
    *(f"src/qidi_child_lock/{module}.py" for module in MODULES),
)
ACTIONS = ("preview", "diagnose", "check", "install", "remove", "update", "rollback")


def bundle(root=ROOT):
    data = {}
    for name in FILES:
        path = root / name
        if path.is_symlink() or path.resolve() != root.resolve() / name:
            raise ValueError(f"Unexpected link in package: {name}")
        data[name] = path.read_text(encoding="utf-8")
    return json.dumps(data, sort_keys=True, ensure_ascii=True).encode("ascii")


def destination(host, user, port):
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]{0,31}", user):
        raise ValueError("Invalid SSH user")
    if len(host) > 253 or not all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in host.split(".")
    ):
        raise ValueError("Enter only a DNS name or IPv4 address")
    if not 1 <= port <= 65535:
        raise ValueError("Invalid SSH port")
    return f"{user}@{host}"


def deploy(host, user, port, action, with_stop=False):
    target = destination(host, user, port)
    if action not in ACTIONS[1:] or (with_stop and action != "install"):
        raise ValueError("Invalid installation action")
    ssh = shutil.which("ssh")
    if not ssh:
        raise ValueError("Install the OpenSSH client first")
    options = [
        ssh,
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ForwardAgent=no",
        "-p",
        str(port),
    ]
    payload = bundle()
    digest = hashlib.sha256(payload).hexdigest()
    runner = (ROOT / "desktop" / "on_q2.py").read_text(encoding="utf-8")
    path = "/tmp/q2-child-lock-" + secrets.token_hex(16)
    variant = "stop" if with_stop else "standard"
    # The unprivileged shell opens the file. The privileged helper verifies
    # every byte before unpacking it in a separate private directory.
    command = shlex.join(["/usr/bin/python3", "-IB", "-c", runner, digest, action, variant])
    upload = f"umask 077; set -C; cat > {path}"
    run = f"trap 'rm -f -- {path}' EXIT; sudo -- {command} < {path}"
    print(f"{action}. OpenSSH may prompt twice. sudo may also prompt.", flush=True)
    subprocess.run([*options, "-T", target, upload], input=payload, check=True)
    subprocess.run([*options, "-t", target, run], check=True)


def main(argv=None):
    if sys.version_info < (3, 9):
        sys.exit("Install Python 3.9 or later.")
    parser = argparse.ArgumentParser(
        description="QIDI Q2 Child Lock / experimental · inactive install"
    )
    parser.add_argument("--version", action="version", version=f"QIDI Q2 Child Lock {VERSION}")
    parser.add_argument("action", nargs="?", choices=ACTIONS)
    parser.add_argument("--cli", action="store_true", help="Open the console menu on Windows")
    parser.add_argument("--host", help="Q2 IPv4 address or host name")
    parser.add_argument("--user", default="mks")
    parser.add_argument("--port", default=22, type=int)
    parser.add_argument(
        "--with-stop",
        action="store_true",
        help="Add a printing-only STOP with a two-second hold (preview or install)",
    )
    args = parser.parse_args(argv)
    interactive = args.action is None
    if interactive:
        print(
            "1  Offline preview\n2  Diagnostic report\n3  Check display and touch capabilities\n4  Install inactive\n5  Remove including PIN and backups\n6  Update inactive installation\n7  Roll back to previous files"
        )
        answer = input("Select [1]: ").strip() or "1"
        if answer not in {str(i) for i in range(1, len(ACTIONS) + 1)}:
            return 2
        args.action = ACTIONS[int(answer) - 1]
        if args.action in ("preview", "install") and not args.with_stop:
            args.with_stop = (
                input("Include STOP only while printing (two-second hold)? [y/N] ").strip().lower()
                == "y"
            )
    if args.with_stop and args.action not in ("preview", "install"):
        parser.error("--with-stop is only for preview or install")
    if args.action == "preview":
        return subprocess.call(
            [sys.executable, str(ROOT / "demo/preview.pyw")]
            + (["--with-stop"] if args.with_stop else [])
        )
    host = args.host or input("Printer IPv4 address or host name: ").strip()
    if interactive:
        args.user = input(f"SSH user [{args.user}]: ").strip() or args.user
    target = destination(host, args.user, args.port)
    if args.action in ("install", "remove", "check", "update", "rollback"):
        print("Use a cold, idle, supervised Q2. Prevent remote starts. Never run during a job.")
        if args.action == "remove":
            print("Removes the service, local profile, PIN verifier and backups.")
        elif args.action in ("update", "rollback"):
            print(
                "Requires inactive, disabled service. Keep current PIN and delay. Reset hardware approvals."
            )
            print("Update replaces the previous backup. Successful rollback consumes it.")
        elif args.action == "install":
            print("Install inactive. STOP preset:", args.with_stop)
        phrase = args.action.upper()
        if input(f"Type {phrase} to proceed on {target}: ").strip() != phrase:
            print("Cancelled before connection.")
            return 2
    deploy(host, args.user, args.port, args.action, args.with_stop)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        sys.exit(
            f"SSH or remote operation failed (exit {error.returncode}). Check the host key and the messages above."
        )
    except (ValueError, OSError) as error:
        sys.exit(str(error))
    except (EOFError, KeyboardInterrupt):
        sys.exit("Cancelled.")
