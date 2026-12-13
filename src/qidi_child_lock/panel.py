"""For cooperative panels only. The host owns STOP and never routes it through here."""

import threading
import time

from . import config, ui

PIN_BUDGET = 4.0
QUIET = 0.25


class PinCheck:
    """One result for one attempt. The worker has no access to the manager."""

    def __init__(self, cfg, digits, clock):
        self.deadline = clock() + PIN_BUDGET
        self.valid = None

        def verify():
            try:
                self.valid = config.verify(cfg, digits)
            except Exception:
                # Never put exceptions containing user data in the thread log.
                pass

        self.worker = threading.Thread(target=verify, daemon=True)
        self.worker.start()


class ActionLock:
    """Single UI thread. Gate ordinary actions before dispatch, never raw touch events.

    Use a stable widget object for both press and release. A new press, a screen
    change or relocking must cancel any outstanding gesture. The host calls tick
    with the actual contact state. A PIN result alone never grants a gesture.
    """

    def __init__(self, cfg, clock=time.monotonic):
        self._cfg = config.validate(cfg.copy())
        if not self._cfg["digest"]:
            raise ValueError("Set a PIN before using the panel")
        self.clock = clock
        self._attempt = None
        self._cancelled = False
        self.lock()
        if not self._cfg["auto"]:
            self._open()

    def cancel(self):
        self._ticket = self._control = None

    def lock(self):
        self.cancel()
        self._open_until = None
        self._quiet_since = None
        self._accepted = False
        self._cancelled = self._attempt is not None
        self._digits = ""
        self._until = None
        self.wrong = False

    def _open(self):
        self.cancel()
        self._accepted = False
        self._quiet_since = None
        self._open_until = (
            self.clock() + self._cfg["timeout"] if self._cfg["auto"] else float("inf")
        )

    @property
    def locked(self):
        if self._open_until is not None and self.clock() >= self._open_until:
            self.lock()
        return self._open_until is None

    @property
    def checking(self):
        return self._attempt is not None or self._accepted

    @property
    def count(self):
        return len(self._digits)

    def key(self, key):
        if not self.locked or self.checking or key not in ui.KEYS:
            return
        now = self.clock()
        if self._until is not None and now >= self._until:
            self._digits = ""
        self.wrong = False
        self._digits = ui.edit_pin(self._digits, key)
        self._until = now + ui.PIN_TIMEOUT
        if len(self._digits) == 4:
            digits, self._digits = self._digits, ""
            self._cancelled = False
            self._until = None
            self._attempt = PinCheck(self._cfg, digits, self.clock)

    def tick(self, *, contacts):
        """Nonblocking. Unknown contact state prevents completion of an unlock."""
        if not self.locked:
            return
        now = self.clock()
        if self._until is not None and now >= self._until:
            self.lock()
        attempt = self._attempt
        if attempt is not None:
            if now >= attempt.deadline:
                self._cancelled = True
            if attempt.worker.is_alive():
                return
            self._attempt = None
            if self._cancelled:
                return
            if attempt.valid is not True:
                self.wrong = True
                self._until = now + ui.PIN_TIMEOUT
                return
            self._accepted = True
            self._until = now + ui.PIN_TIMEOUT
        if self._accepted:
            if contacts is not False:
                self._quiet_since = None
            elif self._quiet_since is None:
                self._quiet_since = now
            elif now - self._quiet_since >= QUIET:
                self._until = None
                self._open()

    def begin(self, control):
        self.cancel()
        if control is None or self.locked:
            return None
        self._control, self._ticket = control, object()
        return self._ticket

    def finish(self, control, ticket):
        """Return permission once, for this physical gesture and this control only."""
        valid = ticket is not None and ticket is self._ticket and control is self._control
        self.cancel()
        if not valid or self.locked:
            return False
        self._open()
        return True
