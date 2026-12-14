"""Job metadata and screen tests. Never call a real printer."""

import threading
import time
from unittest.mock import Mock

import pytest

from qidi_child_lock import safety, status, ui


@pytest.fixture
def job(sample):
    s = sample["status"]
    s["print_stats"].update(
        state="printing",
        filename="parts/Рама #1.gcode",
        total_duration=120,
        info=dict(current_layer=12, total_layer=120),
    )
    s["virtual_sdcard"].update(is_active=True, progress=0.1, file_size=450)
    s["display_status"] = dict(progress=0.25)
    s["extruder"].update(temperature=244.6, target=245)
    return s


def estimate(name):
    return {"filename": name, "estimated_time": 3600, "size": 450, "layer_count": 123}


def test_display_only_queries_and_encoded_name(monkeypatch, job):
    request = Mock()
    monkeypatch.setattr(safety, "get_result", request)
    status.display_snapshot(timeout=2.5)
    request.assert_called_once_with(safety.QUERY + "&display_status=progress,message", 2.5)
    status.metadata("folder/a&b #1.gcode")
    request.assert_called_with("/server/files/metadata?filename=folder%2Fa%26b%20%231.gcode", 2.5)
    assert "display_status" not in safety.QUERY


def test_progress_layers_temperatures_and_crossing_midnight(job, clock):
    estimates = status.Estimates(estimate, clock)
    assert status.view(job, estimates).remaining is None
    estimates.worker.join(1)
    now = time.mktime((2026, 12, 14, 23, 45, 0, 0, 0, -1))
    view = status.view(job, estimates, lambda: now)
    assert view.filename == "Рама #1.gcode"
    assert (view.percent, view.remaining, view.finish) == (25, 45, "00:30")
    assert (view.layer, view.layers) == (12, 120)
    assert (view.nozzle, view.targets) == (245, (245, 0, 0))
    job["print_stats"]["info"] = None
    job["display_status"]["progress"] = 0
    view = status.view(job, estimates)
    assert view.layer is None and view.layers == 123 and view.remaining == 60
    job["pause_resume"]["is_paused"] = True
    job["display_status"]["message"] = "Проверьте филамент"
    view = status.view(job, estimates)
    assert view.state == "PAUSED" and not view.finish and view.remaining == 60
    assert view.message == "Проверьте филамент"
    job["webhooks"].update(state="shutdown", state_message="Heater error\nMore text")
    assert status.view(job) == ui.Fault("Heater error")


@pytest.mark.parametrize("progress", [None, float("nan"), -1, 1.5, True, "0.5"])
def test_bad_panel_progress_falls_back_to_file_position(job, progress):
    job["display_status"]["progress"] = progress
    assert status.view(job).percent == 10


@pytest.mark.parametrize(
    "change",
    [
        {"filename": "other.gcode"},
        {"size": 451},
        {"estimated_time": 0},
        {"estimated_time": float("inf")},
        {"estimated_time": True},
        {"estimated_time": None},
    ],
)
def test_missing_or_unrelated_estimate_never_hides_the_job(job, clock, change):
    estimates = status.Estimates(lambda name: {**estimate(name), **change}, clock)
    status.view(job, estimates)
    estimates.worker.join(1)
    view = status.view(job, estimates)
    assert view.remaining is None and not view.finish and ui.is_printing(view)


def test_late_metadata_cannot_follow_a_job_change(job, clock):
    started, release = threading.Event(), threading.Event()

    def blocked(name):
        started.set()
        release.wait(2)
        return estimate(name)

    estimates = status.Estimates(blocked, clock)
    try:
        assert status.view(job, estimates).remaining is None
        assert started.wait(1)
        job["print_stats"]["filename"] = "second.gcode"
        assert status.view(job, estimates).remaining is None
    finally:
        release.set()
        estimates.worker.join(1)
    estimates.fetch = lambda name: dict(estimate(name), estimated_time=7200)
    assert status.view(job, estimates).remaining is None
    estimates.worker.join(1)
    assert status.view(job, estimates).remaining == 90


