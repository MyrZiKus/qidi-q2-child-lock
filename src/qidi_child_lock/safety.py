"""Separate local liveness from the cold-idle policy used for qualification."""

import json
import threading
import time
from http.client import HTTPConnection
from urllib.parse import quote

HEATERS = ("extruder", "heater_bed", "heater_generic chamber")
OBJECTS = (
    "webhooks",
    "idle_timeout",
    "print_stats",
    "virtual_sdcard",
    "pause_resume",
    "heaters",
) + HEATERS
QUERY = "/printer/objects/query?" + "&".join(map(quote, OBJECTS))
MAX_AGE = 0.65
REQUEST_BUDGET = 0.25
MAX_RESPONSE = 65536


def number(x):
    return type(x) in (int, float)


def safe(result, now, previous, *, allow_ready=False):
    t = result["eventtime"]
    s = result["status"]
    names = s["heaters"]["available_heaters"]
    if not (
        number(t)
        and t > previous
        and 0 <= now - t <= MAX_AGE
        and s["webhooks"]["state"] == "ready"
        and s["idle_timeout"]["state"] in (("Idle", "Ready") if allow_ready else ("Idle",))
        and s["print_stats"]["state"] in ("standby", "complete", "cancelled")
        and s["virtual_sdcard"]["is_active"] is False
        and s["pause_resume"]["is_paused"] is False
        and type(names) is list
        and sorted(names) == sorted(HEATERS)
    ):
        return False
    for name in HEATERS:
        h = s[name]
        if not (
            number(h["temperature"])
            and 0 < h["temperature"] < 40
            and all(number(h[k]) and h[k] == 0 for k in ("power", "target"))
        ):
            return False
    return True


def snapshot(*, timeout=REQUEST_BUDGET):
    return get_result(QUERY, timeout)


def get_result(path, timeout):
    conn = HTTPConnection("127.0.0.1", 7125, timeout=timeout)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status == 404 or 500 <= response.status < 600:
            raise ConnectionError("Printer status endpoint not ready")
        if response.status != 200:
            raise ValueError("No current status")
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError("Oversized status")
        return json.loads(raw)["result"]
    finally:
        conn.close()


class LocalLease:
    """Only the main event loop may renew. A late tick cannot revive a grab."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.last = -1

    def acquire(self):
        self.last = self.clock()
        return True

    def renew(self):
        now = self.clock()
        if self.last < 0 or not 0 <= now - self.last < MAX_AGE:
            return False
        self.last = now
        return True


class TrialGuard:
    """Local input heartbeat plus a separate, one-way cold-bench veto."""

    MAX_GAP = 1.6
    PREFLIGHT = 4.0

    def __init__(self, fetch=snapshot, clock=time.monotonic, *, allow_ready=False):
        self.allow_ready = allow_ready
        self.fetch = fetch
        self.clock = clock
        self.lease = LocalLease(clock)
        self.latest = (-1, 0)
        self.done = threading.Event()
        self.ready = threading.Event()
        self.worker = threading.Thread(target=self._read, daemon=True)

    @property
    def last(self):
        return self.lease.last

    def __enter__(self):
        self.worker.start()
        return self

    def __exit__(self, *_):
        # A blocked reader cannot delay release or extend the local timer.
        self.done.set()

    def _read(self):
        try:
            while not self.done.is_set():
                previous, count = self.latest
                result = self.fetch(timeout=self.MAX_GAP)
                now = self.clock()
                if (count and now - previous >= self.MAX_GAP) or not safe(
                    result, now, previous, allow_ready=self.allow_ready
                ):
                    return
                self.latest = (result["eventtime"], count + 1)
                if count >= 1:
                    self.ready.set()
                self.done.wait(0.05)
        except Exception:
            pass  # Never log printer data. Any fault terminates this trial.
        finally:
            self.done.set()
            self.ready.set()

    def permitted(self, *, initial=False):
        stamp, count = self.latest
        age = self.clock() - stamp
        if self.done.is_set() or count < 2 or not 0 <= age < self.MAX_GAP:
            return False
        return not initial or age < MAX_AGE

    def acquire(self):
        return self.permitted(initial=True) and self.lease.acquire()

    def renew(self):
        return self.permitted() and self.lease.renew()


class Guard:
    def __init__(self, fetch=snapshot, clock=time.monotonic):
        self.fetch, self.clock = fetch, clock
        self.last = -1
        self.worker = None

    def acquire(self):
        # A single query just before a slow firmware tick can look fast.
        return self.check() and self.check(renew=True)

    def renew(self):
        return self.check(renew=True)

    def check(self, renew=False):
        # Socket timeouts apply to individual operations. Bound the total wait
        # as well, even if a response arrives one byte at a time.
        start = self.clock()
        deadline = start + REQUEST_BUDGET
        if renew:
            deadline = min(deadline, self.last + MAX_AGE)
        if start >= deadline or (self.worker and self.worker.is_alive()):
            return False

        reply = []

        def read_once():
            try:
                reply.append(self.fetch())
            except Exception:
                pass  # An empty reply denies the grab. Never log response data.

        self.worker = threading.Thread(target=read_once, daemon=True)
        self.worker.start()
        self.worker.join(max(0, deadline - self.clock()))
        now = self.clock()
        if self.worker.is_alive() or not reply or now >= deadline:
            return False
        try:
            result = reply[0]
            if safe(result, now, self.last):
                self.last = result["eventtime"]
                return True
        except Exception:
            pass
        return False
