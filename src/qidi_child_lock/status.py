"""Display-only Moonraker data. No input, PIN or lease access."""

import math
import threading
import time

from . import safety
from .ui import JobView, Notice

DISPLAY_TTL = 4.0
INTERVAL = 1.0
STARTUP_LIMIT = 60.0


def value(x, maximum):
    if not safety.number(x) or not 0 <= x <= maximum:
        raise ValueError("Invalid display value")
    return x


def view(status):
    if status["webhooks"]["state"] != "ready":
        return Notice.FAULT
    state = status["print_stats"]["state"]
    if state == "error":
        return Notice.FAULT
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
    if label in ("PAUSED", "PRINTING"):
        percent = round(value(sd["progress"], 1) * 100)
    elif state == "complete":
        percent = 100
    return JobView(label, percent, *map(round, temps))


class Feed:
    """One writer publishes immutable pairs. Readers never wait for the worker."""

    def __init__(self, fetch=safety.snapshot, clock=time.monotonic):
        self.fetch = fetch
        self.clock = clock
        self.startup_until = clock() + STARTUP_LIMIT
        self.latest = (-math.inf, Notice.STARTING)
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
        if display is Notice.STARTING and self.clock() < self.startup_until:
            return display
        if not 0 <= self.clock() - stamp < DISPLAY_TTL:
            return Notice.UNAVAILABLE
        return display

    def poll(self):
        try:
            result = self.fetch(timeout=2.5)
            stamp = result["eventtime"]
            if not safety.number(stamp) or not 0 <= self.clock() - stamp < DISPLAY_TTL:
                raise ValueError("Stale status")
            if stamp <= self.latest[0]:
                return
            status = result["status"]
            if (
                self.latest[1] is Notice.STARTING
                and status.get("webhooks", {}).get("state") == "startup"
                and status.get("print_stats", {}).get("state") != "error"
            ):
                return
            self.latest = (stamp, view(status))
        except OSError:
            # Only initial connection failures get a grace period. A loss
            # after the first reading must be visible immediately.
            if self.latest[1] is not Notice.STARTING:
                self.latest = (self.latest[0], Notice.UNAVAILABLE)
        except Exception:
            self.latest = (self.latest[0], Notice.UNAVAILABLE)

    def _run(self):
        while not self.stop.is_set():
            start = self.clock()
            self.poll()
            self.stop.wait(max(0.1, INTERVAL - (self.clock() - start)))
