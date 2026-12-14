"""Input state machine with a separate expiring evdev owner. Forced release takes priority over draining."""

import logging
import time
from collections import deque

from . import config, ui
from .panel import QUIET, PinCheck
from .safety import MAX_AGE, LocalLease
from .touch import ContactActive

POLL = 0.25
MAX_PENDING_EVENTS = 4096


class Manager:
    def __init__(
        self,
        touch,
        overlay,
        guard,
        cfg,
        matrix,
        clock=time.monotonic,
        *,
        authorize=None,
        feed=None,
        stop=None,
        language="ru",
    ):
        self.touch, self.overlay, self.guard = touch, overlay, guard
        self.cfg, self.matrix, self.clock = config.validate(cfg), matrix, clock
        self.state = "open"
        self.authorize = authorize
        self.feed = feed
        self.stop = stop
        self.language = language
        self.stop_state = None
        self.feedback = None
        self.stop_wait_clear = False
        self.stop_queue_drained = False
        self.hold = ui.StopHold()
        self.lock_on_start = isinstance(guard, LocalLease) and cfg["auto"]
        self.view = None
        self.phase = 0
        self.activity = clock()
        self.pin = ""
        self.checking = None
        self.wrong = False
        self.next_check = 0
        self.keypad_until = None
        self.retry = 0
        self.events = deque()
        self.testing = False
        self.visible = False

    def close(self):
        # Faults always revoke input first. Normal drain has already removed
        # the overlay and checked for contacts across that display fence.
        try:
            self.touch.release()
        finally:
            self.visible = False
            self.events.clear()
            self.stop_state = None
            self.feedback = None
            if self.stop:
                self.stop.reset()
            self.stop_wait_clear = False
            self.stop_queue_drained = False
            self.hold.cancel()
            self.checking = None
            self.keypad_until = None
            self.testing = False
            self.state = "open"
            self.pin = ""
            self.wrong = False
            self.activity = self.clock()
            if self.overlay:
                self.overlay.close()

    def check_age(self):
        if self.clock() - self.guard.last >= MAX_AGE:
            raise TimeoutError("Input permission expired")

    def renew(self):
        if not self.guard.renew():
            return False
        self.touch.renew(self.guard.last)
        self.next_check = self.clock() + POLL
        return True

    def lock(self, test=False):
        if (
            self.state != "open"
            or (not test and not self.cfg["digest"])
            or self.clock() - self.activity < QUIET
            or not self.guard.acquire()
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
                self.touch.grab(self.guard.last)
            except ContactActive:
                self.close()
                return False
            if self.overlay:
                if self.feed is not None:
                    self.view = self.feed.current()
                elif isinstance(self.guard, LocalLease):
                    self.view = ui.Notice.UNAVAILABLE
                if self.stop and not test and ui.is_printing(self.view):
                    self.stop_state = self.stop.poll()
                frame = ui.render(
                    keypad=test, job=self.view, stop=self.stop_state, language=self.language
                )
                self.check_age()
                self.overlay.show(frame)
                if self.clock() - self.guard.last >= MAX_AGE:
                    self.close()
                    return False
                self.discard_transition_input()
                self.visible = True
            self.testing = test
            self.state = "test" if test else "locked"
            self.lock_on_start = False
            self.activity = self.clock()
            if not self.renew():
                self.close()
                return False
            logging.info("Touch captured")
            return True
        except BaseException:
            self.close()
            raise

    def discard_transition_input(self):
        # A stock-screen touch can arrive between EVIOCGRAB and the first
        # completed display commit. Track its release without acting on it.
        remaining = MAX_PENDING_EVENTS
        frames = self.touch.frames
        while self.touch.pending():
            self.check_age()
            events = self.touch.read()
            if not events or len(events) > remaining:
                raise OSError("Unstable input during first frame")
            remaining -= len(events)
            for event in events:
                frames.feed(*event)
        if frames.live or frames.end is not None or frames.partial:
            frames.invalid = True
            frames.started.clear()
        self.check_age()

    def unlock(self):
        # STOP stays visible and operable until the last contact clears.
        # A PIN result must not reset a hold already in progress.
        self.checking = None
        self.lock_on_start = False
        self.activity = self.clock()
        self.pin = ""
        if self.state not in ("open", "draining"):
            self.state = "draining"
            if self.overlay:
                self.paint()

    def paint(self):
        draining = self.state == "draining"
        frame = ui.render(
            4 if self.checking else len(self.pin),
            self.wrong,
            draining=draining,
            keypad=draining or self.keypad_until is not None,
            job=self.view,
            checking=self.checking is not None,
            stop=self.stop_state,
            feedback=self.feedback,
            hold=self.hold.progress,
            phase=self.phase,
            language=self.language,
        )
        self.check_age()
        self.overlay.paint(frame)
        self.check_age()

    def key(self, key):
        if self.state != "locked" or key is None or self.checking is not None:
            return
        if self.keypad_until is None:
            if key != "PIN":
                return
        elif key == "PIN":
            return
        self.keypad_until = self.clock() + ui.PIN_TIMEOUT
        self.wrong = False
        self.pin = ui.edit_pin(self.pin, key)
        if len(self.pin) == 4:
            self.checking = PinCheck(self.cfg.copy(), self.pin, self.clock)
            self.pin = ""
        self.paint()

    def poll_pin(self):
        attempt = self.checking
        if self.clock() >= attempt.deadline:
            raise TimeoutError("PIN worker stalled")
        if attempt.worker.is_alive():
            return
        self.check_age()
        self.checking = None
        if attempt.valid is True:
            self.unlock()
        elif attempt.valid is False:
            self.wrong = True
            self.paint()
        else:
            raise RuntimeError("PIN verification failed")

    def step(self):
        try:
            self._step()
        except BaseException:
            self.close()
            raise

    def stop_report(self):
        frames = self.touch.frames
        if self.stop_wait_clear:
            # Only trust a complete release after the pre-paint backlog.
            # The next report in this very read may be a fresh press.
            if self.stop_queue_drained and not frames.live and not frames.button:
                self.stop_wait_clear = False
            return
        if frames.invalid or len(frames.live) != 1 or not frames.button:
            self.hold.cancel()
            return
        slot = next(iter(frames.live))
        point = ui.screen_point(frames.xy[slot], self.matrix)
        if frames.pressed and self.stop_state is not ui.StopState.SENDING:
            self.hold.begin(point, self.clock())
        else:
            self.hold.move(point)

    def poll_stop(self, previous):
        # A press may have begun before the first printing frame was painted.
        # Keep parsing PIN input, but require a clean boundary for STOP.
        if self.stop_wait_clear:
            clear = self.touch.clear()
            if not self.touch.pending():
                self.stop_queue_drained = True
                if clear:
                    self.stop_wait_clear = False
        # A stationary Goodix contact can be silent. Consume all available
        # reports (including releases) before considering the deadline.
        if self.hold.started is not None and not self.touch.frames.partial:
            if not self.touch.pending():
                self.check_age()
                if self.hold.advance(self.clock()):
                    # The input RPC may have crossed the telemetry deadline.
                    current = self.feed.current()
                    if not ui.is_printing(current) or current.job_id != self.view.job_id:
                        self.set_view(current)
                        return
                    job_id = current.job_id

                    def same_job():
                        latest = self.feed.current()
                        return (
                            latest if ui.is_printing(latest) and latest.job_id == job_id else None
                        )

                    self.stop.press(same_job)
                    self.checking = self.keypad_until = None
                    self.pin, self.wrong = "", False
                    self.events.clear()
        state = self.stop.poll()
        if state != self.stop_state or previous != self.hold.progress:
            self.stop_state = state
            self.paint()

    def read_feedback(self):
        state = self.stop.poll() if self.stop and not self.testing else None
        return state if state and state.value else None

    def set_view(self, current):
        if not ui.is_printing(current):
            self.hold.cancel()
            self.stop_state = None
            self.feedback = self.read_feedback()
        elif (
            self.stop
            and not self.testing
            and (self.stop_state is None or self.view.job_id != current.job_id)
        ):
            self.hold.cancel()
            self.stop.reset()
            self.feedback = None
            self.stop_state = self.stop.poll()
            self.stop_wait_clear = True
            self.stop_queue_drained = False
        self.view = current
        self.paint()

    def _step(self):
        now = self.clock()
        if self.state != "open":
            if now - self.guard.last > MAX_AGE or (now >= self.next_check and not self.renew()):
                if self.testing:
                    raise RuntimeError("Trial lost safety clearance")
                self.close()
                logging.warning("Safety clearance lost")
                return
            if self.visible:
                self.overlay.check()
                self.check_age()
        batch = self.touch.read()
        had_events = bool(batch or self.events)
        if had_events:
            self.activity = self.clock()
        if self.state == "open":
            self.events.clear()
            if (
                self.cfg["auto"]
                and now >= self.retry
                and now - self.activity >= (QUIET if self.lock_on_start else self.cfg["timeout"])
            ):
                self.retry = now + 5
                self.lock()
            return
        self.check_age()
        if len(batch) + len(self.events) > MAX_PENDING_EVENTS:
            raise OSError("Input backlog exceeded")
        previous = self.hold.progress
        for event in batch:
            tap = self.touch.frames.feed(*event)
            if self.stop_state is not None and self.visible and not self.touch.frames.partial:
                self.stop_report()
            if tap and self.state == "locked":
                self.events.append(tap)
        if self.visible and self.state in ("locked", "draining") and self.feed is not None:
            current = self.feed.current()
            if current != self.view:
                self.set_view(current)
            elif (
                current is ui.Notice.STARTING
                and self.state == "locked"
                and self.keypad_until is None
            ):
                phase = int(now * 2) % 3
                if phase != self.phase:
                    self.phase = phase
                    self.paint()
        if self.stop_state is not None and self.visible:
            self.poll_stop(previous)
        elif self.feedback is not None and self.visible:
            feedback = self.read_feedback()
            if feedback != self.feedback:
                self.feedback = feedback
                self.paint()
        if self.checking is not None:
            self.poll_pin()
        if self.checking is not None:
            return
        if (
            self.state == "locked"
            and self.keypad_until is not None
            and self.clock() >= self.keypad_until
        ):
            self.keypad_until = None
            self.pin, self.wrong = "", False
            self.paint()
        # A single read can contain multiple complete contacts. Keep their
        # order, but run at most one expensive PIN verification per safety tick.
        # Taps already in this read predate the keypad. Parse the entire
        # batch for contact tracking, without treating any as visible digits.
        keypad = self.keypad_until is not None
        while self.events:
            tap = self.events.popleft()
            if tap and self.state == "locked":
                key = ui.hit(tap, self.matrix, keypad=keypad)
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
                self.check_age()
                if self.touch.pending() or not self.touch.clear():
                    self.activity = self.clock()
                    return
            self.close()
            logging.info("Touch released")
