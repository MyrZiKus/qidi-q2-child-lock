"""Windows installer backend. All SSH work runs outside the Tk event loop."""

import base64
import hashlib
import json
import re
import secrets
import shlex
import socket
import sys
import threading
import time
from pathlib import Path
from typing import NamedTuple, Optional

import diagnostics
import recovery
import setup_q2
from on_q2 import READY_ACTIONS

sys.path.insert(0, str(setup_q2.ROOT / "src"))
from qidi_child_lock import config  # noqa: E402

VERSION = setup_q2.VERSION
ACTIONS = (
    "diagnose",
    "check",
    "install",
    "settings",
    "language",
    "remove",
    "update",
    "rollback",
    "prepare",
    "backup",
    "enable_boot",
    "disable_boot",
)


class Problem(Exception):
    """Only finite, local message keys cross the boundary into the UI."""


class ActionResult(NamedTuple):
    status: str
    detail: str
    next_step: Optional[str] = None


class Guide:
    """Keep the conversation on a single authenticated channel and in strict order."""

    def __init__(self, ask):
        self.ask = ask
        self.stages = iter(("targets", "keys", "save"))
        self.info = None
        self.mode = None

    def reply(self, line):
        fields = line.decode("ascii", "replace").split()
        if len(fields) != 5 or fields[0] != "Q2-GUIDE":
            raise Problem("unconfirmed")
        _, stage, version, plane, start = fields
        info = version, plane, start
        if (
            stage != next(self.stages, None)
            or not diagnostics.firmware_version(version)
            or not re.fullmatch("[1-9][0-9]{0,9}", plane)
            or int(plane) >= 2**32
            or start not in ("auto", "manual", "off")
            or self.info not in (None, info)
        ):
            raise Problem("unconfirmed")
        self.info = info
        answer = self.ask(stage, *info)
        if answer is None:
            raise Problem("cancelled")
        if stage == "save" and answer in ("panel", "stock"):
            self.mode = answer
        elif stage == "save" or answer != stage:
            raise Problem("unconfirmed")
        return (answer + "\n").encode()

    def result(self, log):
        if not self.mode or log.splitlines() != [
            f"Q2-QUALIFIED {self.mode} {self.info[2]}",
            "Q2-DONE",
        ]:
            raise Problem("unconfirmed")
        return ActionResult("qualified_" + self.info[2] + "_ok", "")


def settings_for(action, timeout, pin, repeat):
    if action not in ("install", "settings"):
        return None
    if timeout and (not re.fullmatch("[0-9]{1,5}", timeout) or not 1 <= int(timeout) <= 86400):
        raise Problem("timeout_error")
    if pin != repeat or (pin and not re.fullmatch("[0-9]{4}", pin)):
        raise Problem("pin_error")
    if action == "settings" and not timeout and not pin:
        raise Problem("no_changes")
    default = config.DEFAULT["timeout"] if action == "install" else None
    cfg = dict(config.DEFAULT, timeout=int(timeout) if timeout else default)
    return config.change_pin(cfg, pin) if pin else cfg


def validate(host, user, port, password, sudo):
    try:
        if not re.fullmatch("[0-9]{1,5}", port):
            raise ValueError()
        setup_q2.destination(host, user, int(port))
    except ValueError:
        raise Problem("address_error") from None
    if any(c in password + sudo for c in "\r\n\0"):
        raise Problem("auth")
    return int(port)


def fingerprint(key):
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")


class SessionKeys:
    """Remember independently confirmed unknown keys in memory for this window."""

    def __init__(self):
        self.keys = {}

    def verify(self, name, key, confirm):
        value = fingerprint(key)
        if name in self.keys:
            if self.keys[name] != value:
                raise Problem("changed")
        elif not confirm(name, key.get_name(), value):
            raise Problem("cancelled")
        self.keys[name] = value


def failure(log):
    for needle, reason in [
        ("Panel trial incomplete", "trial_failed"),
        ("Panel session expired", "trial_expired"),
        ("Panel environment changed", "trial_changed"),
        ("Panel write failed", "trial_write"),
        ("Updated but startup unconfirmed", "update_boot_unknown"),
        ("Startup unconfirmed", "startup_unknown"),
        ("Startup cancelled", "startup_failed"),
        ("Stop unconfirmed", "stop_unknown"),
        ("Startup requires a PIN", "boot_pin"),
        ("Startup requires matching files", "boot_update"),
        ("Preparation incomplete", "prepare_incomplete"),
        ("Recovery settings changed", "prepare_changed"),
        ("Invalid recovery settings", "prepare_invalid"),
        ("Setup already running", "setup_busy"),
        ("Missing or invalid backup", "backup_error"),
        ("Previous files restored", "restored"),
        ("Recovery required", "recovery"),
        ("Installed, inactive", "partial"),
        ("Screen language requires an update", "language_update"),
        ("Ineligible printer state", "cold"),
        ("No current Moonraker", "cold"),
        ("Already exists", "exists"),
        ("Existing unit", "exists"),
        ("Unexpected service state", "active"),
        ("Child Lock is not installed", "not_installed"),
        ("Refusing unknown installation", "unknown_install"),
        ("Stock service required", "client"),
        ("Unsupported Q2 firmware version format", "firmware_format"),
        ("Q2 firmware package missing", "firmware_missing"),
        ("Requires Q2", "platform"),
        ("Requires root", "platform"),
        ("qd-q2-system", "platform"),
        ("dpkg-query", "platform"),
        ("preflight", "probe"),
        ("scripts/uninstall.sh", "remove_error"),
        ("scripts/install.sh", "probe"),
    ]:
        if needle in log:
            return reason
    return "remote"


