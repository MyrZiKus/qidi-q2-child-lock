"""No printer access. Exercise backup ordering, the desktop UI and simulated systemd."""

import json
import subprocess
import sys
from unittest.mock import Mock, call

import installer
import maintenance as m
import on_q2
import pytest
import recovery
from test_diagnostics import device as device
from test_maintenance import printer as printer

from qidi_child_lock import config

SAVED = dict(
    timeout=900,
    stop=True,
    auto=True,
    arch="aarch64",
    python="3.9.4",
    kernel="5.10.160",
    firmware="01.01.02.01",
    touch="found",
    display="found",
)
PASSWORD = "test only passphrase"


@pytest.mark.parametrize(
    "bad",
    [
        {"timeout": True},
        {"timeout": 86401},
        {"stop": 1},
        {"digest": "private"},
        {"firmware": "unknown"},
        {"kernel": "4.9.0-name"},
        {"auto": "false"},
        {"arch": "unsupported"},
        {"touch": "absent"},
        {"language": "de"},
        {"language": False},
    ],
)
def test_reject_foreign_data(bad):
    with pytest.raises(ValueError):
        recovery.parse(recovery.PREFIX + json.dumps({**SAVED, **bad}))


@pytest.mark.parametrize("data", [SAVED, dict(SAVED, language="en")])
def test_backup_authenticated_and_exclusive(tmp_path, data):
    pytest.importorskip("cryptography")
    path = tmp_path / "backup.q2lock"
    recovery.save(path, PASSWORD, data)
    assert recovery.load(path, PASSWORD) == data
    encrypted = path.read_bytes()
    assert PASSWORD.encode() not in encrypted and b"timeout" not in encrypted
    with pytest.raises(FileExistsError):
        recovery.save(path, PASSWORD, {**SAVED, "timeout": 66})
    assert path.read_bytes() == encrypted
    with pytest.raises(ValueError):
        recovery.load(path, PASSWORD + "x")
    path.write_bytes(encrypted[:-1] + bytes([encrypted[-1] ^ 1]))
    with pytest.raises(ValueError):
        recovery.load(path, PASSWORD)


def test_save_before_disable_even_with_split_ssh_output(tmp_path):
    pytest.importorskip("cryptography")
    path = tmp_path / "verified.q2lock"
    calls = []

    def request(action, settings):
        calls.append(action)
        ch = Mock()
        ch.recv_exit_status.return_value = 0
        if action == "snapshot":
            assert settings is None
            line = (recovery.PREFIX + json.dumps(SAVED)).encode()
        else:
            assert action == "prepare" and recovery.load(path, PASSWORD) == settings == SAVED
            line = b"Q2-PREPARED"
        ch.recv.side_effect = [b"Q2-READY\n", line[:3], line[3:] + b"\nQ2-DONE\n", b""]
        result = installer.exchange(ch, action, "standard", settings, "")
        assert PASSWORD not in repr(ch.mock_calls)
        assert json.loads(ch.sendall.call_args.args[0].split(b"\n", 1)[0]) == settings
        return result

    assert installer.prepare(request, (path, PASSWORD)) == ""
    assert calls == ["snapshot", "prepare"]


def test_local_error_never_requests_disable(monkeypatch, tmp_path):
    request = Mock(return_value=SAVED)
    monkeypatch.setattr(recovery, "save", Mock(side_effect=OSError()))
    with pytest.raises(installer.Problem, match="copy_failed"):
        installer.prepare(request, (tmp_path / "x", PASSWORD))
    request.assert_called_once_with("snapshot", None)


def test_snapshot_disconnect_never_attempts_disable(tmp_path):
    request = Mock(side_effect=installer.Problem("unconfirmed"))
    with pytest.raises(installer.Problem, match="diagnose_unknown"):
        installer.prepare(request, (tmp_path / "x", PASSWORD))
    request.assert_called_once_with("snapshot", None)


@pytest.fixture
def ready(device, monkeypatch):
    m.UNIT.write_bytes((device / "service/qidi-child-lock.service").read_bytes())
    original = subprocess.check_output.side_effect

    def output(args, **kwargs):
        if args[0] == "dpkg-query" and "--value" not in args and "timeout" not in kwargs:
            return "install ok installed"
        if args[0] == "systemctl" and "--value" in args:
            return {
                "FragmentPath": str(m.UNIT),
                "ActiveState": "inactive",
                "UnitFileState": "disabled",
            }[args[3]]
        if args[-1] == "qidi-child-lock.service" and subprocess.run.called:
            return "LoadState=loaded\nActiveState=inactive\nUnitFileState=disabled"
        return original(args, **kwargs)

    subprocess.check_output.side_effect = output
    subprocess.run.side_effect = None
    on_q2.check_idle.side_effect = None
    return device


