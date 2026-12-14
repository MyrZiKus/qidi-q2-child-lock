"""Exercise the hardware wizard with simulated Linux devices only."""

import json
import subprocess
import sys
import time
from unittest.mock import Mock, call

import installer
import maintenance as m
import on_q2
import pytest
from on_q2 import check_idle
from test_firmware import device as device
from test_firmware import printer as printer
from test_firmware import ready as ready

from qidi_child_lock import config

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux hardware runner")
if sys.platform == "linux":
    import qualification as q

IDENTITY = [1, 0, 0, 0, 1, 0]


@pytest.fixture
def installed(ready, monkeypatch):
    for name, (path, mode) in m.layout(ready).items():
        path.write_bytes((ready / name).read_bytes())
        path.chmod(mode)
    monkeypatch.setattr(q.runtime, "platform_check", lambda: "01.01.02.01-1")
    monkeypatch.setattr(q.display, "probe", lambda: (80, [75, 69], "overlay"))
    monkeypatch.setattr(q.touch, "Touch", lambda: Mock(path="event3"))
    monkeypatch.setattr(
        q.inspection,
        "service",
        lambda name: (
            ("inactive", "enabled") if name == "qidi-child-lock" else ("active", "enabled")
        ),
    )
    monkeypatch.setattr(q, "trial", Mock(return_value=IDENTITY))
    monkeypatch.setattr(q, "prompt", Mock(side_effect=["targets", "keys", "panel"]))
    return ready


def test_ready_update_then_guided_checks_without_idle_timeout(installed, monkeypatch):
    # Use the real Moonraker response validator throughout both operations.
    heaters = {"extruder": 26.01, "heater_bed": 22.6, "heater_generic chamber": 23.06}
    status = {
        "webhooks": {"state": "ready"},
        "print_stats": {"state": "standby"},
        "idle_timeout": {"state": "Ready"},
        "pause_resume": {"is_paused": False},
        "virtual_sdcard": {"is_active": False},
        "heaters": {"available_heaters": list(heaters)},
        **{key: dict(temperature=value, target=0, power=0) for key, value in heaters.items()},
    }
    response = Mock(status=200)
    response.read.side_effect = lambda n: json.dumps(
        {"result": {"eventtime": time.monotonic(), "status": status}}
    )
    conn = Mock()
    conn.getresponse.return_value = response
    monkeypatch.setattr(on_q2.http.client, "HTTPConnection", Mock(return_value=conn))
    on_q2.check_idle.side_effect = check_idle
    monkeypatch.setattr(
        q.inspection,
        "service",
        lambda name: (
            ("inactive", "disabled") if name == "qidi-child-lock" else ("active", "enabled")
        ),
    )
    m.CLI.write_text("previous version")
    saved = config.CONFIG.read_bytes()
    on_q2.execute("update", "stop", installed, stream=True, startup=None)
    assert config.read(config.PROFILE)["firmware"] == "UNVERIFIED"
    on_q2.execute("hardware", "stop", installed, stream=True)
    assert q.trial.call_count == 2 and config.read(config.PROFILE)["overlay_verified"]
    assert config.CONFIG.read_bytes() == saved
    assert conn.request.call_count == 6
    assert all(c.args[0] == "GET" for c in conn.request.call_args_list)


@pytest.mark.parametrize("version", ["", "vendor-build", "1.2/3", "1" * 65])
def test_unsupported_version_stops_before_capture(installed, monkeypatch, version):
    old = config.PROFILE.read_bytes()
    monkeypatch.setattr(q.runtime, "platform_check", lambda: version)
    with pytest.raises(ValueError) as error:
        on_q2.execute("hardware", "stop", installed, stream=True)
    assert installer.failure(str(error.value)) == "firmware_format"
    q.prompt.assert_not_called()
    q.trial.assert_not_called()
    assert config.PROFILE.read_bytes() == old


@pytest.mark.parametrize(
    "status", ["deinstall ok config-files", subprocess.CalledProcessError(1, "dpkg-query")]
)
def test_missing_package_is_distinct_from_unsupported_version(installed, status):
    subprocess.check_output.side_effect = [status]
    with pytest.raises(ValueError) as error:
        on_q2.execute("hardware", "stop", installed, stream=True)
    assert (
        installer.failure("dpkg-query: qd-q2-system\nOperation failed: " + str(error.value))
        == "firmware_missing"
    )
    on_q2.check_idle.assert_not_called()
    q.trial.assert_not_called()