def summarize(log):
    # Only public, bounded hardware fields. Never echo arbitrary remote text.
    rows = []
    for line in log.splitlines():
        if re.fullmatch(
            r"(?:Kernel/CPU: |qd-q2-system |libdrm2 |systemd |Python |Touch /dev/input/|"
            r"CRTC |/sys/class/graphics/|rockchipdrmfb|480,|Verified [0-9]+ files\.)"
            r"[a-zA-Z0-9 ._:,~/+\[\]-]{0,112}",
            line,
        ):
            rows.append(line)
    return "\n".join(rows[:15])


def exchange(
    channel, action, variant, settings, sudo_password, *, screen=None, startup=False, guide=None
):
    if (
        action == "backup"
        or action not in (*ACTIONS, "snapshot", "hardware")
        or (action == "hardware") != (guide is not None)
        or variant not in ("standard", "stop")
    ):
        raise Problem("remote")
    if (action in ("settings", "install", "prepare")) != (settings is not None):
        raise Problem("remote")
    if startup is None and action != "update":
        raise Problem("remote")
    if startup and action != "update" and (action != "install" or not settings.get("digest")):
        raise Problem("need_pin")
    if screen is not None or action == "language":
        if action not in ("language", "install") or screen not in ("ru", "en"):
            raise Problem("remote")
    if action == "prepare":
        recovery.validate(settings)
    elif settings is not None:
        check = settings
        if action == "settings" and settings["timeout"] is None:
            check = dict(settings, timeout=config.DEFAULT["timeout"])
        if config.validate(check)["auto"]:
            raise Problem("remote")
    payload = setup_q2.bundle()
    if len(payload) >= 512 * 1024:
        raise Problem("package")
    runner = (setup_q2.ROOT / "desktop/on_q2.py").read_text(encoding="utf-8")
    prompt = "Q2-SUDO-" + secrets.token_hex(12)
    cmd = shlex.join(
        [
            "sudo",
            "-k",
            "-S",
            "-p",
            prompt,
            "--",
            "/usr/bin/python3",
            "-IB",
            "-c",
            runner,
            hashlib.sha256(payload).hexdigest(),
            action,
            variant,
            "stream",
            *([] if screen is None else ["screen=" + screen]),
            *(["startup=on"] if startup else []),
            *(["startup=keep"] if startup is None else []),
        ]
    )
    channel.settimeout(15)
    channel.set_combine_stderr(True)
    channel.exec_command(cmd)
    deadline = time.monotonic() + 90
    output = bytearray()
    sent_password = started = False
    while True:
        if time.monotonic() > deadline or len(output) > 131072:
            raise Problem("unconfirmed" if started else "interrupted")
        try:
            block = channel.recv(8192)
        except socket.timeout:
            continue
        if not block:
            break
        output.extend(block)
        if not started and prompt.encode() in output:
            if sent_password or not sudo_password:
                raise Problem("sudo_error")
            channel.sendall((sudo_password + "\n").encode())
            sent_password = True
            output.clear()
        if not started and b"Q2-READY\n" in output:
            started = True
            # Transfer only the verifier after sudo has finished authenticating.
            header = len(payload) if guide else settings
            channel.sendall(json.dumps(header).encode("ascii") + b"\n" + payload)
            if not guide:
                channel.shutdown_write()
            output.clear()
        elif guide and started and output.startswith(b"Q2-GUIDE ") and b"\n" in output:
            answer = guide.reply(output)
            channel.sendall(answer)
            if guide.mode:
                channel.shutdown_write()
            output.clear()
            deadline = time.monotonic() + 90
    log = output.decode("utf-8", errors="replace")
    if not started:
        raise Problem("sudo_error" if sent_password or "sudo:" in log else failure(log))
    while not channel.exit_status_ready():
        if time.monotonic() > deadline:
            raise Problem("unconfirmed")
        time.sleep(0.05)
    status = channel.recv_exit_status()
    if status < 0 or (status == 0 and not log.rstrip().endswith("Q2-DONE")):
        raise Problem("unconfirmed")
    if status != 0:
        reason = failure(log)
        raise Problem("cold_ready" if action in READY_ACTIONS and reason == "cold" else reason)
    if guide:
        return guide.result(log)
    if action == "snapshot":
        try:
            return recovery.parse(log)
        except (ValueError, RecursionError):
            raise Problem("prepare_invalid") from None
    if action == "prepare":
        if "Q2-PREPARED" not in log.splitlines():
            raise Problem("unconfirmed")
        return ""
    lines = log.splitlines()
    steps = [line for line in lines if line.startswith("Q2-NEXT ")]
    next_step = {"Q2-NEXT hardware": "hardware", "Q2-NEXT set_pin": "set_pin"}.get(
        steps[0] if len(steps) == 1 else ""
    )
    if action == "update":
        if "Already up to date. No files changed." in lines:
            return ActionResult("current", "", next_step)
        enabled = "Q2-STARTUP-ENABLED" in lines
        disabled = "Q2-STARTUP-DISABLED" in lines
        if enabled == disabled or (startup is not None and enabled != startup):
            raise Problem("startup_unknown")
        if enabled:
            # The replacement step reports the intermediate disabled state.
            detail = summarize(log).replace(" Service inactive and disabled.", "")
            status = "boot_only_ok" if "Q2-STARTUP-ONLY" in lines else "update_boot_ok"
            return ActionResult(status, detail, next_step)
        status = "boot_off_ok" if "Q2-STARTUP-ONLY" in lines else "update_ok"
        return ActionResult(status, summarize(log), next_step)
    if (startup or action == "enable_boot") and "Q2-STARTUP-ENABLED" not in log.splitlines():
        raise Problem("startup_unknown")
    if action == "diagnose" or (action == "check" and diagnostics.PREFIX in log):
        try:
            return diagnostics.parse(log)
        except (ValueError, RecursionError):
            raise Problem("invalid_report") from None
    if action == "rollback" and "Already up to date. No files changed." in log.splitlines():
        raise Problem("current")
    if next_step and action in ("install", "settings", "enable_boot", "disable_boot"):
        return ActionResult("startup_ok" if startup else action + "_ok", summarize(log), next_step)
    return summarize(log)