def read(ready, capsys):
    on_q2.execute("snapshot", "standard", ready, stream=True)
    raw = capsys.readouterr().out
    cfg = config.read(config.CONFIG)
    assert cfg["digest"] not in raw and cfg["salt"] not in raw and "0427" not in raw
    subprocess.run.assert_not_called()
    return recovery.parse(raw)


def prepare(ready, data):
    on_q2.execute("prepare", "standard", ready, data, stream=True)


@pytest.mark.parametrize("stop", [True, False])
def test_only_guard_disabled_and_approvals_cleared(ready, capsys, stop):
    if not stop:
        config.PROFILE.unlink()
    old = config.CONFIG.read_bytes()
    data = read(ready, capsys)
    assert data["timeout"] == 900 and data["stop"] == stop and data["auto"]
    prepare(ready, data)
    assert "Q2-PREPARED" in capsys.readouterr().out
    assert subprocess.run.call_args_list == [
        call(["systemctl", "disable", "--now", "qidi-child-lock.service"], check=True, timeout=20)
    ]
    assert config.CONFIG.read_bytes() == old
    if stop:
        assert config.read(config.PROFILE) == json.loads(
            (ready / "config/profile.stop.example.json").read_text()
        )
    else:
        assert not config.PROFILE.exists()


@pytest.mark.parametrize(
    "case", ["hot", "change", "service", "pending", "extra", "missing", "console", "block"]
)
def test_failed_checks_leave_guard_alone(ready, capsys, case):
    saved = read(ready, capsys)
    before = config.PROFILE.read_bytes()
    if case == "hot":
        on_q2.check_idle.side_effect = [None, ValueError("not idle")]
    elif case == "change":
        config.write(dict(config.read(config.CONFIG), timeout=1300))
    elif case == "service":
        m.UNIT.write_text("unknown unit")
    elif case == "pending":
        (m.APP / ".pending.json").write_text("partial")
    elif case == "extra":
        saved["salt"] = "secret"
    elif case == "missing":
        saved = None
    elif case == "block":
        subprocess.check_output.side_effect = OSError()
    with pytest.raises((OSError, ValueError)):
        on_q2.execute("prepare", "standard", ready, saved, stream=case != "console")
    assert config.PROFILE.read_bytes() == before
    subprocess.run.assert_not_called()


@pytest.mark.parametrize("case", ["disable", "state", "write", "idle"])
def test_failed_shutdown_never_claims_panel_is_available(ready, capsys, case, monkeypatch):
    data = read(ready, capsys)
    if case == "disable":
        subprocess.run.side_effect = subprocess.TimeoutExpired("disable", 20)
    if case == "state":
        monkeypatch.setattr(on_q2, "require_inactive", Mock(side_effect=ValueError()))
    if case == "write":
        monkeypatch.setattr(m, "atomic_write", Mock(side_effect=OSError()))
    if case == "idle":
        on_q2.check_idle.side_effect = [None, None, ValueError()]
    with pytest.raises(ValueError, match="Preparation incomplete"):
        prepare(ready, data)
    assert "Q2-PREPARED" not in capsys.readouterr().out
    assert subprocess.run.call_count == 1 and subprocess.run.call_args.args[0][1] == "disable"


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows wizard")
def test_wizard_load_and_comparison_do_not_connect(monkeypatch):
    import windows_setup as gui

    root = gui.tk.Tk()
    root.withdraw()
    try:
        wizard = gui.Wizard(root)
        wizard.fields["host"].set("q2.local")
        wizard.fields["pin"].set("1234")
        monkeypatch.setattr(wizard, "copy_dialog", Mock(return_value=("file", PASSWORD)))
        monkeypatch.setattr(recovery, "load", Mock(return_value=SAVED))
        monkeypatch.setattr(installer, "run", Mock(side_effect=AssertionError))
        monkeypatch.setattr(gui.messagebox, "showinfo", Mock())
        monkeypatch.setattr(gui.messagebox, "showwarning", Mock())
        monkeypatch.setattr(gui.messagebox, "askyesno", Mock(return_value=False))
        wizard.detail = {**SAVED, "firmware": "01.01.03.04"}
        wizard.load_copy(compare=True)
        text = gui.messagebox.showinfo.call_args.args[1]
        assert "01.01.02.01" in text and "01.01.03.04" in text
        assert wizard.fields["pin"].get() == "1234"
        wizard.load_copy()
        assert wizard.variant == "stop" and not wizard.fields["pin"].get()
        assert wizard.screen == "ru"
        recovery.load.return_value = dict(SAVED, language="en")
        wizard.load_copy()
        assert wizard.screen == "en" and wizard.lang == 0
        assert wizard.fields["timeout"].get() == "900"
        # Only the fresh-install branch requires a new PIN after loading a copy.
        wizard._start("install")
        assert gui.messagebox.showwarning.call_args.args[1] == wizard.t("need_pin")
        wizard.messages.put(("prepare_ok", ""))
        wizard.poll()
        assert wizard.result == "panel_unconfirmed"
        assert gui.messagebox.askyesno.call_args.kwargs["default"] == "no"
        installer.run.assert_not_called()
    finally:
        root.destroy()


