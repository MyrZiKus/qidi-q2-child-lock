"""Offline job views cannot authorize a grab."""

import runpy
from pathlib import Path

import pytest

from qidi_child_lock import ui


def test_preview_scene_switch_and_pin():
    demo = runpy.run_path(str(Path(__file__).parents[1] / "demo/preview.pyw"))
    model = demo["Demo"]()
    images = set()
    for scene in demo["SCENES"]:
        model.scene = scene
        pixels = model.frame()
        assert len(pixels) == ui.W * ui.H * 4
        images.add(demo["png"](pixels))
    assert len(images) == 5
    for key in "0891":
        model.press(key)
    assert model.cfg and not model.pin
    for key in "0000":
        model.press(key)
    assert model.wrong and not model.unlocked
    for key in "92C06<891":
        model.press(key)
    assert model.unlocked and not model.pin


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
