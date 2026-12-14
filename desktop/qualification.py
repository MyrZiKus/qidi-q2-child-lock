"""Supervised Windows setup session. Only the Q2 sees raw touch coordinates."""

import json
import select
import subprocess
import sys
from contextlib import closing

import diagnostics
import firmware
import inspection
import maintenance as m

from qidi_child_lock import config, display, language, runtime, touch, ui

TARGETS = ((32, 32), (448, 32), (448, 240), (32, 240), (240, 136))
KEYS = "160"
ERROR = "Panel trial incomplete"


def calibration(taps):
    """Fit the four corners, then check both ends of each tap and the independent center."""
    if len(taps) != len(TARGETS):
        raise ValueError(ERROR)
    points = [tuple((a + b) / 2 for a, b in zip(start, end)) for start, end in taps]
    tl, tr, br, bl = points[:4]

    def axis(k):
        return (
            (tr[k] + br[k] - tl[k] - bl[k]) / (2 * 416),
            (bl[k] + br[k] - tl[k] - tr[k]) / (2 * 208),
            sum(p[k] for p in points[:4]) / 4,
        )

    a, b, x = axis(0)
    d, e, y = axis(1)
    det = a * e - b * d
    if not det:
        raise ValueError(ERROR)
    matrix = [
        e / det,
        -b / det,
        240 - (e * x - b * y) / det,
        -d / det,
        a / det,
        136 - (a * y - d * x) / det,
    ]
    config.validate_matrix(matrix)
    for tap, (u, v) in zip(taps, TARGETS):
        for point in tap:
            px, py = ui.screen_point(point, matrix)
            if abs(px - u) > 14 or abs(py - v) > 14:
                raise ValueError(ERROR)
    return matrix