@pytest.mark.parametrize(
    "version", ["01.01.02.01", "01.01.02.01-1", "1:2.3~rc1+vendor-2", "1.2.3.4"]
)
def test_preparation_during_qualification(ready, capsys, version):
    import diagnostics
    import inspection

    original = subprocess.check_output.side_effect

    def tagged(cmd, **kwargs):
        return original(cmd, **kwargs).replace("01.01.02.01", version)

    subprocess.check_output.side_effect = tagged
    profile = json.loads((ready / "config/profile.stop.example.json").read_text())
    profile["firmware"] = version
    config.PROFILE.write_text(json.dumps(profile))
    report = inspection.collect(ready)
    assert (
        report["firmware"] == report["expected"] == ("unknown" if version == "1.2.3.4" else version)
    )
    assert report["profile"] == diagnostics.guidance(report) == "qualifying"
    for lang in (0, 1):
        assert diagnostics.GUIDANCE["qualifying"][lang] in diagnostics.render(report, lang)
    with pytest.raises(ValueError):
        config.profile(profile, version, "daemon")
    data = read(ready, capsys)
    assert data["firmware"] == version
    prepare(ready, data)
    assert config.read(config.PROFILE)["firmware"] == "UNVERIFIED"


@pytest.mark.parametrize(
    "bad",
    [
        {"input_verified": 0},
        {"plane": False},
        {"plane": -1},
        {"matrix": [0] * 6},
        {"mode": "bad"},
        {"allow_continuous_with_panel_stop": True},
        {"unexpected": True},
        {"firmware": "01.01.02.01\nprivate"},
    ],
)
def test_malformed_profile_is_not_a_draft(ready, bad):
    import inspection

    profile = json.loads((ready / "config/profile.example.json").read_text())
    profile.update(firmware="01.01.02.01")
    profile.update(bad)
    config.PROFILE.write_text(json.dumps(profile))
    assert inspection.collect(ready)["profile"] == "unsafe"
    with pytest.raises(ValueError, match="Refusing unknown installation"):
        on_q2.execute("snapshot", "standard", ready, stream=True)
    subprocess.run.assert_not_called()


def test_save_race_never_attempts_disable(monkeypatch, tmp_path):
    request = Mock(return_value=SAVED)
    monkeypatch.setattr(recovery, "save", Mock(side_effect=FileExistsError()))
    with pytest.raises(installer.Problem, match="copy_exists"):
        installer.prepare(request, (tmp_path / "conflict.q2lock", PASSWORD))
    request.assert_called_once_with("snapshot", None)


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows wizard")
@pytest.mark.parametrize("retry", [True, False])
def test_save_dialog_requires_new_filename(monkeypatch, tmp_path, retry):
    import windows_setup as gui

    existing = tmp_path / "old.q2lock"
    existing.write_bytes(b"original")
    fresh = str(tmp_path / "new.q2lock")
    dialog = Mock(side_effect=[str(existing), fresh if retry else ""])
    monkeypatch.setattr(gui.filedialog, "asksaveasfilename", dialog)
    monkeypatch.setattr(gui.simpledialog, "askstring", Mock(return_value=PASSWORD))
    monkeypatch.setattr(gui.messagebox, "showwarning", Mock())
    wizard = Mock()
    wizard.t = lambda key: key
    result = gui.Wizard.copy_dialog(wizard, True)
    assert result == ((fresh, PASSWORD) if retry else None)
    assert all(c.kwargs["confirmoverwrite"] is False for c in dialog.call_args_list)
    assert gui.messagebox.showwarning.call_args.args[1] == "copy_exists"
    assert gui.simpledialog.askstring.call_count == (2 if retry else 0)
    assert existing.read_bytes() == b"original"


