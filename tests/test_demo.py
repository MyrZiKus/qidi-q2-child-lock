"""Offline job views cannot authorize a grab."""

import runpy
import zlib
from pathlib import Path
from string import Formatter

import pytest

from qidi_child_lock import ui


@pytest.fixture(scope="module")
def preview():
    return runpy.run_path(str(Path(__file__).parents[1] / "demo/preview.pyw"))


def click(model, rect):
    x, y, w, h = rect
    point = x + w // 2, y + h // 2
    model.up(point, point)


def test_preview_translations(preview):
    assert preview["SCENES"].keys() == preview["SCENE_NAMES"].keys()
    for key in (*preview["TEXT"], *preview["SCENES"]):
        ru, en = (preview["label"](language, key, code="1234") for language in ("ru", "en"))
        assert ru and en and ru != en
    for ru, en in preview["TEXT"].values():
        assert [field for _, field, _, _ in Formatter().parse(ru)] == [
            field for _, field, _, _ in Formatter().parse(en)
        ]


@pytest.mark.parametrize("with_stop", [False, True])
@pytest.mark.parametrize("keypad", [False, True])
def test_screen_language_is_local_to_preview(preview, with_stop, keypad):
    model = preview["Demo"](lambda: 0, with_stop=with_stop, language="en")
    if keypad:
        model.press("PIN")
        model.press("1")
    for scene, job in preview["SCENES"].items():
        model.choose(scene)
        model.language = "en"
        english = model.frame()
        assert english == ui.render(
            int(keypad), job=job, keypad=keypad, stop=model.stop, language="en"
        )
        model.language = "ru"
        russian = model.frame()
        assert english != russian and len(english) == len(russian) == 480 * 272 * 4
        assert model.pin == ("1" if keypad else "")
        assert model.until == (15 if keypad else None)
        assert not model.unlocked
        assert model.stop is (ui.StopState.READY if with_stop else None)


def test_telemetry_neither_unlocks_nor_ends_an_authorized_session(preview):
    model = preview["Demo"]()
    for _ in range(2):
        click(model, ui.OPEN_PIN)
        for key in "1234":
            click(model, ui.KEYS[key])
    assert model.unlocked
    model.choose("Finished")
    assert model.unlocked
    click(model, ui.OPEN_PIN)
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


def test_scene_changes_keep_pin_and_local_deadline(preview):
    now = 0
    model = preview["Demo"](lambda: now)
    for _ in range(2):
        click(model, ui.OPEN_PIN)
        click(model, ui.KEYS["1"])
        for scene in preview["SCENES"]:
            model.choose(scene)
            assert model.pin == "1" and model.until == 15
        for key in "234":
            click(model, ui.KEYS[key])
    assert model.unlocked
    now = 59
    model.choose("No data")
    assert not model.expire() and model.unlocked
    now = 60
    assert model.expire() and not model.unlocked


def test_only_corner_opens_keypad(preview):
    for scene in preview["SCENES"]:
        model = preview["Demo"]()
        model.choose(scene)
        initial = model.frame()
        for rect in [(26, 201, 156, 48), (246, 171, 184, 56), *ui.KEYS.values()]:
            click(model, rect)
            assert model.until is None and not model.pin
        assert model.frame() == initial
        click(model, ui.OPEN_PIN)
        assert model.until is not None and not model.pin
        click(model, ui.OPEN_PIN)
        assert not model.pin


def test_corner_edges_and_drag(preview):
    x, y, w, h = ui.OPEN_PIN
    model = preview["Demo"]()
    for point in [(x - 1, y), (x, y - 1), (x + w, y), (x, y + h)]:
        model.up(point, (x, y))
        model.up((x, y), point)
        assert model.until is None
    model.up((x, y), (x + w - 1, y + h - 1))
    assert model.until is not None


def test_preview_scene_switch_and_pin(preview):
    demo = preview
    model = demo["Demo"]()
    images = set()
    for scene in demo["SCENES"]:
        model.choose(scene)
        pixels = model.frame()
        assert len(pixels) == ui.W * ui.H * 4
        images.add(demo["png"](pixels))
    assert len(images) == len(demo["SCENES"])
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


def test_english_snapshots_leave_russian_artwork_untouched(preview, tmp_path):
    folder = tmp_path / "demo"
    folder.mkdir()
    root = tmp_path / "preview.png"
    root.write_bytes(b"original")
    (folder / "keypad.png").write_bytes(b"original")
    preview["write_snapshots"](folder, "en")
    assert root.read_bytes() == (folder / "keypad.png").read_bytes() == b"original"
    for name, frame in preview["snapshots"]("ru"):
        english = (folder / f"{name}-en.png").read_bytes()
        assert english.startswith(b"\x89PNG") and english != preview["png"](frame)
    assert len(list(folder.iterdir())) == 8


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
    for name, frame in preview["snapshots"]():
        assert pixels(preview["png"](frame)) == pixels((root / f"{name}.png").read_bytes())


@pytest.mark.parametrize("keypad", [False, True])
@pytest.mark.parametrize("stop", [None, *ui.StopState])
@pytest.mark.parametrize("language", ["ru", "en"])
def test_panel_extremes(preview, keypad, stop, language):
    # The longest numbers, missing data and stop responses must fit without
    # painting over any keypad target. XR24 leaves the fourth byte unused.
    jobs = [
        None,
        *ui.Notice,
        ui.JobView("BUSY", 0, 0, 0, 0),
        ui.JobView("STANDBY", 0, 999, 999, 999),
    ]
    jobs += [
        ui.JobView(job.state, 100, 999, 999, 999)
        for job in preview["SCENES"].values()
        if isinstance(job, ui.JobView)
    ]
    for job in jobs:
        frame = ui.render(4, job=job, keypad=keypad, stop=stop, language=language)
        assert len(frame) == ui.W * ui.H * 4
        assert frame[3::4] == bytes(ui.W * ui.H)
        if keypad:
            for key, (x, y, w, h) in ui.KEYS.items():
                target = b"".join(
                    frame[(i * ui.W + x) * 4 : (i * ui.W + x + w) * 4] for i in range(y, y + h)
                )
                tile = "en-keyC" if language == "en" and key == "C" else "key" + key
                assert target == ui.bitmap(tile)


def test_stop_progress_and_feedback():
    job = ui.JobView("PRINTING", 53, 215, 60, 30)
    rings = {ui.bitmap(f"ring{step}") for step in range(ui.STOP_STEPS + 1)}
    assert len(rings) == ui.STOP_STEPS + 1
    for keypad in (False, True):
        assert len(
            {ui.render(job=job, keypad=keypad, stop=state) for state in ui.StopState}
        ) == len(ui.StopState)
        for other in (None, *ui.Notice, ui.JobView("IDLE", 0, 25, 25, 25)):
            assert ui.render(job=other, keypad=keypad, stop=ui.StopState.READY) == ui.render(
                job=other, keypad=keypad
            )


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