def picture(index, keypad):
    frame = ui.Frame(language.current())
    english = frame.language == "en"
    if keypad:
        frame.text("Keypad test" if english else "Тест клавиатуры", 12, 68, 184, align="center")
        frame.text(("Tap " if english else "Нажмите ") + KEYS[index], 12, 111, 184, align="center")
        for i in range(len(KEYS)):
            frame.bar(49 + i * 38, 149, 34, 4, 0x39D9FF if i <= index else 0x344256)
        frame.text(f"{index + 1} / {len(KEYS)}", 12, 186, 184, align="center")
        for key, (left, top, _, height) in ui.KEYS.items():
            frame.tile("key" + key, left, top + height // 2)
        x, y, w, h = ui.KEYS[KEYS[index]]
        for top in (y, y + h - 3):
            frame.bar(x, top, w, 3, 0x39D9FF)
        for left in (x, x + w - 3):
            frame.bar(left, y, 3, h, 0x39D9FF)
    else:
        x, y = TARGETS[index]
        frame.bar(x - 20, y - 20, 41, 41, 0x207CCB)
        frame.bar(x - 17, y - 17, 35, 35, ui.BG)
        frame.bar(x - 12, y - 1, 25, 3, 0xFFFFFF)
        frame.bar(x - 1, y - 12, 3, 25, 0xFFFFFF)
        frame.text(
            "Tap the cross" if english else "Коснитесь крестика", 0, 78, ui.W, align="center"
        )
        frame.text(f"{index + 1} / {len(TARGETS)}", 0, 193, ui.W, align="center")
    return bytes(frame.pixels)


class TrialOverlay(display.Overlay):
    def show(self, pixels):
        super().show(self.first)


class TrialFrames(touch.Frames):
    def feed(self, *event):
        tap = super().feed(*event)
        if tap:
            self.taps.append(tap)
        return tap


class TrialInput(runtime.InputOwner):
    def grab(self, stamp):
        super().grab(stamp)
        self.frames = TrialFrames(self.frames.slot, *zip(*self.frames.xy))
        self.frames.taps = []


class TrialManager(runtime.Manager):
    def lock(self, test=False):
        if not test or not super().lock(test=True):
            return False
        # Ignore events read during the transition from the vendor display.
        self.touch.frames.taps.clear()
        self.samples = []
        return True

    def _step(self):
        super()._step()
        if self.state != "test":
            return
        taps = self.touch.frames.taps
        if not taps:
            return
        if len(taps) != 1:
            raise ValueError(ERROR)
        tap = taps.pop()
        index = len(self.samples)
        if self.matrix is not None and ui.hit(tap, self.matrix) != KEYS[index]:
            raise ValueError(ERROR)
        self.samples.append(tap)
        if index + 1 == len(self.pictures):
            self.unlock()
        else:
            self.check_age()
            self.overlay.paint(self.pictures[index + 1])
            self.check_age()


def bench(plane, matrix):
    """Child process. Keep the existing ten-second alarm, input lease and cold-idle veto."""
    pictures = [picture(i, matrix is not None) for i in range(len(KEYS if matrix else TARGETS))]
    overlay = TrialOverlay(plane)
    overlay.first = pictures[0]
    with closing(TrialInput()) as device, runtime.TrialGuard(allow_ready=True) as guard:
        manager = TrialManager(
            device,
            overlay,
            guard,
            config.DEFAULT,
            matrix,
            authorize=lambda _: guard.permitted(initial=True),
            language=language.current(),
        )
        manager.pictures = pictures
        try:
            runtime.trial(manager, lambda: False)
        finally:
            manager.close()
    if len(manager.samples) != len(pictures):
        raise ValueError(ERROR)
    return matrix if matrix is not None else calibration(manager.samples)


def trial(root, mutex, plane, matrix=None):
    try:
        # Inherit the panel mutex even if setup disconnects during a capture.
        raw = subprocess.check_output(
            [
                sys.executable,
                "-IB",
                "-c",
                "import sys,json; sys.path[:0]=['desktop','src']; import qualification as q; "
                "print(json.dumps(q.bench(*json.load(sys.stdin))))",
            ],
            input=json.dumps([plane, matrix]),
            text=True,
            cwd=root,
            pass_fds=(mutex,),
            timeout=23,
            stderr=subprocess.DEVNULL,
        )
        result = json.loads(raw)
        config.validate_matrix(result)
        if matrix is not None and result != matrix:
            raise ValueError(ERROR)
        return result
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError(ERROR) from None


def inspect(root):
    if (m.APP / ".pending.json").exists() or (m.APP / ".pending.json").is_symlink():
        raise ValueError(m.RECOVERY)
    if not firmware.matches_package(root):
        raise ValueError("Startup requires matching files")
    firmware.verify_unit(root)
    state, boot = inspection.service("qidi-child-lock")
    if state != "inactive" or boot not in ("enabled", "disabled"):
        raise ValueError("Unexpected service state")
    if inspection.service("qidi-client")[0] != "active":
        raise ValueError("Stock service required")
    settings = firmware.startup_config()
    version = runtime.platform_check()
    if not diagnostics.firmware_version(version):
        raise ValueError("Unsupported Q2 firmware version format")
    old = m.private_text(config.PROFILE)
    if old is not None:
        inspection.profile_state(json.loads(old), version)
    with closing(touch.Touch()) as device:
        crtc, planes, kind = display.probe()
        return (version, min(planes), boot, settings, old, device.path, crtc, kind)


def prompt(stage, info, choices):
    print("Q2-GUIDE", stage, *info, flush=True)
    if not select.select([sys.stdin], [], [], 180)[0]:
        raise ValueError("Panel session expired")
    answer = sys.stdin.buffer.readline(32)
    for choice in choices:
        if answer == (choice + "\n").encode():
            return choice
    raise ValueError("Panel session expired")


def run(root, check_idle):
    m.directories()
    with m.panel_lock() as mutex:
        original = inspect(root)
        version, plane, boot, settings, old, *_ = original
        start = "off" if boot == "disabled" else "auto" if settings["auto"] else "manual"
        info = (version, plane, start)

        def recheck():
            if inspect(root) != original:
                raise ValueError("Panel environment changed")
            check_idle()

        prompt("targets", info, ("targets",))
        recheck()
        matrix = trial(root, mutex, plane)
        prompt("keys", info, ("keys",))
        recheck()
        trial(root, mutex, plane, matrix)
        mode = prompt("save", info, ("panel", "stock"))
        recheck()
        panel = mode == "panel"
        profile = dict(
            firmware=version,
            plane=plane,
            matrix=matrix,
            input_verified=True,
            overlay_verified=True,
            active_states_verified=False,
            emergency_route_verified=mode == "stock",
            mode="continuous" if panel else "cold-idle",
            stop_button=panel or bool(old and json.loads(old).get("stop_button")),
            allow_continuous_with_panel_stop=panel,
        )
        config.profile(profile, version, "daemon")
        try:
            m.atomic_write(config.PROFILE, json.dumps(profile) + "\n", 0o600)
            if config.profile(config.read(config.PROFILE), version, "daemon") != profile:
                raise ValueError("Panel write failed")
        except (ValueError, OSError, KeyError):
            m.set_private(config.PROFILE, old)
            raise ValueError("Panel write failed") from None
        print("Q2-QUALIFIED", mode, start)