@pytest.mark.parametrize("route", ["panel", "stock"])
@pytest.mark.parametrize("startup", ["off", "auto", "manual"])
def test_profile_after_two_trials_and_explicit_choice(
    installed, monkeypatch, route, startup, capsys
):
    config.PROFILE.unlink()
    if startup == "off":
        monkeypatch.setattr(
            q.inspection,
            "service",
            lambda name: (
                ("inactive", "disabled") if name == "qidi-child-lock" else ("active", "enabled")
            ),
        )
    if startup == "manual":
        config.write(dict(config.read(config.CONFIG), auto=False))
    old = config.CONFIG.read_bytes()

    def approve(stage, info, choices):
        assert not config.PROFILE.exists()
        assert info == ("01.01.02.01-1", 69, startup)
        assert q.trial.call_count == ("targets", "keys", "save").index(stage)
        return route if stage == "save" else stage

    q.prompt.side_effect = approve
    on_q2.execute("hardware", "standard", installed, stream=True)
    data = config.profile(config.read(config.PROFILE), "01.01.02.01-1", "daemon")
    assert data["plane"] == 69 and data["matrix"] == IDENTITY
    assert data["input_verified"] and data["overlay_verified"]
    assert not data["active_states_verified"]
    assert data["emergency_route_verified"] is (route == "stock")
    assert data["allow_continuous_with_panel_stop"] is (route == "panel")
    assert data["stop_button"] is (route == "panel")
    assert (data["mode"] == "continuous") is (route == "panel")
    assert q.trial.call_args.args[2:] == (69, IDENTITY)
    assert config.CONFIG.read_bytes() == old
    assert on_q2.check_idle.call_args_list == [call(allow_ready=True)] * 4
    subprocess.run.assert_not_called()
    assert capsys.readouterr().out == f"Q2-QUALIFIED {route} {startup}\n"


@pytest.mark.parametrize(
    "case",
    [
        "first",
        "second",
        "save",
        "cold",
        "changed",
        "failed",
        "pending",
        "active",
        "wrong_build",
        "no_pin",
        "late_failure",
    ],
)
def test_no_approval_on_failure(installed, monkeypatch, case):
    old = config.PROFILE.read_bytes()
    if case in ("first", "second", "save"):
        q.prompt.side_effect = ["targets", "keys"][: ("first", "second", "save").index(case)] + [
            ValueError()
        ]
    elif case == "changed":
        monkeypatch.setattr(q.runtime, "platform_check", Mock(side_effect=["1.2"] * 3 + ["1.3"]))
    elif case == "failed":
        q.trial.side_effect = [IDENTITY, ValueError()]
    elif case == "pending":
        (m.APP / ".pending.json").touch()
    elif case == "active":
        monkeypatch.setattr(q.inspection, "service", lambda name: ("active", "enabled"))
    elif case == "cold":
        on_q2.check_idle.side_effect = [None, None, None, ValueError()]
    elif case == "wrong_build":
        m.CLI.write_text("changed")
    elif case == "no_pin":
        config.write(config.DEFAULT)
    elif case == "late_failure":
        write = m.atomic_write

        def fail(path, data, mode):
            write(path, data, mode)
            if data.encode() != old:
                raise OSError()

        monkeypatch.setattr(m, "atomic_write", fail)
    with pytest.raises(ValueError):
        on_q2.execute("hardware", "stop", installed, stream=True)
    assert config.PROFILE.read_bytes() == old
    if case in ("first", "pending", "active", "wrong_build", "no_pin"):
        q.trial.assert_not_called()
    subprocess.run.assert_not_called()


