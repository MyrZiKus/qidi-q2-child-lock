"""Display-only Moonraker data. No input, PIN or lease access."""

import json
import math
import threading
import time
from dataclasses import replace
from http.client import HTTPException
from urllib.parse import quote

from . import safety
from .ui import Fault, JobView, Notice, is_printing

DISPLAY_TTL = 4.0
INTERVAL = 1.0
STARTUP_LIMIT = 60.0
DISPLAY_QUERY = safety.QUERY + "&display_status=progress,message"


def klipper_clock():
    # Q2 Klipper timestamps events with CLOCK_MONOTONIC_RAW. The adjusted
    # CLOCK_MONOTONIC can lag it and make fresh samples appear to be in the future.
    return time.clock_gettime(time.CLOCK_MONOTONIC_RAW)


def display_snapshot(*, timeout):
    return safety.get_result(DISPLAY_QUERY, timeout)


def metadata(filename):
    return safety.get_result("/server/files/metadata?filename=" + quote(filename, safe=""), 2.5)


def short_text(text):
    if not isinstance(text, str):
        return ""
    return " ".join(text[:160].partition("\n")[0].split())


def layer_number(n):
    return n if type(n) is int and 1 <= n <= 99999 else None


def object_data(obj):
    return obj if isinstance(obj, dict) else {}


class Estimates:
    """Single metadata worker, independent of status requests and input leases."""

    def __init__(self, fetch, clock):
        self.fetch = fetch
        self.clock = clock
        self.worker = None
        self.reset()

    def reset(self):
        self.key = None
        self.duration = None
        self.result = {}
        self.retry = 0

    def current(self, status):
        stats = status["print_stats"]
        name = stats.get("filename")
        if not isinstance(name, str) or not name or len(name) > 512:
            self.reset()
            return {}
        size = status["virtual_sdcard"].get("file_size")
        key = (name, size, stats.get("uid"), stats.get("plateindex"))
        duration = stats.get("total_duration")
        if not safety.number(duration) or not 0 <= duration < 1e9:
            duration = None
        if key != self.key or (
            duration is not None and self.duration is not None and duration < self.duration
        ):
            self.reset()
            self.key = key
        if duration is not None:
            self.duration = duration
        cached = self.result.copy()
        if (
            "seconds" in cached
            or self.clock() < self.retry
            or (self.worker and self.worker.is_alive())
        ):
            return cached

        # A late response can only write into its original job's mailbox.
        mailbox = self.result

        def read():
            try:
                data = self.fetch(name)
                if data.get("filename") != name:
                    return
                if (
                    type(size) is int
                    and size > 0
                    and (type(data.get("size")) is not int or data["size"] != size)
                ):
                    return
                seconds = data.get("estimated_time")
                details = {}
                layers = layer_number(data.get("layer_count"))
                if layers is not None:
                    details["layers"] = layers
                if safety.number(seconds) and 0 < seconds <= 31 * 86400:
                    details["seconds"] = seconds
                # A retry may supply only time. Preserve earlier valid layers.
                mailbox.update(details)
            except Exception:
                pass  # The job remains visible without an estimate.

        self.retry = self.clock() + 30
        self.worker = threading.Thread(target=read, daemon=True)
        try:
            self.worker.start()
        except RuntimeError:
            self.worker = None
        return cached


def value(x, maximum):
    if not safety.number(x) or not 0 <= x <= maximum:
        raise ValueError("Invalid display value")
    return x


def job_progress(panel, sd):
    progress = panel.get("progress")
    if safety.number(progress) and 0 <= progress < 1:
        return progress
    # M73 can still report the previous job's 100% after a restart.
    # Use the current file position until the panel reports new progress.
    position = sd.get("progress")
    return position if safety.number(position) and 0 <= position <= 1 else None


def view(status, estimates=None, wall=time.time):
    stats = object_data(status.get("print_stats"))
    state = stats.get("state")
    hooks = status["webhooks"]
    if hooks["state"] == "startup" and state != "error":
        return Notice.STARTING
    if hooks["state"] not in ("ready", "startup"):
        # A previous file's error can survive a controller shutdown.
        message = short_text(hooks.get("state_message"))
        return Fault(message) if message else Notice.FAULT
    if state == "error":
        message = short_text(stats.get("message"))
        return Fault(message) if message else Notice.FAULT
    heaters = [status[key] for key in safety.HEATERS]
    temps = [value(h["temperature"], 999) for h in heaters]
    targets = [value(h["target"], 999) for h in heaters]
    sd = status["virtual_sdcard"]
    paused = status["pause_resume"]["is_paused"]
    if type(paused) is not bool or type(sd["is_active"]) is not bool:
        raise ValueError("Invalid job flags")
    if paused or state == "paused":
        label = "PAUSED"
    elif state == "printing" or sd["is_active"]:
        label = "PRINTING"
    elif state not in ("complete", "standby", "cancelled"):
        return Notice.UNAVAILABLE
    elif any(targets):
        label = "HEATING"
    elif max(temps) >= 40:
        label = "COOLING"
    elif state == "complete":
        label = "FINISHED"
    elif status["idle_timeout"]["state"] == "Idle":
        label = "IDLE"
    elif status["idle_timeout"]["state"] == "Ready":
        label = "STANDBY"
    else:
        label = "BUSY"
    percent = 0
    details = {}
    if label in ("PAUSED", "PRINTING"):
        panel = object_data(status.get("display_status"))
        progress = job_progress(panel, sd)
        percent = round(progress * 100) if progress is not None else None
        info = object_data(stats.get("info"))
        meta = estimates.current(status) if estimates else {}
        layer = layer_number(info.get("current_layer"))
        layers = layer_number(info.get("total_layer")) or meta.get("layers")
        if layer and layers and layer > layers:
            layer = layers = None
        filename = stats.get("filename")
        details.update(
            filename=short_text(filename.rsplit("/", 1)[-1]) if isinstance(filename, str) else "",
            layer=layer,
            layers=layers,
        )
        if label == "PAUSED":
            details["message"] = short_text(stats.get("message")) or short_text(
                panel.get("message")
            )
        if "seconds" in meta and progress is not None:
            seconds = round(meta["seconds"] * (1 - progress), 3)
            details["remaining"] = math.ceil(seconds / 60)
            if label == "PRINTING":
                details["finish"] = time.strftime("%H:%M", time.localtime(wall() + seconds))
    elif state == "complete":
        percent = 100
    return JobView(
        label, percent, *map(round, temps), targets=tuple(map(round, targets)), **details
    )


