"""Exercise the real daemon loop, Unix socket, signal handling and file cleanup in isolation."""

import json
import multiprocessing as mp
import os
import signal
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from qidi_child_lock import cli, config, runtime, safety


@pytest.mark.parametrize(
    "reason",
    ["sigterm", "broken-config", "changed-profile", "numeric-flag", "bad-frame", "continuous"],
)
def test_service(reason, tmp_path, monkeypatch, cfg, sample):
    profile = dict(
        firmware="1.2",
        plane=13,
        matrix=[1, 0, 0, 0, 1, 0],
        independent_stop_verified=True,
        input_verified=True,
        overlay_verified=True,
    )
    if reason == "continuous":
        profile.update(
            mode="continuous", emergency_route_verified=True, active_states_verified=True
        )
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "PROFILE", tmp_path / "profile.json")
    monkeypatch.setattr(config, "CONFIG", tmp_path / "config.json")
    monkeypatch.setattr(config, "read", lambda path: json.loads(path.read_text()))
    monkeypatch.setattr(runtime, "platform_check", lambda: "1.2")
    monkeypatch.setattr(runtime, "SOCKET", str(tmp_path / "control"))
    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    config.PROFILE.write_text(json.dumps(profile))
    config.CONFIG.write_text(json.dumps(cfg))
    ctx = mp.get_context("fork")
    released = ctx.Event()
    corrupt = ctx.Event()
    held = ctx.Event()

    def telemetry():
        sample["eventtime"] = time.monotonic()
        return sample

    def child():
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

    proc = ctx.Process(target=child)
    proc.start()
    try:
        until = time.monotonic() + 3
        while not Path(runtime.SOCKET).exists() and time.monotonic() < until:
            time.sleep(0.01)
        assert cli.control("status") == "open"
        time.sleep(0.3)
        assert cli.control("lock") == "locked"
        assert held.is_set()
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
            config.PROFILE.write_text(json.dumps(dict(profile, independent_stop_verified=1)))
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
        if proc.is_alive():
            proc.kill()
            proc.join()


class MockFeed(runtime.Feed):
    def __init__(self):
        super().__init__(Mock(side_effect=TimeoutError))
