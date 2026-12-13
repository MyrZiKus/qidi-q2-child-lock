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


def safe(result, now, previous):
    t = result["eventtime"]
    s = result["status"]
    names = s["heaters"]["available_heaters"]
    if not (
        number(t)
        and t > previous
        and 0 <= now - t <= MAX_AGE
        and s["webhooks"]["state"] == "ready"
        and s["idle_timeout"]["state"] == "Idle"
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
    conn = HTTPConnection("127.0.0.1", 7125, timeout=timeout)
    try:
        conn.request("GET", QUERY)
        response = conn.getresponse()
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