def test_language_backup_rechecked_before_disable(ready, capsys):
    from qidi_child_lock import language

    m.atomic_write(language.path(), '{"language":"en"}', 0o600)
    data = read(ready, capsys)
    assert data["language"] == "en"
    m.atomic_write(language.path(), '{"language":"ru"}', 0o600)
    with pytest.raises(ValueError, match="settings changed"):
        prepare(ready, data)
    subprocess.run.assert_not_called()


def test_standalone_backup_never_prepares_or_stops(monkeypatch, tmp_path):
    request = Mock(return_value=SAVED)
    save = Mock()
    monkeypatch.setattr(recovery, "save", save)
    path = tmp_path / "prefs.q2lock"
    assert installer.prepare(request, (path, PASSWORD), backup_only=True) == ""
    request.assert_called_once_with("snapshot", None)
    save.assert_called_once_with(path, PASSWORD, SAVED)


def current_files(root):
    for name, (path, _) in m.program_paths(root).items():
        path.write_bytes((root / name).read_bytes())


def test_check_running_legacy_then_update_without_uninstall(ready, capsys):
    import diagnostics

    old = m.UNIT.read_text().replace(
        "ExecCondition=/usr/local/bin/qidi-child-lock check-profile\n", ""
    )
    m.UNIT.write_text(old)
    before = config.CONFIG.read_bytes()
    on_q2.execute("check", "standard", ready, stream=True)
    report = diagnostics.parse(capsys.readouterr().out)
    assert report["files"] == "other" and report["guard"] == "active"
    assert read(ready, capsys)["timeout"] == 900
    subprocess.run.assert_not_called()
    on_q2.execute("update", "standard", ready, stream=True)
    assert subprocess.run.call_args_list == [
        call(["systemctl", "disable", "--now", "qidi-child-lock.service"], check=True, timeout=20),
        call(["/bin/sh", "scripts/install.sh", "--check-update"], cwd=ready, check=True),
        call(["systemctl", "daemon-reload"], check=True),
    ]
    assert config.CONFIG.read_bytes() == before
    assert (
        m.load_backup(m.APP / ".previous.json")["files"]["service/qidi-child-lock.service"] == old
    )
    subprocess.run.reset_mock()
    on_q2.execute("update", "standard", ready, stream=True, startup=None)
    assert "Already up to date" in capsys.readouterr().out
    subprocess.run.assert_not_called()


def test_check_installed_inactive_uses_update_probe(ready, monkeypatch, capsys):
    import diagnostics
    import inspection

    monkeypatch.setattr(inspection, "service", lambda _: ("inactive", "disabled"))
    on_q2.execute("check", "standard", ready, stream=True)
    assert diagnostics.parse(capsys.readouterr().out)["files"] == "other"
    subprocess.run.assert_called_once_with(
        ["/bin/sh", "scripts/install.sh", "--check-update"], cwd=ready, check=True
    )


@pytest.mark.parametrize("reason", ["hot", "pending", "foreign", "failed_stop"])
def test_no_update_when_stop_is_unsafe(ready, reason):
    if reason == "hot":
        on_q2.check_idle.side_effect = [None, ValueError("hot")]
    if reason == "pending":
        (m.APP / ".pending.json").touch()
    if reason == "foreign":
        m.UNIT.write_text("unrelated unit")
    if reason == "failed_stop":
        subprocess.run.side_effect = subprocess.TimeoutExpired("disable", 20)
    old = m.installed(m.layout(ready))
    with pytest.raises(ValueError):
        on_q2.execute("update", "standard", ready, stream=True)
    assert m.installed(m.layout(ready)) == old
    assert subprocess.run.call_count == int(reason == "failed_stop")


