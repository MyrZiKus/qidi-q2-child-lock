import json
import sys
from unittest.mock import Mock

import pytest

from qidi_child_lock import cli, config, ui


def test_salted(cfg):
    assert config.verify(cfg, "0428")
    assert not config.verify(cfg, "0429")
    assert config.change_pin(cfg, "0428")["digest"] != cfg["digest"]
    assert not config.verify(config.DEFAULT, "0000")


@pytest.mark.parametrize("pin", ["123", "12345", "42 a", "１２３４", "12\n3"])
def test_bad_pin(cfg, pin):
    with pytest.raises(ValueError):
        config.change_pin(cfg, pin)


@pytest.mark.parametrize(
    "bad",
    [
        {"auto": 1},
        {"timeout": True},
        {"timeout": 0},
        {"timeout": 86401},
        {"salt": ""},
        {"digest": "abc"},
        {"extra": None},
    ],
)
def test_config(cfg, bad):
    with pytest.raises(ValueError):
        config.validate({**cfg, **bad})
    with pytest.raises(ValueError):
        config.validate(dict(config.DEFAULT, auto=True))


def test_gates():
    p = dict(
        firmware="01.01.02.01",
        plane=13,
        matrix=[1, 0, 0, 0, 1, 0],
        emergency_route_verified=True,
        input_verified=True,
        overlay_verified=True,
    )
    for stage in ("poc", "display-test", "daemon"):
        assert config.profile(p, p["firmware"], stage)
        for key in ("firmware", "emergency_route_verified"):
            with pytest.raises(ValueError):
                config.profile(dict(p, **{key: False}), p["firmware"], stage)
    for key in ("input_verified", "overlay_verified", "plane", "matrix"):
        with pytest.raises((ValueError, TypeError)):
            config.profile(dict(p, **{key: False}), p["firmware"], "daemon")


@pytest.mark.parametrize("stage", ["poc", "display-test", "daemon", "local-test"])
@pytest.mark.parametrize("button", [False, True])
def test_stock_controls_required_before_capture(stage, button):
    profile = dict(
        firmware="1.2",
        mode="continuous" if stage in ("daemon", "local-test") else "cold-idle",
        active_states_verified=True,
        stop_button=button,
        plane=13,
        matrix=[1, 0, 0, 0, 1, 0],
        input_verified=True,
        overlay_verified=True,
    )
    with pytest.raises(ValueError, match="stock emergency"):
        config.profile(profile, "1.2", stage)
    for bad in (False, None, 1, "true"):
        with pytest.raises(ValueError, match="stock emergency"):
            config.profile(dict(profile, emergency_route_verified=bad), "1.2", stage)
    profile["emergency_route_verified"] = True
    assert config.profile(profile, "1.2", stage) == profile
    with pytest.raises(ValueError, match="Unsupported profile"):
        config.profile(dict(profile, independent_stop_verified=False), "1.2", stage)


def test_owner_opt_in_to_continuous_daemon_with_panel_stop():
    profile = dict(
        firmware="1.2",
        mode="continuous",
        stop_button=True,
        allow_continuous_with_panel_stop=True,
        emergency_route_verified=False,
        active_states_verified=False,
        plane=69,
        matrix=[1, 0, 0, 0, 1, 0],
        input_verified=True,
        overlay_verified=True,
    )
    assert config.profile(profile, "1.2", "daemon") == profile
    for stage in ("local-test", "poc", "display-test"):
        with pytest.raises(ValueError, match="requires the continuous daemon"):
            config.profile(profile, "1.2", stage)
    for overrides in ({"stop_button": False}, {"mode": "cold-idle"}):
        with pytest.raises(ValueError, match="requires the continuous daemon"):
            config.profile({**profile, **overrides}, "1.2", "daemon")
    with pytest.raises(ValueError, match="Invalid panel STOP opt-in"):
        config.profile({**profile, "allow_continuous_with_panel_stop": 1}, "1.2", "daemon")
    with pytest.raises(ValueError, match="Unverified touch or display"):
        config.profile({**profile, "overlay_verified": False}, "1.2", "daemon")


def test_no_argv(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["test", "set-pin", "0428"])
    assert cli.main() == 2
    assert "0428" not in str(capsys.readouterr())


def test_prompt(monkeypatch):
    monkeypatch.setattr(cli.getpass, "getpass", Mock(side_effect=["1111", "1234"]))
    with pytest.raises(ValueError):
        cli.pin_prompt()
    monkeypatch.setattr(cli.getpass, "getpass", Mock(side_effect=cli.getpass.GetPassWarning))
    with pytest.raises(cli.getpass.GetPassWarning):
        cli.pin_prompt()


def test_save(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    monkeypatch.setattr(config, "CONFIG", path)
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "pin_prompt", lambda: "0428")
    cli.execute(["set-pin"])
    assert not path.stat().st_mode & 0o077
    monkeypatch.setattr(config, "read", lambda path: json.loads(path.read_text()))
    cli.execute(["enable"])
    cli.execute(["set-timeout", "90"])
    cfg = config.read(path)
    assert cfg["auto"] and cfg["timeout"] == 90 and config.verify(cfg, "0428")
    cli.execute(["disable"])
    assert not config.read(path)["auto"]


def test_render():
    frames = [
        ui.render(),
        ui.render(1),
        ui.render(wrong=True),
        ui.render(draining=True),
    ]
    assert len(set(frames)) == 4 and len(frames[0]) == 480 * 272 * 4
    assert ui.hit(((210, 15), (310, 15)), [1, 0, 0, 0, 1, 0]) is None