def test_calibration_affine_and_outliers():
    points = [(800 - y * 2, x * 3 + y) for x, y in q.TARGETS]
    taps = [(p, p) for p in points]
    matrix = q.calibration(taps)
    for p, want in zip(points, q.TARGETS):
        assert q.ui.screen_point(p, matrix) == pytest.approx(want)
    for bad in (
        taps[:-1],
        taps[:1] * 5,
        taps[:-1] + taps[:1],
        taps[1:] + taps[:1],
        [((0, 0), points[0])] + taps[1:],
    ):
        with pytest.raises(ValueError):
            q.calibration(bad)


@pytest.mark.parametrize("stage", ["targets", "keys", "wrong_key", "lost"])
def test_real_trial_loop_with_synthetic_events(monkeypatch, stage):
    points = list(q.TARGETS) if stage == "targets" else [(248, 40), (424, 104), (336, 232)]
    if stage == "wrong_key":
        points[1] = (248, 40)

    def read():
        if not points:
            return []
        x, y = points.pop(0)
        return [
            (3, 57, 1),
            (3, 53, x),
            (3, 54, y),
            (1, 330, 1),
            (0, 0, 0),
            (3, 57, -1),
            (1, 330, 0),
            (0, 0, 0),
        ]

    def grab(device, stamp):
        device.frames = q.touch.Frames(0, [0, 0], [0, 0])

    monkeypatch.setattr(q.runtime.InputOwner, "grab", grab)
    device = q.TrialInput.__new__(q.TrialInput)
    device.read = read
    device.clear = lambda: True
    device.pending = lambda: False
    device.release, device.close, device.renew = Mock(), Mock(), Mock()
    monkeypatch.setattr(q, "TrialInput", lambda: device)
    frames = []
    monkeypatch.setattr(q.display.Overlay, "show", lambda _, data: frames.append(data))
    monkeypatch.setattr(q.display.Overlay, "paint", lambda _, data: frames.append(data))
    for op in ("check", "prepare", "close"):
        monkeypatch.setattr(q.display.Overlay, op, Mock())
    guard = q.runtime.TrialGuard

    def enter(self):
        assert self.allow_ready
        self.latest = (time.monotonic(), 2)
        self.ready.set()
        return self

    monkeypatch.setattr(guard, "__enter__", enter)
    if stage == "lost":
        monkeypatch.setattr(guard, "permitted", lambda self, initial=False: initial)
    if stage in ("lost", "wrong_key"):
        with pytest.raises((ValueError, RuntimeError)):
            q.bench(69, IDENTITY)
    else:
        matrix = q.bench(69, None if stage == "targets" else IDENTITY)
        assert matrix == IDENTITY
        assert len(set(frames)) == (6 if stage == "targets" else 4)
        assert all(len(frame) == 480 * 272 * 4 for frame in frames)
        assert frames[0] == q.picture(0, stage == "keys")
    device.release.assert_called()
    device.close.assert_called_once()


def test_child_timeout_or_invalid_reply(ready):
    for response in ("null", "[]", "[1,0,10,0,1,0]", subprocess.TimeoutExpired("trial", 23)):
        subprocess.check_output.side_effect = [response]
        with pytest.raises(ValueError, match=q.ERROR):
            q.trial(ready, 100, 69, IDENTITY)
        assert subprocess.check_output.call_args.kwargs["pass_fds"] == (100,)


def test_guided_prompt_over_pipe_without_eof():
    import select

    import setup_q2

    # Exercise the actual isolated child import and the live stdin handshake.
    code = (
        "import sys; sys.path[:0]=['desktop','src']; import qualification as q; "
        "info=('1.2',69,'auto'); "
        "q.prompt('targets',info,('targets',)); q.prompt('keys',info,('keys',)); "
        "print(q.prompt('save',info,('stock','panel')))"
    )
    with subprocess.Popen(
        [sys.executable, "-IB", "-c", code],
        cwd=setup_q2.ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as runner:
        try:
            for stage in ("targets", "keys", "save"):
                assert select.select([runner.stdout], [], [], 5)[0]
                assert runner.stdout.readline() == f"Q2-GUIDE {stage} 1.2 69 auto\n".encode()
                runner.stdin.write((("panel" if stage == "save" else stage) + "\n").encode())
                runner.stdin.flush()
            assert runner.wait(timeout=5) == 0
            assert runner.stdout.read() == b"panel\n"
        finally:
            if runner.poll() is None:
                runner.kill()
