"""Exercise the actual replacement logic on a temporary filesystem."""

import hashlib
import json
import stat
import subprocess
import sys
from unittest.mock import Mock, call

import installer
import maintenance as m
import on_q2
import pytest
import setup_q2

from qidi_child_lock import config


@pytest.mark.parametrize("action", ["update", "rollback"])
def test_console_requires_confirmation_before_connection(monkeypatch, action):
    deploy = Mock()
    monkeypatch.setattr(setup_q2, "deploy", deploy)
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert setup_q2.main([action, "--host", "q2.local"]) == 2
    deploy.assert_not_called()
    monkeypatch.setattr("builtins.input", lambda _: action.upper())
    assert setup_q2.main([action, "--host", "q2.local"]) == 0
    deploy.assert_called_once_with("q2.local", "mks", 22, action, False)


@pytest.fixture
def printer(tmp_path, monkeypatch):
    if sys.platform != "linux":
        pytest.skip("Printer filesystem and flock require Linux")
    monkeypatch.setattr(sys, "path", sys.path.copy())
    pkg = tmp_path / "package"
    pkg.mkdir()
    blob = setup_q2.bundle()
    on_q2.unpack(blob, hashlib.sha256(blob).hexdigest(), pkg)
    assert (pkg / "desktop/maintenance.py").is_file()
    app = tmp_path / "app"
    modules = app / "qidi_child_lock"
    etc = tmp_path / "config"
    for folder in (app, modules, etc):
        folder.mkdir(mode=0o700)
    (app / ".managed").touch(mode=0o600)
    monkeypatch.setattr(m, "APP", app)
    monkeypatch.setattr(m, "MODULES", modules)
    monkeypatch.setattr(m, "CLI", tmp_path / "cli")
    monkeypatch.setattr(m, "UNIT", tmp_path / "unit")
    monkeypatch.setattr(config, "ROOT", etc)
    monkeypatch.setattr(config, "CONFIG", etc / "config.json")
    monkeypatch.setattr(config, "PROFILE", etc / "profile.json")
    monkeypatch.setattr(config, "read", lambda p: json.loads(m.read_file(p, private=True)))
    config.write(config.change_pin(dict(config.DEFAULT, auto=True, timeout=900), "0427"))
    profile = json.loads((pkg / "config/profile.stop.example.json").read_text())
    profile.update(
        mode="continuous",
        firmware="1.2",
        plane=42,
        input_verified=True,
        overlay_verified=True,
        allow_continuous_with_panel_stop=True,
    )
    m.atomic_write(config.PROFILE, json.dumps(profile), 0o600)
    for name in setup_q2.MODULES:
        (modules / (name + ".py")).touch()
    for name, (path, mode) in m.layout(pkg).items():
        path.write_text("# Old " + name)
        path.chmod(mode)
    monkeypatch.setattr(on_q2.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(on_q2, "check_idle", Mock())
    monkeypatch.setattr(
        subprocess,
        "check_output",
        Mock(
            side_effect=lambda cmd, **kw: (
                "install ok installed"
                if cmd[0] == "dpkg-query"
                else {"ActiveState": "inactive", "UnitFileState": "disabled"}[cmd[3]]
            )
        ),
    )
    monkeypatch.setattr(subprocess, "run", Mock())
    return pkg


def contents(pkg):
    return m.installed(m.layout(pkg))


def run(pkg, action="update"):
    on_q2.execute(action, "standard", pkg)


def test_update_and_rollback_keep_current_settings(printer):
    old = contents(printer)
    settings = config.CONFIG.read_bytes()
    run(printer)
    assert config.CONFIG.read_bytes() == settings
    assert contents(printer) == {name: (printer / name).read_text() for name in old}
    backup = m.APP / ".previous.json"
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert m.load_backup(backup, old.keys()) == old
    assert config.read(config.CONFIG)["digest"] not in backup.read_text()
    assert config.read(config.PROFILE) == json.loads(
        (printer / "config/profile.stop.example.json").read_text()
    )
    run(printer)
    assert m.load_backup(backup, old.keys()) == old
    config.write(config.change_pin(dict(config.DEFAULT, timeout=321), "0918"))
    run(printer, "rollback")
    assert contents(printer) == old
    saved = config.read(config.CONFIG)
    assert saved["timeout"] == 321 and config.verify(saved, "0918")
    assert config.read(config.PROFILE)["firmware"] == "UNVERIFIED"
    assert on_q2.check_idle.call_count == 5
    probe = call(["/bin/sh", "scripts/install.sh", "--check-update"], cwd=printer, check=True)
    reload = call(["systemctl", "daemon-reload"], check=True)
    assert subprocess.run.call_args_list == [probe, reload, probe, probe, reload]


def test_standard_without_config(printer):
    config.PROFILE.unlink()
    config.CONFIG.unlink()
    run(printer)
    run(printer, "rollback")
    assert not config.PROFILE.exists() and not config.CONFIG.exists()


@pytest.mark.parametrize("problem", ["missing", "hash", "extra", "public", "link"])
def test_refuse_bad_backup(printer, problem):
    run(printer)
    before = contents(printer)
    backup = m.APP / ".previous.json"
    if problem == "missing":
        backup.unlink()
    elif problem == "hash":
        backup.write_text(backup.read_text().replace("Old", "BAD"))
    elif problem == "extra":
        backup.write_text(m.snapshot({**before, "../outside": "x"}))
    elif problem == "public":
        backup.chmod(0o644)
    else:
        backup.unlink()
        backup.symlink_to(config.CONFIG)
    with pytest.raises(ValueError, match=m.BAD_BACKUP):
        run(printer, "rollback")
    assert contents(printer) == before


@pytest.mark.parametrize("problem", ["active", "hot", "probe", "link", "unknown", "pin", "locked"])
def test_refusal_precedes_writes(printer, problem):
    if problem == "active":
        subprocess.check_output.side_effect = ["install ok installed", "active"]
    elif problem == "hot":
        on_q2.check_idle.side_effect = [None, ValueError("Ineligible printer state")]
    elif problem == "probe":
        subprocess.run.side_effect = subprocess.CalledProcessError(1, "probe")
    elif problem == "link":
        m.CLI.unlink()
        m.CLI.symlink_to(config.CONFIG)
    elif problem == "unknown":
        (m.MODULES / "extra.py").touch()
    elif problem == "pin":
        config.CONFIG.write_text("{}")
    elif problem == "locked":
        import fcntl
        import os

        fd = os.open(config.ROOT, os.O_RDONLY)
        fcntl.flock(fd, fcntl.LOCK_EX)
    profile = config.PROFILE.read_bytes()
    try:
        with pytest.raises((ValueError, subprocess.CalledProcessError)):
            run(printer)
        assert not (m.APP / ".pending.json").exists()
        assert not (m.APP / ".previous.json").exists()
        assert config.PROFILE.read_bytes() == profile
        assert m.UNIT.read_text().startswith("# Old ")
    finally:
        if problem == "locked":
            os.close(fd)


def test_unverifiable_backup_stops_before_writing(printer, monkeypatch):
    before = contents(printer)
    profile = config.PROFILE.read_bytes()
    monkeypatch.setattr(m, "load_backup", Mock(return_value={}))
    with pytest.raises(ValueError, match=m.BAD_BACKUP):
        run(printer)
    assert contents(printer) == before and config.PROFILE.read_bytes() == profile
    assert not (m.APP / ".pending.json").exists()


def test_failed_reload_restores_files_and_retains_older_backup(printer):
    run(printer)
    before = contents(printer)
    backup = (m.APP / ".previous.json").read_bytes()
    subprocess.run.side_effect = [None, subprocess.CalledProcessError(1, "reload"), None]
    with pytest.raises(ValueError, match="Previous files restored"):
        run(printer, "rollback")
    assert contents(printer) == before
    assert (m.APP / ".previous.json").read_bytes() == backup
    assert not (m.APP / ".pending.json").exists()


@pytest.mark.parametrize("crash", [False, True])
def test_mid_update_failure_or_power_loss(printer, monkeypatch, crash):
    original = contents(printer)
    write = m.atomic_write

    def fail(path, data, mode):
        if path == m.UNIT:
            assert m.CLI.read_text() != original["scripts/qidi-child-lock"]
            if crash:
                raise SystemExit()
            raise OSError("disk full")
        write(path, data, mode)

    monkeypatch.setattr(m, "atomic_write", fail)
    with pytest.raises(SystemExit if crash else ValueError):
        run(printer)
    if crash:
        monkeypatch.setattr(m, "atomic_write", write)
        with pytest.raises(ValueError, match=m.RECOVERY):
            run(printer)
        run(printer, "rollback")
    assert contents(printer) == original
    assert not (m.APP / ".pending.json").exists()
    assert not (m.APP / ".previous.json").exists()


def test_restore_failure_requires_recovery(printer):
    original = contents(printer)
    subprocess.run.side_effect = [None, OSError(), OSError()]
    with pytest.raises(ValueError, match=m.RECOVERY):
        run(printer)
    assert installer.failure(m.RECOVERY) == "recovery"
    subprocess.run.side_effect = None
    run(printer, "rollback")
    assert contents(printer) == original
