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
    (app / ".managed").write_text(m.package_marker(pkg))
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
    profile = config.PROFILE.read_text()
    run(printer)
    assert config.CONFIG.read_bytes() == settings
    assert contents(printer) == {name: (printer / name).read_text() for name in old}
    backup = m.APP / ".previous.json"
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    saved = m.load_backup(backup)
    assert saved["files"] == old and saved["profile"] == profile
    assert json.loads(saved["settings"]) == {"timeout": 900, "auto": True}
    assert config.read(config.CONFIG)["digest"] not in backup.read_text()
    assert config.read(config.PROFILE) == json.loads(
        (printer / "config/profile.stop.example.json").read_text()
    )
    run(printer)
    assert m.load_backup(backup) == saved
    config.write(config.change_pin(dict(config.DEFAULT, timeout=321), "0918"))
    run(printer, "rollback")
    assert contents(printer) == old
    saved = config.read(config.CONFIG)
    assert saved["timeout"] == 321 and config.verify(saved, "0918")
    assert config.read(config.PROFILE)["firmware"] == "UNVERIFIED"
    assert config.read(config.PROFILE)["plane"] == 42
    assert not backup.exists()
    assert on_q2.check_idle.call_count == 5
    probe = call(["/bin/sh", "scripts/install.sh", "--check-update"], cwd=printer, check=True)
    reload = call(["systemctl", "daemon-reload"], check=True)
    assert subprocess.run.call_args_list == [probe, reload, probe, probe, reload]
    with pytest.raises(ValueError, match=m.BAD_BACKUP):
        run(printer, "rollback")
    assert contents(printer) == old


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
        record = m.load_backup(backup)
        record["files"]["../outside"] = "x"
        backup.write_text(m.snapshot(record))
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


@pytest.mark.parametrize("crash", [False, True])
@pytest.mark.parametrize("action", ["update", "rollback"])
def test_profile_and_config_recovered_exactly_after_late_failure(
    printer, monkeypatch, crash, action
):
    if action == "rollback":
        run(printer)
        config.CONFIG.write_text(json.dumps({**config.read(config.CONFIG), "future_option": 42}))
        config.PROFILE.write_text('{"stop_button": false, "firmware":"new-format"}\n')
    profile = config.PROFILE.read_bytes()
    settings = config.CONFIG.read_bytes()
    old = contents(printer)
    marker = (m.APP / ".managed").read_bytes()

    def fail(cmd, **kwargs):
        if cmd[0] == "systemctl":
            assert config.PROFILE.read_bytes() != profile
            if crash:
                raise SystemExit()
            subprocess.run.side_effect = None
            raise OSError("reload failed")

    subprocess.run.side_effect = fail
    with pytest.raises(SystemExit if crash else ValueError):
        run(printer, action)
    if crash:
        subprocess.run.side_effect = None
        run(printer, "rollback")
    assert contents(printer) == old
    assert (m.APP / ".managed").read_bytes() == marker
    assert config.PROFILE.read_bytes() == profile
    assert config.CONFIG.read_bytes() == settings
    assert not (m.APP / ".pending.json").exists()


def test_rollback_uses_saved_schema_and_live_credentials(printer, monkeypatch):
    profile = config.read(config.PROFILE)
    profile["legacy_field"] = 19
    config.PROFILE.write_text(json.dumps(profile))
    run(printer)
    new = config.change_pin(dict(config.DEFAULT, timeout=420), "7654")
    config.CONFIG.write_text(json.dumps({**new, "future_option": 42}))
    config.PROFILE.write_text('{"future_field":1}')
    (printer / "config/profile.stop.example.json").unlink()
    monkeypatch.setattr(config, "validate", Mock(side_effect=AssertionError))
    run(printer, "rollback")
    assert config.read(config.CONFIG) == new
    restored = config.read(config.PROFILE)
    assert restored["legacy_field"] == 19 and restored["plane"] == 42 and restored["stop_button"]
    assert restored["mode"] == "cold-idle" and not restored["allow_continuous_with_panel_stop"]
    assert not any(v for k, v in restored.items() if k.endswith("_verified"))


def change_modules(printer):
    source = printer / m.PREFIX
    (source / "panel.py").unlink()
    (source / "new_feature.py").write_text("# new feature")
    (printer / "config/modules.txt").write_text(m.package_marker(printer))


def test_add_and_remove_modules_and_rollback(printer):
    # Original installations used an empty marker for their fixed module set.
    (m.APP / ".managed").write_text("")
    (m.MODULES / "language.py").unlink()
    old = contents(printer)
    change_modules(printer)
    run(printer)
    assert not (m.MODULES / "panel.py").exists()
    assert (m.MODULES / "new_feature.py").read_text() == "# new feature"
    assert (m.APP / ".managed").read_text() == m.package_marker(printer)
    run(printer, "rollback")
    assert contents(printer) == old
    assert not (m.MODULES / "new_feature.py").exists()
    assert not (m.APP / ".managed").read_bytes()


