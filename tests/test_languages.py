"""Verify the bundled Manrope atlas and the actual XR24 frames without Pillow or Tk."""

import hashlib
import runpy
from pathlib import Path

import pytest

from qidi_child_lock import art, ui

STATES = ("PRINTING", "PAUSED", "FINISHED", "HEATING", "COOLING", "BUSY", "IDLE", "STANDBY")
PRINT = ui.JobView(
    "PRINTING",
    100,
    999,
    999,
    999,
    targets=(999, 999, 999),
    filename="Рама-Test_01" * 20,
    layer=99999,
    layers=99999,
    remaining=743 * 60 + 59,
    finish="23:59",
)


def region(frame, x, y, width, height):
    return b"".join(
        frame[4 * (row * ui.W + x) : 4 * (row * ui.W + x + width)] for row in range(y, y + height)
    )


def test_catalog_is_complete_and_atlas_is_current():
    generator = runpy.run_path(str(Path(__file__).parents[1] / "demo/build_art.py"))
    captions = generator["CAPTIONS"]
    assert hashlib.sha256(repr(captions).encode("utf-8")).hexdigest() == art.CAPTIONS_SHA256
    for ru, en in captions.values():
        assert ru.strip() and en.strip() and ru != en
        assert all("detail" + str(ord(ch)) in art.TILES for ch in ru + en)
    assert all(str(int(ui.STOP_SECONDS)) in text for text in captions["hold"])

    states = {*STATES, *(notice.name for notice in ui.Notice)}
    messages = {"PIN", "CHECK", "LIFT", "WRONG", *(s.name for s in ui.StopState if s.value)}
    expected = {
        "keyC",
        "header",
        "open",
        "hint",
        "stop",
        "compact-left",
        "title-PRINTING",
        "title-PAUSED",
        "metric-layer",
        "metric-end",
        "metric-left",
        *("empty-" + name for name in ("IDLE", "STARTING", "FAULT", "UNAVAILABLE")),
        *(prefix + state for prefix in ("compact-", "status-") for state in states),
        *(prefix + msg for prefix in ("pin-", "feedback-") for msg in messages),
        *(prefix + str(i) for prefix in ("card", "row", "sensor-") for i in range(3)),
    }
    assert {key[3:] for key in art.TILES if key.startswith("en-")} == expected
    for name in expected:
        assert art.TILES[name][:2] == art.TILES["en-" + name][:2]
        assert ui.bitmap(name) != ui.bitmap("en-" + name)


@pytest.mark.parametrize("language", ["ru", "en"])
def test_units_and_long_values_fit(language):
    assert ui.duration(None, language) == "—"
    assert ui.duration(5, language) == ("5 мин" if language == "ru" else "5 min")
    assert ui.duration(124, language) == ("2 ч 04 мин" if language == "ru" else "2 h 04 min")
    for face, width, text in (
        ("left", 137, ui.duration(PRINT.remaining, language)),
        ("small", 84, ui.duration(PRINT.remaining, language, compact=True)),
        ("metric", 137, "23:59"),
        ("metric", 137, "99999 / 99999"),
        ("small", 90, "999 / 999°C"),
        ("heat", 128, "999 / 999°C"),
    ):
        assert sum(art.TILES[face + str(ord(ch))][0] for ch in text) <= width


@pytest.mark.parametrize("keypad", [False, True])
def test_states_and_fallback(keypad):
    jobs = [None, *ui.Notice, ui.Fault("Klipper error " * 20)]
    jobs.extend(ui.JobView(state, 0, 0, 0, 0) for state in STATES)
    for job in jobs:
        default = ui.render(job=job, keypad=keypad)
        assert default == ui.render(job=job, keypad=keypad, language="ru")
        assert default == ui.render(job=job, keypad=keypad, language="unknown")
        english = ui.render(job=job, keypad=keypad, language="en")
        assert default != english
        assert len(english) == len(default) == 480 * 272 * 4
        if not ui.is_printing(job):
            assert english == ui.render(
                job=job, keypad=keypad, language="en", stop=ui.StopState.READY
            )


@pytest.mark.parametrize("language,prefix", [("ru", ""), ("en", "en-")])
def test_prompts_and_stop_response_after_shutdown(language, prefix):
    for prompt, flags in (
        ("PIN", {}),
        ("LIFT", {"draining": True}),
        ("WRONG", {"wrong": True}),
        ("CHECK", {"checking": True}),
    ):
        frame = ui.render(language=language, **flags)
        assert region(frame, 23, 213, 162, 26) == ui.bitmap(prefix + "pin-" + prompt)
    for status in ui.StopState:
        if not status.value:
            continue
        job = ui.Fault("Klipper shutdown")
        status_frame = ui.render(language=language, job=job, keypad=False, feedback=status)
        pin_frame = ui.render(language=language, job=job, keypad=True, feedback=status)
        assert region(status_frame, 110, 237, 260, 26) == ui.bitmap(
            prefix + "feedback-" + status.name
        )
        assert region(pin_frame, 23, 208, 162, 26) == ui.bitmap(prefix + "pin-" + status.name)


@pytest.mark.parametrize("keypad", [False, True])
@pytest.mark.parametrize("stop", [None, *ui.StopState])
def test_controls_and_readings_are_language_independent(keypad, stop):
    frames = {}
    for language in ("ru", "en"):
        frame = ui.render(job=PRINT, keypad=keypad, stop=stop, language=language, hold=12)
        frames[language] = frame
        prefix = "en-" if language == "en" else ""
        if keypad:
            for key, bounds in ui.KEYS.items():
                name = (prefix if key == "C" else "") + "key" + key
                assert region(frame, *bounds) == ui.bitmap(name)
        if stop:
            x, y, w, h = ui.STOP
            assert region(frame, x + 8, y + 4, 40, 40) == ui.bitmap("ring12")
            assert region(frame, x + 48, y, w - 48, h) == b"".join(
                ui.bitmap(prefix + "stop")[(i * w + 48) * 4 : (i + 1) * w * 4] for i in range(h)
            )
            if stop.value:
                if keypad:
                    assert region(frame, 23, 164, 162, 26) == ui.bitmap(prefix + "pin-" + stop.name)
                else:
                    assert region(frame, 195, 212, 260, 26) == ui.bitmap(
                        prefix + "feedback-" + stop.name
                    )
    if not keypad:
        # File name, percent, finish time, layers, temperatures and progress bar.
        for box in (
            (76, 44, 272, 20),
            (350, 20, 110, 40),
            (178, 103, 289, 25),
            (26, 161, 428, 24),
            (26, 72, 428, 5),
        ):
            assert region(frames["ru"], *box) == region(frames["en"], *box)
        assert region(frames["ru"], 26, 103, 137, 25) != region(frames["en"], 26, 103, 137, 25)


def test_klipper_messages_are_never_translated():
    message = "Ошибка Klipper " * 20
    for job, y in (
        (ui.Fault(message), 175),
        (ui.JobView("PAUSED", 15, 0, 0, 0, message=message), 225),
    ):
        ru = ui.render(keypad=False, job=job, language="ru")
        en = ui.render(keypad=False, job=job, language="en")
        assert region(ru, 26, y - 10, 428, 20) == region(en, 26, y - 10, 428, 20)
