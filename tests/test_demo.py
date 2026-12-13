"""Offline job views cannot authorize a grab."""

import runpy
import zlib
from pathlib import Path

import pytest

from qidi_child_lock import ui


@pytest.fixture(scope="module")
def preview():
    return runpy.run_path(str(Path(__file__).parents[1] / "demo/preview.pyw"))


def click(model, rect):
    x, y, w, h = rect
    point = x + w // 2, y + h // 2
    model.up(model.down(point), point)


def test_finished_relocks_and_clears_entry(preview):
    model = preview["Demo"]()
    for _ in range(2):
        click(model, ui.OPEN_PIN)
        for key in "1234":
            click(model, ui.KEYS[key])
    assert model.unlocked
    model.choose("Finished")
    assert not model.unlocked and not model.pin and model.until is None
    click(model, ui.KEYS["1"])
    assert not model.pin


def test_idle_timeout_discards_partial_pin(preview):
    now = 0
    model = preview["Demo"](lambda: now)
    click(model, ui.OPEN_PIN)
    now = 14
    click(model, ui.KEYS["3"])
    now = 15
    assert not model.expire() and model.pin == "3"
    now = 29
    assert model.expire() and not model.pin and model.until is None


def test_simulated_stop_is_constant_and_fires_on_press(preview):
    model = preview["Demo"]()
    x, y, w, h = ui.DEMO_STOP

    def region(frame):
        return b"".join(frame[4 * (i * ui.W + x) : 4 * (i * ui.W + x + w)] for i in range(y, y + h))

    target = region(model.frame())
    assert target != region(ui.render(keypad=False))
    assert target != region(ui.render())
    click(model, ui.OPEN_PIN)
    for key in "4567":
        click(model, ui.KEYS[key])
    for scene in preview["SCENES"]:
        for state in ("rest", "entering", "wrong", "unlocked"):
            model.choose(scene)
            if state != "rest":
                click(model, ui.OPEN_PIN)
                click(model, ui.KEYS["4"])
            if state in ("wrong", "unlocked"):
                for key in "567" if state == "unlocked" else "000":
                    click(model, ui.KEYS[key])
                assert model.unlocked == (state == "unlocked")
                assert model.wrong == (state == "wrong")
            assert region(model.frame()) == target
            assert model.down((x, y)) is None
            assert model.stopped and not model.pin and not model.unlocked
            model.up(None, (x, y))
            click(model, ui.OPEN_PIN)
            assert model.stopped and model.until is None
            assert region(model.frame()) == target


def test_stop_edges_and_drag(preview):
    x, y, w, h = ui.DEMO_STOP
    model = preview["Demo"]()
    for point in [(x - 1, y), (x, y - 1), (x + w, y), (x, y + h)]:
        model.up(model.down(point), (x, y))
        assert not model.stopped
    model.down((x + w - 1, y + h - 1))
    assert model.stopped


def test_preview_scene_switch_and_pin(preview):
    demo = preview
    model = demo["Demo"]()
    images = set()
    for scene in demo["SCENES"]:
        model.choose(scene)
        pixels = model.frame()
        assert len(pixels) == ui.W * ui.H * 4
        images.add(demo["png"](pixels))
    assert len(images) == 6
    model.press("PIN")
    for key in "0891":
        model.press(key)
    assert model.cfg and not model.pin
    model.press("PIN")
    for key in "0000":
        model.press(key)
    assert model.wrong and not model.unlocked
    for key in "92C06<891":
        model.press(key)
    assert model.unlocked and not model.pin


def test_demo_snapshots_show_current_controls(preview):
    root = Path(__file__).parents[1] / "demo"
    model = preview["Demo"]()

    def pixels(data):
        # The preview encoder emits one IDAT chunk. Compression varies by platform.
        return zlib.decompress(data.split(b"IDAT", 1)[1])

    for scene in ("Idle", "Printing", "Finished"):
        model.choose(scene)
        assert pixels(preview["png"](model.frame())) == pixels(
            (root / f"{scene.lower()}.png").read_bytes()
        )
    model.choose("Printing")
    click(model, ui.OPEN_PIN)
    for key in "12":
        click(model, ui.KEYS[key])
    assert pixels(preview["png"](model.frame())) == pixels((root / "keypad.png").read_bytes())


@pytest.mark.parametrize(
    "data",
    [
        ("READY", 50, 205, 60, 30),
        ("PAUSED", 101, 205, 60, 30),
        ("COOLING", 100, None, 60, 30),
        ("PRINTING", False, 205, 60, 30),
    ],
)
def test_bad_display_values(data):
    with pytest.raises(ValueError):
        ui.JobView(*data)


@pytest.mark.parametrize(
    "section,key,value",
    [
        ("print_stats", "state", "printing"),
        ("print_stats", "state", "paused"),
        ("pause_resume", "is_paused", True),
        ("virtual_sdcard", "is_active", True),
        ("idle_timeout", "state", "Printing"),
        ("heater_bed", "target", 65),
        ("extruder", "temperature", 48),
        ("heater_generic chamber", "power", 0.1),
    ],
)
def test_active_transition_drops_existing_lock(manager, clock, sample, section, key, value):
    assert manager.lock()
    manager.unlock()
    manager.touch.clear.return_value = False
    sample["status"][section][key] = value
    clock.return_value += 0.26
    manager.step()
    assert manager.state == "open"
    manager.touch.release.assert_called_once()
    clock.return_value += 1
    assert not manager.lock()
