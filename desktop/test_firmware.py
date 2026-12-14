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
    ],
)
def test_reject_foreign_data(bad):
    with pytest.raises(ValueError):
        recovery.parse(recovery.PREFIX + json.dumps({**SAVED, **bad}))


def test_backup_authenticated_and_exclusive(tmp_path):
    pytest.importorskip("cryptography")
    path = tmp_path / "backup.q2lock"
    recovery.save(path, PASSWORD, SAVED)
    assert recovery.load(path, PASSWORD) == SAVED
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
        assert wizard.fields["timeout"].get() == "900"
        wizard.start("install")
        assert gui.messagebox.showwarning.call_args.args[1] == wizard.t("need_pin")
        wizard.messages.put(("prepare_ok", ""))
        wizard.poll()
        assert wizard.result == "panel_unconfirmed"
        assert gui.messagebox.askyesno.call_args.kwargs["default"] == "no"
        installer.run.assert_not_called()
    finally:
        root.destroy()