def test_stop_without_firmware_reset(ready):
    before = config.CONFIG.read_bytes(), config.PROFILE.read_bytes()
    on_q2.execute("disable_boot", "standard", ready, stream=True)
    subprocess.run.assert_called_once_with(
        ["systemctl", "disable", "--now", "qidi-child-lock.service"], check=True, timeout=20
    )
    assert before == (config.CONFIG.read_bytes(), config.PROFILE.read_bytes())


@pytest.mark.parametrize("boot", ["enabled", "disabled"])
def test_failed_guard_requires_explicit_stop_before_update(ready, monkeypatch, boot):
    import inspection

    original = inspection.service

    def service(name):
        if name != "qidi-child-lock":
            return original(name)
        if not subprocess.run.called:
            return "failed", boot
        if subprocess.run.call_args.args[0][1] == "disable":
            return "failed", "disabled"
        return "inactive", "disabled"

    monkeypatch.setattr(inspection, "service", service)
    before = m.installed(m.layout(ready)), config.CONFIG.read_bytes(), config.PROFILE.read_bytes()
    with pytest.raises(ValueError) as error:
        on_q2.execute("update", "standard", ready, stream=True, startup=None)
    assert installer.failure(str(error.value)) == "active"
    with pytest.raises(ValueError, match=m.UNKNOWN):
        on_q2.execute("snapshot", "standard", ready, stream=True)
    subprocess.run.assert_not_called()
    on_q2.execute("disable_boot", "standard", ready, stream=True)
    assert subprocess.run.call_args_list == [
        call(["systemctl", "disable", "--now", "qidi-child-lock.service"], check=True, timeout=20),
        call(["systemctl", "reset-failed", "qidi-child-lock.service"], check=True, timeout=20),
    ]
    assert before == (
        m.installed(m.layout(ready)),
        config.CONFIG.read_bytes(),
        config.PROFILE.read_bytes(),
    )
    on_q2.execute("update", "standard", ready, stream=True, startup=None)
    assert m.load_backup(m.APP / ".previous.json")["files"] == before[0]


@pytest.mark.parametrize("case", ["foreign", "pending", "still_failed"])
def test_failed_guard_stop_requires_trusted_unit_and_final_inactive_state(ready, monkeypatch, case):
    import inspection

    original = inspection.service
    monkeypatch.setattr(
        inspection,
        "service",
        lambda name: ("failed", "disabled") if name == "qidi-child-lock" else original(name),
    )
    if case == "foreign":
        m.UNIT.write_text("unrelated unit")
    elif case == "pending":
        (m.APP / ".pending.json").touch()
    else:
        monkeypatch.setattr(on_q2, "require_inactive", Mock(side_effect=ValueError()))
    with pytest.raises(
        ValueError, match="Stop unconfirmed" if case == "still_failed" else m.UNKNOWN
    ):
        on_q2.execute("disable_boot", "standard", ready, stream=True)
    if case != "still_failed":
        subprocess.run.assert_not_called()


@pytest.mark.parametrize(
    "case", ["ok", "missing_pin", "without_profile", "foreign", "pending", "failed"]
)
def test_startup_is_not_an_immediate_activation(ready, case, monkeypatch, capsys):
    import inspection

    current_files(ready)
    cfg = dict(config.read(config.CONFIG), auto=False)
    if case == "missing_pin":
        cfg = config.DEFAULT.copy()
    if case == "without_profile":
        config.PROFILE.unlink()
    if case == "foreign":
        m.CLI.write_text("unrelated")
    if case == "pending":
        (m.APP / ".pending.json").touch()
    config.write(cfg)
    before = m.private_text(config.PROFILE)
    monkeypatch.setattr(
        inspection, "service", lambda _: ("inactive", "disabled" if case == "failed" else "enabled")
    )
    if case in ("ok", "without_profile"):
        on_q2.execute("enable_boot", "standard", ready, stream=True)
        assert on_q2.check_idle.call_args_list == [call(allow_ready=True), call(allow_ready=True)]
        assert "Q2-STARTUP-ENABLED" in capsys.readouterr().out
        assert config.read(config.CONFIG) == dict(cfg, auto=True)
        subprocess.run.assert_called_once_with(
            ["systemctl", "enable", "qidi-child-lock.service"], check=True, timeout=20
        )
    else:
        with pytest.raises(ValueError):
            on_q2.execute("enable_boot", "standard", ready, stream=True)
        assert config.read(config.CONFIG) == cfg
        assert [c.args[0][1] for c in subprocess.run.call_args_list] == (
            ["enable", "disable"] if case == "failed" else []
        )
    assert m.private_text(config.PROFILE) == before


