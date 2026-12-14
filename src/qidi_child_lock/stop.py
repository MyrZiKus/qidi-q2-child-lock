"""Optional local software stop. Never send a queued script or an automatic retry."""

import json
import threading
import time
from http.client import HTTPConnection

from .ui import StopState, is_printing


def request_stop():
    connection = HTTPConnection("127.0.0.1", 7125, timeout=1.0)
    try:
        connection.request("POST", "/printer/emergency_stop", body=b"")
        reply = connection.getresponse()
        return reply.status == 200 and json.loads(reply.read(4097)) == {"result": "ok"}
    finally:
        connection.close()


class StopButton:
    def __init__(self, send=request_stop, clock=time.monotonic):
        self.send = send
        self.clock = clock
        self.worker = None
        self.state = StopState.READY
        self.deadline = 0

    def press(self, current):
        if self.worker and self.worker.is_alive():
            return
        self.deadline = self.clock() + 2.0
        self.state = StopState.SENDING
        self.ack = False

        def submit():
            try:
                # Read the latest local snapshot after scheduling, without HTTP.
                if self.clock() < self.deadline and is_printing(current()):
                    self.ack = self.send() is True and self.clock() < self.deadline
            except Exception:
                pass  # No response details or request data in logs.

        self.worker = threading.Thread(target=submit, daemon=True)
        try:
            self.worker.start()
        except RuntimeError:
            self.state = StopState.FAILED

    def poll(self):
        if self.state is StopState.SENDING:
            if not self.worker.is_alive():
                self.state = StopState.ACK if self.ack else StopState.FAILED
            elif self.clock() >= self.deadline:
                self.state = StopState.FAILED
        elif self.state is StopState.ACK and self.clock() >= self.deadline + 5:
            self.state = StopState.READY
        return self.state
