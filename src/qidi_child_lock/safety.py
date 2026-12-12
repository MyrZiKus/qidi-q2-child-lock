"""One local, read-only snapshot. Any failure revokes permission."""

import json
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


def snapshot():
    conn = HTTPConnection("127.0.0.1", 7125, timeout=0.25)
    try:
        conn.request("GET", QUERY)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("No current status")
        return json.loads(response.read(65537))["result"]
    finally:
        conn.close()


class Guard:
    def __init__(self, fetch=snapshot, clock=time.monotonic):
        self.fetch, self.clock = fetch, clock
        self.last = -1

    def check(self):
        try:
            result = self.fetch()
            if safe(result, self.clock(), self.last):
                self.last = result["eventtime"]
                return True
        except Exception:
            pass
        return False