@pytest.mark.parametrize("action", ["settings", "snapshot"])
def test_preferences_accept_cold_ready_and_refuse_hot(ready, action, monkeypatch):
    save = Mock()
    monkeypatch.setattr(on_q2, "save_settings", save)
    settings = installer.settings_for(action, "370", "", "")
    on_q2.check_idle.side_effect = ValueError("hot")
    with pytest.raises(ValueError, match="hot"):
        on_q2.execute(action, "standard", ready, settings, stream=True)
    save.assert_not_called()
    on_q2.check_idle.side_effect = None
    on_q2.execute(action, "standard", ready, settings, stream=True)
    assert on_q2.check_idle.call_args_list == [call(allow_ready=True)] * 2
    if action == "settings":
        save.assert_called_once_with(config, settings)
    else:
        save.assert_not_called()
    subprocess.run.assert_not_called()


@pytest.mark.parametrize("action", ["disable_boot", "language", "prepare", "rollback", "remove"])
def test_unrelated_operations_still_require_idle(ready, action):
    def require_idle(*, allow_ready=False):
        assert not allow_ready
        raise ValueError("Ready refused")

    on_q2.check_idle.side_effect = require_idle
    settings = SAVED if action == "prepare" else None
    screen = "en" if action == "language" else None
    with pytest.raises(ValueError, match="Ready refused"):
        on_q2.execute(action, "stop", ready, settings, stream=True, screen=screen)
    subprocess.run.assert_not_called()


def test_boot_condition_requires_verified_profile(ready, monkeypatch):
    from qidi_child_lock import cli, runtime

    monkeypatch.setattr(runtime, "platform_check", lambda: "1.2")
    monkeypatch.setattr(runtime, "run", Mock(side_effect=AssertionError))
    assert cli.execute(["check-profile"]) == 0
    for name in ("profile.example.json", "profile.stop.example.json"):
        config.PROFILE.write_bytes((ready / "config" / name).read_bytes())
        with pytest.raises(ValueError):
            cli.execute(["check-profile"])


@pytest.mark.parametrize(
    "enabled,choice,expected",
    [
        (True, None, True),
        (False, None, False),
        (False, True, True),
        (True, True, True),
        (True, False, False),
    ],
)
def test_update_restores_startup_only_after_commit(
    ready, monkeypatch, capsys, enabled, choice, expected
):
    import inspection

    before = dict(config.read(config.CONFIG), auto=False)
    config.write(before)
    original = inspection.service

    def service(name):
        if name != "qidi-child-lock":
            return original(name)
        if not subprocess.run.called:
            return ("active", "enabled") if enabled else ("inactive", "disabled")
        if subprocess.run.call_args.args[0][1] == "enable":
            assert (m.APP / ".previous.json").is_file() and not (m.APP / ".pending.json").exists()
            return "inactive", "enabled"
        return "inactive", "disabled"

    monkeypatch.setattr(inspection, "service", service)
    on_q2.execute("update", "standard", ready, stream=True, startup=choice)
    # Initial check, optional stop checks, replacement and optional startup.
    assert on_q2.check_idle.call_args_list == [call(allow_ready=True)] * (
        2 + 2 * enabled + expected
    )
    assert config.read(config.CONFIG) == dict(before, auto=choice is True)
    assert config.read(config.PROFILE)["firmware"] == "UNVERIFIED"
    commands = [c.args[0][1] for c in subprocess.run.call_args_list]
    assert commands == (["disable"] if enabled else []) + [
        "scripts/install.sh",
        "daemon-reload",
    ] + (["enable"] if expected else [])
    output = capsys.readouterr().out
    assert ("Q2-STARTUP-ENABLED" if expected else "Q2-STARTUP-DISABLED") in output


@pytest.mark.parametrize("empty", [True, False])
def test_update_missing_guard_distinguishes_empty_from_leftovers(ready, monkeypatch, empty):
    import inspection

    monkeypatch.setattr(inspection, "service", lambda _: ("absent", "absent"))
    if empty:
        for obj, name in [(m, "APP"), (m, "UNIT"), (m, "CLI"), (config, "ROOT")]:
            monkeypatch.setattr(obj, name, ready / "missing" / name)
    with pytest.raises(ValueError, match="not installed" if empty else m.UNKNOWN):
        on_q2.execute("update", "standard", ready, stream=True, startup=None)
    subprocess.run.assert_not_called()


