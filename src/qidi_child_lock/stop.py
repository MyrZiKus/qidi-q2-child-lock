"""Optional local software stop. Never send a queued script or an automatic retry."""

import json
import threading
import time
from http.client import HTTPConnection

from .ui import StopState, is_printing

RESULT_SECONDS = 5.0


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
        self.sent = False

    def reset(self):
        # Detach the old result without freeing an occupied worker slot.
        self.state = StopState.READY

    def press(self, current):
        if self.worker and self.worker.is_alive():
            return
        self.deadline = self.clock() + 2.0
        self.state = StopState.SENDING
        self.sent = False
        self.ack = False

        def submit():
            try:
                # Read the latest local snapshot after scheduling, without HTTP.
                if (
                    self.clock() < self.deadline
                    and is_printing(current())
                    and self.state is StopState.SENDING
                ):
                    self.sent = True
                    self.ack = self.send() is True and self.clock() < self.deadline
            except Exception:
                pass  # No response details or request data in logs.

        self.worker = threading.Thread(target=submit, daemon=True)
        try:
            self.worker.start()
        except RuntimeError:
            self.reset()

    def poll(self):
        if self.state is StopState.SENDING:
            if not self.worker.is_alive() or self.clock() >= self.deadline:
                if not self.sent:
                    self.reset()
                else:
                    self.state = StopState.ACK if self.ack else StopState.FAILED
                    self.result_until = self.clock() + RESULT_SECONDS
        elif self.state in (StopState.ACK, StopState.FAILED) and self.clock() >= self.result_until:
            self.reset()
        return self.state
