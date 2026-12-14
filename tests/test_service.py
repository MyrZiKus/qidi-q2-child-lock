"""Exercise the real daemon loop, Unix socket, signal handling and file cleanup in isolation."""

import json
import multiprocessing as mp
import os
import signal
import socket
import time
from unittest.mock import Mock

import pytest

from qidi_child_lock import cli, config, runtime, safety


@pytest.mark.parametrize(
    "reason",
    [
        "sigterm",
        "broken-config",
        "changed-profile",
        "numeric-flag",
        "bad-frame",
        "continuous",
        "set-timeout",
        "disable",
        "enable",
    ],
)
def test_service(reason, tmp_path, monkeypatch, cfg, sample):
    profile = dict(
        firmware="1.2",
        plane=13,
        matrix=[1, 0, 0, 0, 1, 0],
        emergency_route_verified=True,
        input_verified=True,
        overlay_verified=True,
    )
    if reason == "continuous":
        profile.update(mode="continuous", active_states_verified=True)
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "PROFILE", tmp_path / "profile.json")
    monkeypatch.setattr(config, "CONFIG", tmp_path / "config.json")
    monkeypatch.setattr(config, "read", lambda path: json.loads(path.read_text()))
    monkeypatch.setattr(runtime, "platform_check", lambda: "1.2")
    monkeypatch.setattr(runtime, "SOCKET", str(tmp_path / "control"))
    config.PROFILE.write_text(json.dumps(profile))
    edits = {"set-timeout": ["set-timeout", "90"], "disable": ["disable"], "enable": ["enable"]}
    initial = dict(cfg, auto=reason == "disable")
    config.CONFIG.write_text(json.dumps(initial))
    ctx = mp.get_context("fork")
    released = ctx.Event()
    corrupt = ctx.Event()
    held = ctx.Event()
    reloaded = ctx.Event()

    def telemetry():
        sample["eventtime"] = time.monotonic()
        return sample

    def child():
        read = config.read

        def watch_config(path):
            data = read(path)
            if path == config.CONFIG and data != initial:
                reloaded.set()
            return data

        config.read = watch_config
        device = Mock()
        device.grab.side_effect = lambda stamp: held.set()
        device.read.side_effect = lambda: [(0, 3, 0)] if corrupt.is_set() else []
        device.frames.feed.side_effect = ValueError
        device.release.side_effect = released.set
        device.pending.return_value = False
        runtime.InputOwner = lambda: device
        runtime.display.Overlay = Mock()
        if reason == "continuous":
            runtime.Guard = Mock(side_effect=AssertionError("unexpected cold-idle policy"))
            runtime.Feed = MockFeed
        else:
            runtime.Guard = lambda: safety.Guard(telemetry)
        try:
            runtime.run("daemon")
        except ValueError:
            if reason in ("sigterm", "continuous"):
                raise

    notify_socket = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    notify_address = f"qidi-child-lock-test-{os.getpid()}"
    notify_socket.bind("\0" + notify_address)
    notify_socket.settimeout(3)
    monkeypatch.setenv("NOTIFY_SOCKET", "@" + notify_address)
    proc = ctx.Process(target=child)
    proc.start()
    try:
        assert notify_socket.recv(128) == b"READY=1"
        assert cli.control("status") == "open"
        assert notify_socket.recv(128) == b"WATCHDOG=1"
        time.sleep(0.3)
        assert cli.control("lock") == "locked"
        assert held.is_set()
        if reason in edits:
            assert cli.execute(edits[reason]) == 0
            assert reloaded.wait(2)
            assert cli.control("status") == "locked"
            assert not released.is_set()
        if reason == "continuous":
            time.sleep(1.05)
            assert cli.control("status") == "locked"
            assert not released.is_set()
        if reason == "broken-config":
            config.CONFIG.write_text("{")
        elif reason == "changed-profile":
            config.PROFILE.write_text("{}")
        elif reason == "numeric-flag":
            # 1 == True in Python, but JSON numbers are invalid attestations.
            config.PROFILE.write_text(json.dumps(dict(profile, emergency_route_verified=1)))
        elif reason == "bad-frame":
            corrupt.set()
        else:
            assert cli.control("unlock") == "draining"
            assert released.wait(1)
            assert cli.control("status") == "open"
            released.clear()
            time.sleep(0.3)
            assert cli.control("lock") == "locked"
            os.kill(proc.pid, signal.SIGTERM)
        proc.join(3)
        assert proc.exitcode == 0
        assert released.is_set()
    finally:
        notify_socket.close()
        if proc.is_alive():
            proc.kill()
            proc.join()


class MockFeed(runtime.Feed):
    def __init__(self):
        super().__init__(Mock(side_effect=TimeoutError))