@pytest.mark.parametrize(
    "choice,auto,commands",
    [
        (None, False, []),
        (True, True, []),
        (False, True, ["disable"]),
        (True, False, ["disable", "enable"]),
    ],
)
def test_current_active_update_honors_checkbox(ready, monkeypatch, capsys, choice, auto, commands):
    import inspection

    current_files(ready)
    before = dict(config.read(config.CONFIG), auto=auto)
    config.write(before)
    profile = config.PROFILE.read_bytes()
    previous = m.APP / ".previous.json"
    previous.write_bytes(b"untouched")
    original = inspection.service

    def service(name):
        if name == "qidi-child-lock" and subprocess.run.called:
            return "inactive", "enabled" if subprocess.run.call_args.args[0][
                1
            ] == "enable" else "disabled"
        return original(name)

    monkeypatch.setattr(inspection, "service", service)
    on_q2.execute("update", "standard", ready, stream=True, startup=choice)
    assert [c.args[0][1] for c in subprocess.run.call_args_list] == commands
    assert config.read(config.CONFIG) == dict(before, auto=auto or choice is True)
    assert config.PROFILE.read_bytes() == profile and previous.read_bytes() == b"untouched"
    output = capsys.readouterr().out
    if commands:
        assert "Q2-STARTUP-ONLY" in output
        assert ("Q2-STARTUP-ENABLED" if choice else "Q2-STARTUP-DISABLED") in output
    else:
        assert "Already up to date" in output


@pytest.mark.parametrize(
    "active,pin,verified,expected",
    [
        (True, True, True, None),
        (False, True, True, None),
        (False, False, False, "set_pin"),
        (False, True, False, "hardware"),
        (True, True, False, None),
    ],
)
def test_current_update_suggests_only_applicable_action(
    ready, monkeypatch, capsys, active, pin, verified, expected
):
    import inspection

    current_files(ready)
    if not pin:
        config.write(config.DEFAULT.copy())
    if verified:
        profile = config.read(config.PROFILE)
        profile["firmware"] = SAVED["firmware"]
        config.PROFILE.write_text(json.dumps(profile))
    else:
        config.PROFILE.unlink()
    if not active:
        monkeypatch.setattr(inspection, "service", lambda _: ("inactive", "disabled"))
    on_q2.execute_locked(
        "update", "standard", ready, None, stream=True, startup=None, lock_path=ready / "setup.lock"
    )
    output = capsys.readouterr().out.splitlines()
    assert output == ["Already up to date. No files changed."] + (
        ["Q2-NEXT " + expected] if expected else []
    )
    subprocess.run.assert_not_called()


def test_update_can_enable_when_already_current(ready, monkeypatch, capsys):
    import inspection

    current_files(ready)
    profile = config.PROFILE.read_bytes()
    monkeypatch.setattr(
        inspection,
        "service",
        lambda _: ("inactive", "enabled" if subprocess.run.called else "disabled"),
    )
    on_q2.execute("update", "standard", ready, stream=True, startup=True)
    subprocess.run.assert_called_once_with(
        ["systemctl", "enable", "qidi-child-lock.service"], check=True, timeout=20
    )
    assert config.PROFILE.read_bytes() == profile and not (m.APP / ".previous.json").exists()
    assert "Q2-STARTUP-ONLY" in capsys.readouterr().out


@pytest.mark.parametrize("case", ["missing_pin", "probe", "enable"])
def test_update_startup_failure_order(ready, case):
    if case == "missing_pin":
        config.write(config.DEFAULT.copy())
    if case == "probe":
        subprocess.run.side_effect = [None, subprocess.CalledProcessError(1, "probe")]
    before = config.CONFIG.read_bytes()
    with pytest.raises((ValueError, subprocess.CalledProcessError)) as error:
        on_q2.execute("update", "standard", ready, stream=True, startup=True)
    commands = [c.args[0][1] for c in subprocess.run.call_args_list]
    if case == "missing_pin":
        assert not commands and "PIN" in str(error.value)
    elif case == "probe":
        assert "enable" not in commands and not (m.APP / ".previous.json").exists()
    else:
        assert commands[-2:] == ["enable", "disable"]
        assert installer.failure(str(error.value)) == "update_boot_unknown"
        assert (m.APP / ".previous.json").is_file()
    assert config.CONFIG.read_bytes() == before
