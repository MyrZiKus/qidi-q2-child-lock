"""Foreground systemd service and bounded, supervised bench trials."""

import fcntl
import logging
import os
import platform
import signal
import socket
import subprocess
import sys
import time
from contextlib import closing, nullcontext
from pathlib import Path

from . import config, display, language, touch
from .manager import Manager
from .owner import InputOwner
from .safety import Guard, LocalLease, TrialGuard
from .status import Feed
from .stop import StopButton

SOCKET = "/run/qidi-child-lock/control"


def platform_check():
    if (
        platform.system() != "Linux"
        or platform.machine() != "aarch64"
        or sys.byteorder != "little"
        or touch.EVENT.size != 24
        or not Path("/run/systemd/system").is_dir()
    ):
        raise ValueError("Requires arm64 Linux and systemd")
    (fb,) = Path("/sys/class/graphics").glob("fb[0-9]*")
    for name, value in (("name", "rockchipdrmfb"), ("bits_per_pixel", "32")):
        if (fb / name).read_text().strip() != value:
            raise ValueError("Unsupported framebuffer")
    width, height = map(int, (fb / "virtual_size").read_text().strip().split(","))
    if width != 480 or height < 272:
        raise ValueError("Unsupported framebuffer geometry")
    touch.discover()
    display.card()
    return subprocess.check_output(
        ["/usr/bin/dpkg-query", "-W", "-f=${Version}", "qd-q2-system"],
        text=True,
        timeout=3,
        stderr=subprocess.DEVNULL,
    ).strip()


def request(manager, cmd):
    if cmd == b"unlock":
        manager.unlock()
    elif cmd == b"lock":
        if not manager.lock():
            return b"refused"
    elif cmd != b"status":
        return b"invalid"
    return manager.state.encode("ascii")


def notify(message=b"WATCHDOG=1"):
    path = os.environ.get("NOTIFY_SOCKET")
    if path:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.05)
            sock.sendto(message, "\0" + path[1:] if path.startswith("@") else path)


def revalidate(profile, stage):
    current = config.read(config.PROFILE)
    if current != profile:
        raise ValueError("Profile changed")
    # JSON 1 compares equal to True. Validate types even when values compare equal.
    config.profile(current, profile["firmware"], stage)


def serve(manager, profile, stopping):
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as server:
        Path(SOCKET).unlink(missing_ok=True)
        server.bind(SOCKET)
        server.listen(4)
        server.settimeout(0.03)
        notify(b"READY=1")
        heartbeat = 0
        while not stopping():
            now = time.monotonic()
            if now >= heartbeat:
                notify()
                heartbeat = now + 0.4
                revalidate(profile, "daemon")
                cfg = config.validate(config.read(config.CONFIG))
                # Auto-lock settings affect future acquisitions only. Retire
                # the current PIN session if its verifier was replaced.
                if any(cfg[key] != manager.cfg[key] for key in ("salt", "digest")):
                    manager.unlock()
                manager.cfg = cfg
            manager.step()
            try:
                client, _ = server.accept()
            except socket.timeout:
                continue
            with client:
                client.settimeout(0.05)
                try:
                    cmd = client.recv(32)
                except OSError:
                    continue
                if stopping():
                    break
                reply = request(manager, cmd)
                try:
                    client.sendall(reply)
                except OSError:
                    pass
        manager.unlock()
        deadline = time.monotonic() + 1
        while manager.state != "open" and time.monotonic() < deadline:
            manager.step()
            time.sleep(0.02)


class TrialCancelled(RuntimeError):
    """The operator stopped the trial."""


class TrialTimeout(RuntimeError):
    """The trial did not return control before its soft deadline."""


def await_cold(guard, stopping):
    deadline = time.monotonic() + guard.PREFLIGHT
    while True:
        if stopping():
            raise TrialCancelled
        if time.monotonic() >= deadline:
            raise TrialTimeout
        if guard.ready.wait(0.04):
            if not guard.permitted(initial=True):
                raise ValueError("No current cold-idle clearance")
            return


def trial(manager, stopping):
    def check(deadline=None):
        if stopping():
            raise TrialCancelled
        if deadline is not None and time.monotonic() >= deadline:
            raise TrialTimeout

    check()
    time.sleep(0.30)
    check()
    if isinstance(manager.guard, TrialGuard):
        await_cold(manager.guard, stopping)
        check()
    # SIGALRM remains a last resort if the event loop stalls.
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.setitimer(signal.ITIMER_REAL, 10)
    deadline = time.monotonic() + 9.9
    try:
        acquired = manager.lock(test=True)
        check(deadline)
        if not acquired:
            raise ValueError("Trial refused")
        while manager.state != "open":
            check(deadline)
            if isinstance(manager.guard, TrialGuard) and not manager.guard.permitted():
                raise RuntimeError("Trial lost cold-idle clearance")
            if deadline - time.monotonic() <= 0.4 and manager.state == "test":
                manager.unlock()
            manager.step()
            if manager.state != "open":
                time.sleep(0.01)
    finally:
        try:
            manager.close()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
    check(deadline)


def run(stage):
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop)
    version = platform_check()
    if stage == "probe":
        with closing(touch.Touch()) as device:
            print("Touch", device.path)
            crtc, planes, kind = display.probe()
            print("CRTC", crtc, "free XR24", kind, planes)
        return
    mutex = os.open(config.ROOT, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(mutex, fcntl.LOCK_EX | fcntl.LOCK_NB)
        profile = config.profile(config.read(config.PROFILE), version, stage)
        daemon = stage == "daemon"
        cfg = config.validate(config.read(config.CONFIG)) if daemon else config.DEFAULT
        overlay = None if stage == "poc" else display.Overlay(profile["plane"])
        continuous = daemon and profile.get("mode") == "continuous"
        if continuous or stage == "local-test":
            policy = LocalLease()
        elif daemon:
            policy = Guard()
        else:
            policy = TrialGuard()
        reader = Feed() if continuous else nullcontext()
        bench = policy if isinstance(policy, TrialGuard) else nullcontext()
        with closing(InputOwner()) as device, reader as feed, bench:

            def authorize(active_config):
                # Requests, timeouts and trials share the same last pre-grab check.
                revalidate(profile, stage)
                if isinstance(policy, TrialGuard) and not policy.permitted(initial=True):
                    return False
                if daemon and config.validate(config.read(config.CONFIG)) != active_config:
                    return False
                return not stopping

            manager = Manager(
                device,
                overlay,
                policy,
                cfg,
                profile.get("matrix"),
                authorize=authorize,
                language=language.current(),
                feed=feed,
                stop=StopButton() if daemon and profile.get("stop_button") is True else None,
            )
            try:
                if daemon:
                    serve(manager, profile, lambda: stopping)
                else:
                    trial(manager, lambda: stopping)
            finally:
                manager.close()
                logging.info("Guard stopped")
    finally:
        os.close(mutex)