@pytest.mark.parametrize("boundary", ["complete", "duration", "gap"])
def test_repeat_print_requeries_same_filename(job, clock, boundary):
    read = Mock(side_effect=estimate)
    feed = status.Feed(lambda **kw: dict(eventtime=clock(), status=job), clock, fetch_metadata=read)
    feed.poll()
    feed.estimates.worker.join(1)
    clock.return_value += 1
    feed.poll()
    assert feed.current().remaining == 45 and read.call_count == 1
    if boundary == "complete":
        job["print_stats"]["state"] = "complete"
        job["extruder"]["target"] = 0
        job["virtual_sdcard"]["is_active"] = False
        clock.return_value += 1
        feed.poll()
        assert feed.current().state == "COOLING"
        job["print_stats"]["state"] = "printing"
        job["virtual_sdcard"]["is_active"] = True
    elif boundary == "duration":
        job["print_stats"]["total_duration"] = 0
    else:
        clock.return_value += status.DISPLAY_TTL
    read.side_effect = lambda name: dict(estimate(name), estimated_time=600)
    clock.return_value += 1
    feed.poll()
    assert feed.current().remaining is None
    feed.estimates.worker.join(1)
    clock.return_value += 1
    feed.poll()
    assert feed.current().remaining == 8 and read.call_count == 2


@pytest.mark.parametrize("boundary", ["duration", "complete", "new_file"])
def test_old_panel_completion_cannot_zero_a_new_job(job, clock, boundary):
    job["display_status"]["progress"] = 1.0
    job["virtual_sdcard"]["progress"] = 1.0
    feed = status.Feed(
        lambda **kw: dict(eventtime=clock(), status=job), clock, fetch_metadata=estimate
    )
    feed.poll()
    feed.estimates.worker.join(1)
    clock.return_value += 1
    feed.poll()
    assert feed.current().percent == 100 and feed.current().remaining == 0
    if boundary == "complete":
        job["print_stats"]["state"] = "complete"
        job["virtual_sdcard"]["is_active"] = False
        clock.return_value += 1
        feed.poll()
        job["print_stats"]["state"] = "printing"
        job["virtual_sdcard"]["is_active"] = True
    elif boundary == "new_file":
        job["print_stats"]["filename"] = "next.gcode"
    else:
        job["print_stats"]["total_duration"] = 0
    job["virtual_sdcard"]["progress"] = 0.0
    clock.return_value += 1
    feed.poll()
    assert feed.current().percent == 0 and feed.current().remaining is None
    feed.estimates.worker.join(1)
    for sd, panel, percent, minutes in [(0, 1, 0, 60), (0.1, 1, 10, 54), (0.1, 0.2, 20, 48)]:
        job["virtual_sdcard"]["progress"] = sd
        job["display_status"]["progress"] = panel
        clock.return_value += 1
        feed.poll()
        assert (feed.current().percent, feed.current().remaining) == (percent, minutes)


@pytest.mark.parametrize("bad", [None, True, float("nan"), 1.1])
def test_unconfirmed_panel_completion_keeps_screen_without_an_eta(job, clock, bad):
    job["display_status"]["progress"] = 1
    job["virtual_sdcard"]["progress"] = bad
    estimates = status.Estimates(estimate, clock)
    status.view(job, estimates)
    estimates.worker.join(1)
    view = status.view(job, estimates)
    assert ui.is_printing(view) and view.percent is None
    assert view.remaining is None and not view.finish
    for keypad in (False, True):
        assert len(ui.render(job=view, keypad=keypad, stop=ui.StopState.READY)) == 480 * 272 * 4


def test_layers_without_time_retry_until_duration_arrives(job, clock):
    job["print_stats"]["info"] = {}
    name = job["print_stats"]["filename"]
    read = Mock(
        side_effect=[
            dict(filename=name, size=450, layer_count=123),
            dict(filename="other", size=450, estimated_time=900, layer_count=456),
            dict(filename=name, size=450, estimated_time=3600),
        ]
    )
    estimates = status.Estimates(read, clock)
    status.view(job, estimates)
    estimates.worker.join(1)
    for count in (1, 2):
        clock.return_value += 29
        view = status.view(job, estimates)
        assert read.call_count == count and view.layers == 123 and view.remaining is None
        clock.return_value += 1
        assert status.view(job, estimates).layers == 123
        estimates.worker.join(1)
        assert read.call_count == count + 1
    clock.return_value += 60
    view = status.view(job, estimates)
    assert view.layers == 123 and view.remaining == 45 and read.call_count == 3


def test_long_text_and_missing_values_fit_panel(job):
    job["print_stats"].update(filename="рамка😀" * 50, info=dict(current_layer=100, total_layer=5))
    view = status.view(job)
    assert view.layer is None and view.layers is None
    for item in (view, ui.Fault("E" * 200)):
        for keypad in (True, False):
            image = ui.render(job=item, keypad=keypad, stop=ui.StopState.READY)
            assert len(image) == 480 * 272 * 4
    assert ui.duration(None) == "—"
    assert ui.duration(154) == "2 ч 34 мин"