class Feed:
    """One writer publishes immutable pairs. Readers never wait for the worker."""

    def __init__(self, fetch=display_snapshot, clock=klipper_clock, *, fetch_metadata=metadata):
        self.fetch = fetch
        self.clock = clock
        self.estimates = Estimates(fetch_metadata, clock)
        self.startup_until = clock() + STARTUP_LIMIT
        self.restart_until = 0.0
        self.busy_pending = False
        self.latest = (-math.inf, Notice.STARTING)
        self.job_id = 0
        self.job_key = self.duration = None
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        # Do not join a blocked socket on the input release path.
        self.stop.set()

    def current(self):
        stamp, display = self.latest
        now = self.clock()
        if display is Notice.STARTING:
            if stamp == -math.inf:
                return display if now < self.startup_until else Notice.UNAVAILABLE
            if now >= self.restart_until:
                return Notice.UNAVAILABLE
        if not 0 <= now - stamp < DISPLAY_TTL:
            return Notice.UNAVAILABLE
        return display

    def track_job(self, status, display):
        # A repeat can begin between consecutive printing samples.
        if not is_printing(display):
            return display
        stats = status["print_stats"]
        key = (stats.get("filename"), stats.get("uid"), stats.get("plateindex"))
        seconds = stats.get("total_duration")
        if not safety.number(seconds) or not 0 <= seconds < 1e9:
            seconds = None
        if self.job_key is not None and (
            not is_printing(self.latest[1])
            or key != self.job_key
            or (seconds is not None and self.duration is not None and seconds < self.duration)
        ):
            self.job_id += 1
            self.duration = None
        self.job_key = key
        if seconds is not None:
            self.duration = seconds
        return replace(display, job_id=self.job_id)

    def boot_display(self, status, display):
        # Q2 can report idle_timeout=Printing for one poll during cold boot.
        # Keep only the standby label, never the previous temperatures.
        previous = self.current()
        self.busy_pending = (
            not self.busy_pending
            and isinstance(display, JobView)
            and display.state == "BUSY"
            and status["print_stats"]["state"] == "standby"
            and status["idle_timeout"]["state"] == "Printing"
            and self.clock() < self.startup_until
            and isinstance(previous, JobView)
            and previous.state == "STANDBY"
        )
        return replace(display, state="STANDBY") if self.busy_pending else display

    def poll(self):
        try:
            result = self.fetch(timeout=2.5)
            stamp = result["eventtime"]
            if not safety.number(stamp) or not 0 <= self.clock() - stamp < DISPLAY_TTL:
                raise ValueError("Stale status")
            if stamp <= self.latest[0]:
                return
            if self.clock() - self.latest[0] >= DISPLAY_TTL:
                self.estimates.reset()
            status = result["status"]
            display = self.boot_display(status, view(status, self.estimates))
            if display is Notice.STARTING:
                if self.latest[0] == -math.inf:
                    return  # Keep the original boot deadline.
                if not self.restart_until:
                    self.restart_until = self.clock() + STARTUP_LIMIT
            else:
                self.restart_until = 0.0
            if not isinstance(display, JobView) or display.state not in ("PRINTING", "PAUSED"):
                self.estimates.reset()
            self.latest = (stamp, self.track_job(status, display))
        except (OSError, HTTPException, json.JSONDecodeError, UnicodeDecodeError):
            # Only transient failures during boot get a grace period. A loss
            # after the first reading must be visible immediately.
            if self.latest[0] != -math.inf:
                self.unavailable()
        except Exception:
            self.unavailable()

    def unavailable(self):
        # Hide all live values immediately. Keep only the job-bound metadata
        # until the next sample revalidates its identity or the gap expires.
        stamp = self.latest[0]
        self.latest = (stamp, Notice.UNAVAILABLE)
        if self.clock() - stamp >= DISPLAY_TTL:
            self.estimates.reset()

    def _run(self):
        while not self.stop.is_set():
            start = self.clock()
            self.poll()
            self.stop.wait(max(0.1, INTERVAL - (self.clock() - start)))