def prepare(request, backup, *, backup_only=False):
    if not backup:
        raise Problem("copy_failed")
    path, passphrase = backup
    try:
        data = request("snapshot", None)
    except Problem as error:
        if str(error) in ("interrupted", "unconfirmed", "remote"):
            raise Problem("diagnose_unknown") from None
        raise
    try:
        recovery.save(path, passphrase, data)
    except FileExistsError:
        raise Problem("copy_exists") from None
    except (OSError, ValueError, ImportError):
        raise Problem("copy_failed") from None
    if backup_only:
        return ""
    return request("prepare", data)


def run(
    keys,
    confirm,
    action,
    host,
    user,
    port,
    password,
    sudo,
    variant,
    settings,
    backup=None,
    *,
    screen=None,
    startup=False,
    ask=None,
):
    try:
        import paramiko
    except ImportError:
        raise Problem("dependency") from None

    class Verify(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            keys.verify(hostname, key, confirm)

    port = validate(host, user, port, password, sudo)
    name = host if port == 22 else f"[{host}]:{port}"
    with paramiko.SSHClient() as client:
        known = Path.home() / ".ssh/known_hosts"
        try:
            if known.exists():
                client.load_host_keys(str(known))
            verified = client.get_host_keys().lookup(name)
            if (
                verified
                and name in keys.keys
                and not any(fingerprint(k) == keys.keys[name] for k in verified.values())
            ):
                raise Problem("changed")
        except (OSError, ValueError, paramiko.SSHException):
            raise Problem("known_hosts") from None
        client.set_missing_host_key_policy(Verify())
        try:
            client.connect(
                host,
                port=port,
                username=user,
                password=password or None,
                look_for_keys=not password,
                allow_agent=not password,
                timeout=10,
                auth_timeout=15,
                banner_timeout=10,
                channel_timeout=15,
            )
            transport = client.get_transport()
            key = transport.get_remote_server_key()
            if verified:
                # SSHClient verified this key against known_hosts before login.
                keys.keys.setdefault(name, fingerprint(key))
            keys.verify(name, key, confirm)

            def request(operation, data):
                with transport.open_session(timeout=15) as channel:
                    # Paramiko can wait indefinitely for an exec acknowledgement.
                    guide = Guide(ask) if operation == "hardware" and ask else None
                    timer = threading.Timer(700 if guide else 100, transport.close)
                    timer.daemon = True
                    timer.start()
                    try:
                        return exchange(
                            channel,
                            operation,
                            variant,
                            data,
                            sudo or password,
                            screen=screen,
                            startup=startup,
                            guide=guide,
                        )
                    except (OSError, EOFError, paramiko.SSHException):
                        raise Problem("unconfirmed") from None
                    finally:
                        timer.cancel()

            if action in ("prepare", "backup"):
                return prepare(request, backup, backup_only=action == "backup")
            report = request(action, settings)
            if action == "diagnose" or isinstance(report, dict):
                return report
            heading = f"{user}@{name}   {key.get_name()}\n{fingerprint(key)}\n\n"
            if isinstance(report, ActionResult):
                return report._replace(detail=heading + report.detail)
            return heading + report
        except paramiko.BadHostKeyException:
            raise Problem("changed") from None
        except paramiko.AuthenticationException:
            raise Problem("auth") from None
        except (OSError, EOFError, paramiko.SSHException):
            raise Problem("interrupted") from None