def test_shutdown_uses_klipper_error_and_never_reuses_previous_file_message(job):
    job["print_stats"].update(state="error", message="Previous job")
    job["webhooks"].update(state="shutdown", state_message="Klipper fault\nMore")
    assert status.view(job) == ui.Fault("Klipper fault")
    del job["webhooks"]["state_message"]
    assert status.view(job) is ui.Notice.FAULT
    job["webhooks"]["state"] = "ready"
    assert status.view(job) == ui.Fault("Previous job")


def test_explicit_restart_is_bounded_and_data_loss_still_visible(job, clock):
    feed = status.Feed(
        lambda **kw: dict(eventtime=clock(), status=job), clock, fetch_metadata=estimate
    )
    feed.poll()
    feed.estimates.worker.join(1)
    clock.return_value += 70
    job["webhooks"].update(state="startup", state_message="Printer is not ready")
    job["print_stats"].update(state="standby", message="Previous job")
    feed.poll()
    assert feed.current() is ui.Notice.STARTING
    clock.return_value += 59
    feed.poll()
    assert feed.current() is ui.Notice.STARTING
    clock.return_value += 1
    assert feed.current() is ui.Notice.UNAVAILABLE
    feed.poll()
    assert feed.current() is ui.Notice.UNAVAILABLE
    job["webhooks"].update(state="shutdown", state_message="Actual fault")
    clock.return_value += 1
    feed.poll()
    assert feed.current() == ui.Fault("Actual fault")


@pytest.mark.parametrize("paused", [True, False])
@pytest.mark.parametrize("position", [None, True, "abc", float("nan"), -0.1, 1.1])
def test_bad_sd_without_m73_hides_only_progress_and_time(job, clock, paused, position):
    job.pop("display_status")
    if position is None:
        del job["virtual_sdcard"]["progress"]
    else:
        job["virtual_sdcard"]["progress"] = position
    job["pause_resume"]["is_paused"] = paused
    est = status.Estimates(estimate, clock)
    status.view(job, est)
    est.worker.join(1)
    view = status.view(job, est)
    assert view.state == ("PAUSED" if paused else "PRINTING")
    assert view.percent is None and view.remaining is None and not view.finish
    assert (view.layer, view.nozzle, view.filename) == (12, 245, "Рама #1.gcode")
    for keypad in (True, False):
        assert len(ui.render(job=view, keypad=keypad, stop=ui.StopState.READY)) == 480 * 272 * 4


def test_restart_does_not_hide_loss_or_renew_wait_on_reconnection(sample, clock):
    fetch = Mock(side_effect=lambda **kw: dict(sample, eventtime=clock()))
    feed = status.Feed(fetch, clock)
    feed.poll()
    clock.return_value += 1
    sample["status"]["webhooks"]["state"] = "startup"
    feed.poll()
    assert feed.current() is ui.Notice.STARTING
    clock.return_value += 1
    fetch.side_effect = TimeoutError
    feed.poll()
    assert feed.current() is ui.Notice.UNAVAILABLE
    clock.return_value += 58
    fetch.side_effect = lambda **kw: dict(sample, eventtime=clock())
    feed.poll()
    assert feed.current() is ui.Notice.STARTING
    clock.return_value += 1
    feed.poll()
    assert feed.current() is ui.Notice.UNAVAILABLE
    sample["status"]["webhooks"]["state"] = "ready"
    clock.return_value += 1
    feed.poll()
    assert feed.current().state == "IDLE"


@pytest.mark.parametrize("boundary", ["same", "duration", "name", "gap", "uid", "size"])
def test_single_failed_poll_reuses_only_matching_estimates(job, clock, boundary):
    read = Mock(side_effect=estimate)
    fetch = Mock(side_effect=lambda **kw: dict(eventtime=clock(), status=job))
    feed = status.Feed(fetch, clock, fetch_metadata=read)
    feed.poll()
    feed.estimates.worker.join(1)
    clock.return_value += 1
    feed.poll()
    assert feed.current().remaining == 45
    clock.return_value += 1
    fetch.side_effect = TimeoutError
    feed.poll()
    assert feed.current() is ui.Notice.UNAVAILABLE
    fetch.side_effect = lambda **kw: dict(eventtime=clock(), status=job)
    if boundary == "duration":
        job["print_stats"]["total_duration"] = 0
    elif boundary == "name":
        job["print_stats"]["filename"] = "next.gcode"
    elif boundary == "gap":
        clock.return_value += status.DISPLAY_TTL - 2
    elif boundary == "uid":
        job["print_stats"]["uid"] = 2
    elif boundary == "size":
        job["virtual_sdcard"]["file_size"] = 460
    clock.return_value += 1
    feed.poll()
    feed.estimates.worker.join(1)
    if boundary == "same":
        assert feed.current().remaining == 45 and feed.current().finish and read.call_count == 1
    else:
        assert feed.current().remaining is None and read.call_count == 2
