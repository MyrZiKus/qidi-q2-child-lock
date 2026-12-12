"""Single-owner input state machine. Forced release takes priority over draining."""

import logging
import time
from collections import deque

from . import config, ui
from .safety import MAX_AGE
from .touch import ContactActive

QUIET = 0.25
POLL = 0.25


class Manager:
    def __init__(self, touch, overlay, guard, cfg, matrix, clock=time.monotonic, *, authorize=None):
        self.touch, self.overlay, self.guard = touch, overlay, guard
        self.cfg, self.matrix, self.clock = config.validate(cfg), matrix, clock
        self.state = "open"
        self.authorize = authorize
        self.activity = clock()
        self.pin = ""
        self.wrong = False
        self.next_check = 0
        self.retry = 0
        self.events = deque()
        self.testing = False
        self.visible = False

    def close(self):
        try:
            if self.overlay:
                self.overlay.close()
        finally:
            self.visible = False
            self.touch.release()
            self.events.clear()
            self.testing = False
            self.state = "open"
            self.pin = ""
            self.wrong = False
            self.activity = self.clock()

    def permitted(self):
        if not self.guard.check(renew=self.state != "open"):
            return False
        self.next_check = self.clock() + POLL
        return True

    def lock(self, test=False):
        if (
            self.state != "open"
            or (not test and not self.cfg["digest"])
            or self.clock() - self.activity < QUIET
            or not self.permitted()
        ):
            return False
        try:
            if self.overlay:
                self.overlay.prepare()
            if (
                self.authorize is not None and not self.authorize(self.cfg)
            ) or self.clock() - self.guard.last >= MAX_AGE:
                self.close()
                return False
            try:
                self.touch.grab()
            except ContactActive:
                self.close()
                return False
            if self.overlay:
                self.overlay.show(ui.render())
                self.visible = True
            self.testing = test
            self.state = "test" if test else "locked"
            self.activity = self.clock()
            if not self.permitted():
                self.close()
                return False
            logging.info("Touch captured")
            return True
        except BaseException:
            self.close()
            raise

    def unlock(self):
        self.activity = self.clock()
        self.pin = ""
        if self.state not in ("open", "draining"):
            self.state = "draining"
            if self.overlay:
                self.overlay.paint(ui.render(draining=True))

    def key(self, key):
        if self.state != "locked" or key is None:
            return
        self.wrong = False
        if key == "C":
            self.pin = ""
        elif key == "<":
            self.pin = self.pin[:-1]
        elif key in "0123456789":
            self.pin += key
        if len(self.pin) == 4:
            if config.verify(self.cfg, self.pin):
                self.unlock()
                return
            self.pin, self.wrong = "", True
        self.overlay.paint(ui.render(len(self.pin), self.wrong))

    def step(self):
        try:
            self._step()
        except BaseException:
            self.close()
            raise

    def _step(self):
        now = self.clock()
        if self.state != "open":
            if now - self.guard.last > MAX_AGE or (now >= self.next_check and not self.permitted()):
                logging.warning("Safety clearance lost")
                if self.testing:
                    raise RuntimeError("Trial lost safety clearance")
                self.close()
                return
            if self.visible:
                self.overlay.check()
        if not self.events:
            self.events.extend(self.touch.read())
        had_events = bool(self.events)
        if had_events:
            self.activity = self.clock()
        if self.state == "open":
            self.events.clear()
            if (
                self.cfg["auto"]
                and now >= self.retry
                and now - self.activity >= self.cfg["timeout"]
            ):
                self.retry = now + 5
                self.lock()
            return
        # A single read can contain multiple complete contacts. Keep their
        # order, but run at most one expensive PIN verification per safety tick.
        while self.events:
            tap = self.touch.frames.feed(*self.events.popleft())
            if tap and self.state == "locked":
                key = ui.hit(tap, self.matrix)
                verifying = len(self.pin) == 3 and key is not None and key.isdigit()
                self.key(key)
                if verifying:
                    break
        if (
            self.state == "draining"
            and not had_events
            and self.clock() - self.activity >= QUIET
            and self.touch.clear()
            and not self.touch.pending()
        ):
            # RMFB can block for a refresh. A new contact during that interval
            # must still go to us. Check hardware again after the display fence.
            if self.visible:
                self.overlay.close()
                self.visible = False
                if self.touch.pending() or not self.touch.clear():
                    self.activity = self.clock()
                    return
            self.close()
            logging.info("Touch released")