@pytest.mark.parametrize("fail_at", ["new_module", "manifest"])
def test_power_loss_during_module_change(printer, monkeypatch, fail_at):
    old = contents(printer)
    change_modules(printer)
    original = m.atomic_write

    def interrupt(path, data, mode):
        if fail_at == "manifest" and path.name == ".managed":
            raise SystemExit()
        original(path, data, mode)
        if fail_at == "new_module" and path.name == "new_feature.py":
            raise SystemExit()

    monkeypatch.setattr(m, "atomic_write", interrupt)
    with pytest.raises(SystemExit):
        run(printer)
    monkeypatch.setattr(m, "atomic_write", original)
    run(printer, "rollback")
    assert contents(printer) == old
    assert not (m.MODULES / "new_feature.py").exists()


@pytest.mark.parametrize("name", ["../other", "a/b", "bad.py", "config", "*", "/tmp/x"])
def test_manifest_cannot_expand_file_ownership(printer, name):
    (m.APP / ".managed").write_text("config\n__init__\n" + name + "\n")
    with pytest.raises(ValueError, match=m.UNKNOWN):
        run(printer)
    assert not (m.APP / ".pending.json").exists()


@pytest.mark.parametrize("marker", ["", "\n".join(m.LEGACY.split()) + "\n"])
def test_legacy_rollback_leaves_no_unknown_files_for_old_uninstaller(printer, marker):
    from qidi_child_lock import language

    (m.APP / ".managed").write_text(marker)
    (m.MODULES / "language.py").unlink()
    before = config.CONFIG.read_bytes()
    assert language.current() == "ru"
    with pytest.raises(ValueError, match="requires an update"):
        on_q2.execute("language", "standard", printer, screen="en")
    assert not language.path().exists()
    run(printer)
    old_profile = config.PROFILE.read_bytes()
    on_q2.execute("language", "standard", printer, screen="en")
    assert stat.S_IMODE(language.path().stat().st_mode) == 0o600
    assert language.current() == "en"
    assert config.CONFIG.read_bytes() == before and config.PROFILE.read_bytes() == old_profile
    run(printer, "rollback")
    assert not (m.MODULES / "language.py").exists()
    assert set(config.ROOT.iterdir()) == {config.PROFILE, config.CONFIG}
    assert config.CONFIG.read_bytes() == before
    assert config.read(config.PROFILE)["stop_button"]
    run(printer)
    assert language.current() == "ru"
    on_q2.execute("language", "stop", printer, screen="en")
    assert language.current() == "en" and config.CONFIG.read_bytes() == before


def test_rollback_between_language_aware_versions_preserves_latest_choice(printer):
    from qidi_child_lock import language

    run(printer)
    on_q2.execute("language", "standard", printer, screen="en")
    run(printer, "rollback")
    assert language.current() == "en"


@pytest.mark.parametrize("crash", [True, False])
@pytest.mark.parametrize("data", [b'{"language": "en"}\n', b"bad\xff"])
def test_rollback_restores_preference_on_late_failure(printer, monkeypatch, crash, data):
    from qidi_child_lock import language

    (m.APP / ".managed").write_text("")
    (m.MODULES / "language.py").unlink()
    run(printer)
    m.atomic_write(language.path(), data, 0o600)
    original = m.sync_dir

    def interrupt(folder):
        if folder == config.ROOT and not language.path().exists():
            monkeypatch.setattr(m, "sync_dir", original)
            if crash:
                raise SystemExit()
            raise OSError("fsync failed")
        original(folder)

    monkeypatch.setattr(m, "sync_dir", interrupt)
    with pytest.raises(SystemExit if crash else ValueError):
        run(printer, "rollback")
    if crash:
        assert not language.path().exists()
        run(printer, "rollback")
    assert language.path().read_bytes() == data
    assert (m.MODULES / "language.py").is_file()
    assert not (m.APP / ".pending.json").exists()
    assert (m.APP / ".previous.json").is_file()


def test_legacy_rollback_refuses_language_symlink_before_writes(printer):
    from qidi_child_lock import language

    (m.APP / ".managed").write_text("")
    (m.MODULES / "language.py").unlink()
    run(printer)
    language.path().symlink_to(config.CONFIG)
    before = contents(printer), config.CONFIG.read_bytes()
    with pytest.raises(ValueError, match=m.UNKNOWN):
        run(printer, "rollback")
    assert language.path().is_symlink()
    assert (contents(printer), config.CONFIG.read_bytes()) == before
    assert not (m.APP / ".pending.json").exists()


@pytest.mark.parametrize(
    "reason", ["active", "enabled", "pending", "locked", "hot", "link", "unknown"]
)
def test_language_refuses_unsafe_write(printer, reason):
    from contextlib import nullcontext

    from qidi_child_lock import language

    run(printer)
    before = config.CONFIG.read_bytes(), config.PROFILE.read_bytes()
    subprocess.run.reset_mock()
    if reason == "active":
        subprocess.check_output.side_effect = ["install ok installed", "active"]
    if reason == "enabled":
        subprocess.check_output.side_effect = ["install ok installed", "inactive", "enabled"]
    if reason == "pending":
        (m.APP / ".pending.json").touch()
    if reason == "hot":
        on_q2.check_idle.side_effect = ValueError()
    if reason == "link":
        language.path().symlink_to(config.CONFIG)
    with m.panel_lock() if reason == "locked" else nullcontext():
        with pytest.raises(ValueError):
            on_q2.execute(
                "language", "standard", printer, screen="fr" if reason == "unknown" else "en"
            )
    assert not language.path().exists() or language.path().is_symlink()
    assert (config.CONFIG.read_bytes(), config.PROFILE.read_bytes()) == before
    subprocess.run.assert_not_called()
