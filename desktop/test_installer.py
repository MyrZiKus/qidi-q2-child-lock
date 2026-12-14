"""No printer, credentials or network required."""

import hashlib
import json
import shlex
import socket
import sys
import threading
import time
from pathlib import Path
from string import Formatter
from unittest.mock import Mock

import diagnostics
import installer
import on_q2
import pytest
from labels import TEXT


@pytest.mark.parametrize("timeout", ["0", "86401", "30.5", "-1", "０１"])
def test_bad_timeout(timeout):
    with pytest.raises(installer.Problem, match="timeout_error"):
        installer.settings_for("install", timeout, "", "")


@pytest.mark.parametrize(
    "pin,repeat", [("123", "123"), ("1234", ""), ("１２３４", "１２３４"), ("a234", "a234")]
)
def test_bad_pin(pin, repeat):
    with pytest.raises(installer.Problem, match="pin_error"):
        installer.settings_for("settings", "1", pin, repeat)


def test_settings_are_optional_and_never_activated():
    assert installer.settings_for("install", "", "", "")["timeout"] == 60
    with pytest.raises(installer.Problem, match="no_changes"):
        installer.settings_for("settings", "", "", "")
    for action in ("remove", "check", "diagnose"):
        assert installer.settings_for(action, "bad", "x", "y") is None
    assert installer.settings_for("install", "86400", "", "") == dict(
        installer.config.DEFAULT, timeout=86400
    )
    cfg = installer.settings_for("settings", "1", "0148", "0148")
    assert not cfg["auto"] and installer.config.verify(cfg, "0148")
    assert installer.validate("q2.local", "mks", "2222", "", "") == 2222
    for port in ("22.0", "0", "99999"):
        with pytest.raises(installer.Problem):
            installer.validate("q2.local", "mks", port, "", "")
    with pytest.raises(installer.Problem):
        installer.validate("q2.local", "mks", "22", "first\nsecond", "")


def test_key_requires_confirmation_and_changed_key_is_refused():
    key = Mock()
    key.asbytes.return_value = b"fixture"
    keys = installer.SessionKeys()
    host = "[q2.local]:2200"
    confirm = Mock(return_value=False)
    with pytest.raises(installer.Problem, match="cancelled"):
        keys.verify(host, key, confirm)
    assert not keys.keys
    confirm.return_value = True
    keys.verify(host, key, confirm)
    assert keys.keys[host].startswith("SHA256:")
    keys.verify(host, key, confirm)
    assert confirm.call_count == 2
    key.asbytes.return_value = b"replacement"
    with pytest.raises(installer.Problem, match="changed"):
        keys.verify(host, key, confirm)
    assert confirm.call_count == 2


@pytest.fixture
def channel(monkeypatch):
    ch = Mock()
    ch.recv_exit_status.return_value = 0
    ch.exit_status_ready.return_value = True
    monkeypatch.setattr(installer.secrets, "token_hex", lambda _: "abc")
    return ch


REPORT = dict.fromkeys(diagnostics.FIELDS, "unknown")
REPORT["firmware"] = "01.01.02.01"
FRESH = dict(
    REPORT,
    files="absent",
    guard="absent",
    startup="absent",
    pin="unset",
    pending="absent",
    settings="absent",
)
REPORT_LINE = (diagnostics.PREFIX + json.dumps(REPORT) + "\n").encode()


@pytest.mark.parametrize("action", [a for a in installer.ACTIONS if a not in ("prepare", "backup")])
def test_stream_only_after_sudo_and_ready(channel, action):
    cfg = installer.settings_for(action, "90", "0061", "0061")
    channel.recv.side_effect = [
        b"Q2-SU",
        b"DO-abc",
        b"Q2-RE",
        b"ADY\n",
        b"private banner\nTouch /dev/input/event1\n"
        + REPORT_LINE
        + (b"Q2-STARTUP-ENABLED\n" if action == "enable_boot" else b"")
        + (b"Q2-STARTUP-DISABLED\n" if action == "update" else b"")
        + b"Q2-DONE\n",
        b"",
    ]
    screen = "en" if action == "language" else None
    text = installer.exchange(channel, action, "standard", cfg, "test-password", screen=screen)
    if action == "update":
        assert text.status == "update_ok"
        text = text.detail
    assert text == (REPORT if action in ("diagnose", "check") else "Touch /dev/input/event1")
    command = shlex.split(channel.exec_command.call_args.args[0])
    if screen:
        assert command.pop() == "screen=en"
    assert command[-3:] == [action, "standard", "stream"]
    assert "test-password" not in repr(command)
    auth, upload = channel.sendall.call_args_list
    assert auth.args[0] == b"test-password\n"
    header, _, blob = upload.args[0].partition(b"\n")
    assert json.loads(header) == cfg
    if cfg:
        assert cfg["digest"] not in repr(command)
        assert not cfg["auto"] and installer.config.verify(cfg, "0061")
    assert hashlib.sha256(blob).hexdigest() == command[-4]
    assert set(json.loads(blob)) == set(installer.setup_q2.FILES)
    channel.shutdown_write.assert_called_once()


def test_missing_diagnostic_report_never_falls_back_to_raw_output(channel):
    channel.recv.side_effect = [b"Q2-READY\n", b"Python 192.168.10.1\nQ2-DONE\n", b""]
    with pytest.raises(installer.Problem, match="invalid_report"):
        installer.exchange(channel, "diagnose", "standard", None, "")


def test_install_startup_request_requires_pin_and_ack(channel):
    with pytest.raises(installer.Problem, match="need_pin"):
        installer.exchange(
            channel, "install", "standard", installer.config.DEFAULT, "", startup=True
        )
    channel.exec_command.assert_not_called()
    cfg = installer.settings_for("install", "900", "0123", "0123")
    channel.recv.side_effect = [b"Q2-READY\n", b"Q2-DONE\n", b""]
    with pytest.raises(installer.Problem, match="startup_unknown"):
        installer.exchange(channel, "install", "stop", cfg, "", screen="en", startup=True)
    cmd = shlex.split(channel.exec_command.call_args.args[0])
    assert on_q2.options(cmd[-2:]) == {"screen": "en", "startup": True}
    for args in (["startup=off"], ["startup=on", "startup=on"]):
        with pytest.raises(ValueError):
            on_q2.options(args)
    with pytest.raises(ValueError, match="PIN"):
        on_q2.execute("install", "stop", None, installer.config.DEFAULT, stream=True, startup=True)
    channel.recv.side_effect = [b"Q2-READY\n", b"Q2-STARTUP-ENABLED\nQ2-DONE\n", b""]
    assert installer.exchange(channel, "install", "stop", cfg, "", startup=True) == ""


def test_no_password_prompt_and_failed_script(channel):
    channel.recv.side_effect = [b"Q2-READY\n", b"Already exists: /opt/qidi-child-lock\n", b""]
    channel.recv_exit_status.return_value = 1
    with pytest.raises(installer.Problem, match="exists"):
        installer.exchange(channel, "check", "standard", None, "test-password")
    assert channel.sendall.call_count == 1
    assert b"test-password" not in channel.sendall.call_args.args[0]


def test_no_upload_on_bad_sudo(channel):
    channel.recv.side_effect = [b"Q2-SUDO-abc", b"Q2-SUDO-abc"]
    with pytest.raises(installer.Problem, match="sudo_error"):
        installer.exchange(channel, "remove", "standard", None, "wrong")
    channel.sendall.assert_called_once_with(b"wrong\n")


def test_lost_connection_does_not_report_success(channel):
    channel.recv.side_effect = [b"Q2-READY\n", b"Installed, inactive.\n", b""]
    with pytest.raises(installer.Problem, match="unconfirmed"):
        installer.exchange(channel, "install", "stop", installer.config.DEFAULT, "")
    channel.recv.side_effect = [b"Q2-READY\n", b"Installed, inactive.\n", b""]
    channel.recv_exit_status.return_value = 1
    with pytest.raises(installer.Problem, match="partial"):
        installer.exchange(channel, "install", "stop", installer.config.DEFAULT, "")


def test_timeout_after_upload_is_not_a_cancellation(channel, monkeypatch):
    channel.recv.side_effect = [b"Q2-READY\n"]
    monkeypatch.setattr(installer.time, "monotonic", Mock(side_effect=[0, 1, 91]))
    with pytest.raises(installer.Problem, match="unconfirmed"):
        installer.exchange(channel, "remove", "standard", None, "")
    channel.sendall.assert_called_once()


@pytest.mark.parametrize(
    "message, reason",
    [
        ("Unsupported Q2 firmware version format", "firmware_format"),
        ("Q2 firmware package missing", "firmware_missing"),
    ],
)
def test_guide_reports_specific_firmware_error_before_first_step(channel, message, reason):
    channel.recv.side_effect = [b"Q2-READY\n", f"Operation failed: {message}\n".encode(), b""]
    channel.recv_exit_status.return_value = 1
    ask = Mock()
    with pytest.raises(installer.Problem, match=f"^{reason}$"):
        installer.exchange(channel, "hardware", "stop", None, "", guide=installer.Guide(ask))
    ask.assert_not_called()
    assert all("qd-q2-system" in text for text in TEXT[reason])


@pytest.mark.parametrize(
    "action",
    [
        "enable_boot",
        "disable_boot",
        "update",
        "install",
        "check",
        "hardware",
        "rollback",
        "settings",
        "snapshot",
    ],
)
def test_error_mentions_accepted_idle_states(channel, action):
    accepts_ready = action in (
        "check",
        "install",
        "update",
        "hardware",
        "enable_boot",
        "settings",
        "snapshot",
    )
    key = "cold_ready" if accepts_ready else "cold"
    channel.recv.side_effect = [
        b"Q2-READY\n",
        b"Operation failed: Ineligible printer state.\n",
        b"",
    ]
    channel.recv_exit_status.return_value = 1
    with pytest.raises(installer.Problem, match=f"^{key}$"):
        installer.exchange(
            channel,
            action,
            "standard",
            installer.settings_for(action, "60", "", ""),
            "",
            guide=installer.Guide(Mock()) if action == "hardware" else None,
        )
    assert all(("Ready" in message) == accepts_ready for message in TEXT[key])


def test_removal_failure_is_not_preflight():
    assert installer.failure("Command ['/bin/sh', 'scripts/uninstall.sh'] failed") == "remove_error"
    assert installer.failure("Command ['/bin/sh', 'scripts/install.sh'] failed") == "probe"


def test_identical_update_never_claims_a_new_backup(channel):
    channel.recv.side_effect = [
        b"Q2-READY\n",
        b"Already up to date. No files changed.\nQ2-DONE\n",
        b"",
    ]
    assert installer.exchange(channel, "update", "standard", None, "") == installer.ActionResult(
        "current", ""
    )


def test_boot_only_off_and_panel_suggestions(channel):
    def request(markers):
        channel.recv.side_effect = [b"Q2-READY\n", markers + b"Q2-DONE\n", b""]
        return installer.exchange(channel, "update", "standard", None, "", startup=False)

    markers = b"Q2-STARTUP-DISABLED\nQ2-STARTUP-ONLY\n"
    assert request(markers).status == "boot_off_ok"
    assert request(markers + b"Q2-NEXT set_pin\n").next_step == "set_pin"
    assert request(markers + b"Q2-NEXT hardware\n").next_step == "hardware"
    assert request(markers + b"Q2-NEXT remove\n").next_step is None
    assert installer.failure("Child Lock is not installed") == "not_installed"


@pytest.mark.parametrize("choice", [None, True])
def test_update_startup_has_its_own_acknowledgement(channel, choice):
    log = b"Verified 17 files. Service inactive and disabled.\n"

    def request(markers):
        channel.recv.side_effect = [b"Q2-READY\n", log + markers + b"Q2-DONE\n", b""]
        return installer.exchange(channel, "update", "standard", None, "", startup=choice)

    result = request(b"Q2-STARTUP-ENABLED\n")
    assert result == installer.ActionResult("update_boot_ok", "Verified 17 files.")
    cmd = shlex.split(channel.exec_command.call_args.args[0])
    assert on_q2.options(cmd[-1:]) == {"startup": choice}
    assert channel.sendall.call_args.args[0].startswith(b"null\n")
    assert request(b"Q2-STARTUP-ENABLED\nQ2-STARTUP-ONLY\n").status == "boot_only_ok"
    for bad in (b"", b"Q2-STARTUP-ENABLED\nQ2-STARTUP-DISABLED\n"):
        with pytest.raises(installer.Problem, match="startup_unknown"):
            request(bad)
    if choice is None:
        assert request(b"Q2-STARTUP-DISABLED\n").status == "update_ok"


@pytest.mark.parametrize("state", [["active"], ["inactive", "enabled"]])
def test_settings_refuse_running_or_enabled_service(monkeypatch, state):
    monkeypatch.setattr(on_q2.subprocess, "check_output", Mock(side_effect=state))
    with pytest.raises(ValueError, match="service state"):
        on_q2.require_inactive()


def test_settings_preserve_existing_pin_or_change_it_explicitly(monkeypatch, tmp_path):
    cfg = installer.config
    dest = Mock()
    dest.is_symlink.return_value = False
    dest.stat.return_value.st_uid = 0
    dest.stat.return_value.st_mode = 0o700
    monkeypatch.setattr(cfg, "ROOT", dest)
    monkeypatch.setattr(cfg, "CONFIG", tmp_path / "config.json")
    app = tmp_path / "app"
    (app / "qidi_child_lock").mkdir(parents=True)
    (app / ".managed").touch()
    (app / "qidi_child_lock/config.py").write_bytes(Path(cfg.__file__).read_bytes())
    monkeypatch.setattr(
        on_q2, "Path", lambda path: app if path == "/opt/qidi-child-lock" else Path(path)
    )
    monkeypatch.setattr(on_q2, "require_inactive", Mock())
    monkeypatch.setattr(cfg, "read", lambda path: json.loads(path.read_text()))
    monkeypatch.setattr(cfg, "write", lambda data: cfg.CONFIG.write_text(json.dumps(data)))
    on_q2.save_settings(cfg, installer.settings_for("install", "30", "0123", "0123"))
    on_q2.save_settings(cfg, installer.settings_for("settings", "900", "", ""))
    saved = cfg.read(cfg.CONFIG)
    assert cfg.verify(saved, "0123") and saved["timeout"] == 900 and not saved["auto"]
    on_q2.save_settings(cfg, installer.settings_for("settings", "", "1234", "1234"))
    assert cfg.read(cfg.CONFIG)["timeout"] == 900
    assert cfg.verify(cfg.read(cfg.CONFIG), "1234")
    assert on_q2.require_inactive.call_count == 3
    (app / ".pending.json").touch()
    with pytest.raises(ValueError, match="Recovery required"):
        on_q2.save_settings(cfg, cfg.DEFAULT)
    (app / ".pending.json").unlink()
    (app / ".managed").unlink()
    with pytest.raises(ValueError, match="unknown installation"):
        on_q2.save_settings(cfg, cfg.DEFAULT)


@pytest.mark.parametrize("action", ["settings", "install"])
def test_reject_auto_before_any_remote_command(monkeypatch, tmp_path, action):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(on_q2.subprocess, "run", Mock(side_effect=AssertionError))
    cfg = dict(installer.settings_for(action, "60", "1234", "1234"), auto=True)
    with pytest.raises(ValueError, match="Auto-lock"):
        on_q2.execute(action, "standard", tmp_path, cfg)


def test_bilingual_action_text():
    def fields(text):
        return sorted(
            (name, spec, conversion)
            for _, name, spec, conversion in Formatter().parse(text)
            if name is not None
        )

    for catalog in (
        TEXT,
        installer.setup_q2.TEXT,
        diagnostics.GUIDANCE,
        diagnostics.FIELDS,
        diagnostics.VALUES,
    ):
        for key, (ru, en) in catalog.items():
            assert ru.strip() and en.strip() and fields(ru) == fields(en), key
    for action in installer.ACTIONS:
        assert action in TEXT and action + "_ok" in TEXT
        if action != "diagnose":
            assert action + "_question" in TEXT


@pytest.mark.parametrize("use_key", [False, True])
def test_ssh_roundtrip_through_local_socketpair(monkeypatch, tmp_path, use_key):
    """Run actual SSH negotiation against a fixture. Never execute the command."""
    ssh = pytest.importorskip("paramiko")
    client_socket, server_socket = socket.socketpair()
    server = ssh.Transport(server_socket)
    key = ssh.RSAKey.generate(2048)
    server.add_server_key(key)
    ready = threading.Event()
    errors = []
    events = []
    original = ssh.SSHClient.connect
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(ssh.client, "Agent", lambda: Mock(get_keys=lambda: ()))
    if use_key:
        identity = ssh.RSAKey.generate(2048)
        (tmp_path / ".ssh").mkdir()
        identity.write_private_key_file(str(tmp_path / ".ssh/id_rsa"))
    monkeypatch.setattr(
        ssh.SSHClient,
        "connect",
        lambda client, *args, **kw: original(client, *args, sock=client_socket, **kw),
    )

    class Fixture(ssh.ServerInterface):
        def check_auth_publickey(self, username, key):
            events.append("login")
            return ssh.AUTH_SUCCESSFUL if use_key and key == identity else ssh.AUTH_FAILED

        def check_auth_password(self, username, password):
            events.append("login")
            return (
                ssh.AUTH_SUCCESSFUL
                if (username, password) == ("tester", "fixture")
                else ssh.AUTH_FAILED
            )

        def check_channel_request(self, kind, chanid):
            return ssh.OPEN_SUCCEEDED

        def check_channel_exec_request(self, channel, command):
            self.command = shlex.split(command.decode())
            ready.set()
            return True

    def serve():
        try:
            fixture = Fixture()
            server.start_server(server=fixture)
            channel = server.accept(5)
            assert ready.wait(5)
            assert fixture.command[-3:] == ["diagnose", "standard", "stream"]
            channel.settimeout(5)
            channel.sendall_stderr(fixture.command[4].encode())
            with channel.makefile("rb") as stream:
                assert stream.readline() == b"fixture\n"
                channel.sendall(b"Q2-READY\n")
                assert stream.readline() == b"null\n"
                assert hashlib.sha256(stream.read()).hexdigest() == fixture.command[-4]
            channel.sendall(b"private fixture\n" + REPORT_LINE + b"Q2-DONE\n")
            channel.send_exit_status(0)
            channel.shutdown_write()
        except Exception as error:
            errors.append(error)
            server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:

        def verify(name, algorithm, digest):
            events.append("verify")
            return name == "[q2.invalid]:2022" and digest == installer.fingerprint(key)

        report = installer.run(
            installer.SessionKeys(),
            verify,
            "diagnose",
            "q2.invalid",
            "tester",
            "2022",
            "" if use_key else "fixture",
            "fixture" if use_key else "",
            "standard",
            None,
        )
        assert events == ["verify", "login"]
        assert report == REPORT
    finally:
        server.close()
        client_socket.close()
        thread.join(6)
        assert not errors and not thread.is_alive()


@pytest.fixture(scope="module")
def tk_root():
    import windows_setup as gui

    root = gui.tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="Native Tk window test")
def test_confirmation_buttons_and_long_address(monkeypatch, tk_root):
    import windows_setup as gui

    root = gui.tk.Toplevel(tk_root)
    root.withdraw()

    # Build the actual widgets without mapping a modal window on the developer's desktop.
    def hidden(dialog, parent, title):
        gui.tk.Toplevel.__init__(dialog, parent)
        dialog.withdraw()
        dialog.parent = parent
        dialog.result = None
        body = gui.tk.Frame(dialog)
        dialog.body(body)
        body.pack(padx=5, pady=5)
        dialog.buttonbox()
        dialog.update_idletasks()

    monkeypatch.setattr(gui.simpledialog.Dialog, "__init__", hidden)
    try:
        wizard = gui.Wizard(root)
        address = "u" * 32 + "@" + ".".join(["w" * 62] * 4) + ":65535"
        for lang in (0, 1):
            wizard.lang = lang
            for approve in (False, True):
                dialog = gui.Confirmation(
                    root,
                    wizard.t,
                    "install",
                    address,
                    [
                        (wizard.t("variant"), wizard.t("stop")),
                        (wizard.t("screen_language"), "English"),
                        (wizard.t("delay"), wizard.t("seconds").format(86400)),
                        ("PIN", wizard.t("pin_later")),
                    ],
                    wizard.t("stop_note"),
                    has_pin=approve,
                )
                assert dialog.winfo_reqwidth() <= 560 and dialog.winfo_reqheight() <= 622
                cancel, install = dialog.initial_focus.master.winfo_children()
                assert dialog.initial_focus is cancel
                assert cancel["text"] == wizard.t("cancel")
                assert install["text"] == wizard.t("install")
                assert dialog.bind("<Escape>")
                assert not dialog.boot.get()
                dialog.boot.set(True)
                (install if approve else cancel).invoke()
                assert bool(dialog.result) is approve
                assert dialog.startup is approve
            for choice in (None, True, False):
                dialog = gui.Confirmation(
                    root, wizard.t, "update", address, [], "", boot_choice=choice
                )
                assert dialog.boot.get() == (-1 if choice is None else int(choice))
                assert dialog.boot_button.instate(["alternate"]) == (choice is None)
                dialog.ok()
                assert dialog.startup is choice
            dialog = gui.Confirmation(root, wizard.t, "update", address, [], "")
            dialog.boot_button.invoke()
            assert dialog.boot.get() == 1 and dialog.boot_button.instate(["selected", "!alternate"])
            dialog.boot_button.invoke()
            assert dialog.boot.get() == 0 and dialog.boot_button.instate(
                ["!selected", "!alternate"]
            )
            dialog.ok()
            assert dialog.startup is False
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="Native Tk window test")
def test_windows_dialogs_and_worker(monkeypatch, tmp_path, tk_root):
    import windows_setup as gui

    root = gui.tk.Toplevel(tk_root)
    root.withdraw()
    try:
        wizard = gui.Wizard(root)
        assert wizard.screen == "ru"
        wizard.choose(lang=1)
        assert wizard.screen == "ru" and len(wizard.art) == 1
        wizard.choose(screen="en", lang=0)
        assert len(wizard.art) == 2
        assert all((img.width(), img.height()) == (480, 272) for img in wizard.art.values())
        wizard.fields["host"].set("q2.local")
        wizard.fields["password"].set("example-password")
        wizard.fields["pin"].set("0123")
        wizard.fields["repeat"].set("0123")
        run = Mock(return_value="local mock")
        monkeypatch.setattr(installer, "run", run)
        confirm = Mock()
        confirm.return_value.result = None
        confirm.return_value.startup = False
        monkeypatch.setattr(gui, "Confirmation", confirm)
        for lang in (0, 1):
            for tab in ("connect", "options", "versions", "firmware", "report"):
                wizard.choose(lang=lang, tab=tab, variant="stop", keypad=True)
                root.update_idletasks()
            for action in (
                "remove",
                "settings",
                "language",
                "install",
                "check",
                "update",
                "rollback",
                "prepare",
                "backup",
                "enable_boot",
                "disable_boot",
            ):
                if action == "install":
                    wizard._start(action)
                else:
                    wizard.start(action)
                _, _, operation, address, rows, note = confirm.call_args.args
                assert operation == action and address == "mks@q2.local:22"
                if action in ("install", "language"):
                    assert (wizard.t("screen_language"), "English") in rows
                if action == "install":
                    assert note == wizard.t("stop_note")
                    assert (wizard.t("delay"), wizard.t("seconds").format(60)) in rows
                    assert ("PIN", wizard.t("pin_yes")) in rows
                if action == "settings":
                    assert (wizard.t("delay"), wizard.t("unchanged")) in rows
                assert "0123" not in str(rows) and "example-password" not in str(rows)
                assert wizard.fields["pin"].get() == "0123"
        run.assert_not_called()
        confirm.return_value.result = True
        confirm.return_value.startup = True
        run.side_effect = [FRESH, "local mock"]
        wizard.start("install")
        wizard.start("remove")
        until = time.monotonic() + 3
        while wizard.busy and time.monotonic() < until:
            root.update()
            time.sleep(0.01)
        assert wizard.result == "startup_ok" and wizard.detail == "local mock"
        assert [c.args[2] for c in run.call_args_list] == ["diagnose", "install"]
        assert run.call_args_list[0].args[-1] is None
        assert run.call_args.args[-2] == "stop"
        assert run.call_args.kwargs["screen"] == "en"
        assert run.call_args.kwargs["startup"] is True
        assert not any(wizard.fields[k].get() for k in ("pin", "repeat"))
        assert wizard.fields["password"].get() == "example-password"
        managed = dict(REPORT, files="other", pending="absent", guard="active", startup="enabled")
        wizard.choose(tab="report", last="check", result="check_ok", detail=managed)

        def shortcuts():
            return {
                widget["text"]
                for widget in root.winfo_children()
                if isinstance(widget, gui.tk.Button)
            }

        actions = {wizard.t("backup"), wizard.t("update")}
        assert actions <= shortcuts()
        monkeypatch.setattr(gui.simpledialog, "askstring", Mock(side_effect=AssertionError))
        confirm.return_value.result = None
        wizard.start("update")
        gui.simpledialog.askstring.assert_not_called()
        assert confirm.call_args.kwargs["boot_choice"] is True
        assert not wizard.busy and run.call_count == 2
        wizard.fields["host"].set("other.local")
        assert not wizard.fields["password"].get() and wizard.boot_choice is None
        wizard.draw()
        assert not actions.intersection(shortcuts())
        wizard.choose(result="install_ok", last="install", detail="local mock")
        path = tmp_path / "report.txt"
        dialog = Mock(return_value=str(path))
        monkeypatch.setattr(gui.filedialog, "asksaveasfilename", dialog)
        wizard.save_report()
        dialog.assert_not_called()
        for lang in (0, 1):
            wizard.choose(
                tab="report", lang=lang, last="diagnose", result="diagnose_ok", detail=REPORT
            )
            wizard.save_report()
            assert path.read_text(encoding="utf-8") == diagnostics.render(REPORT, lang) + "\n"
        dialog.return_value = ""
        wizard.save_report()
        run.side_effect = installer.Problem("unconfirmed")
        wizard.worker("diagnose")
        wizard.poll()
        assert wizard.result == "diagnose_unknown" and not wizard.detail
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="Native Tk window test")
def test_install_collision_then_update_reuses_session(monkeypatch, tk_root):
    import windows_setup as gui

    root = gui.tk.Toplevel(tk_root)
    root.withdraw()
    wizard = gui.Wizard(root)

    def action(name):
        wizard.start(name)
        until = time.monotonic() + 3
        while wizard.busy and time.monotonic() < until:
            root.update()
            time.sleep(0.01)
        assert not wizard.busy

    try:
        for key, value in dict(
            host="q2.local", password="test-ssh", sudo="test-sudo", pin="1234", repeat="1234"
        ).items():
            wizard.fields[key].set(value)
        confirm = Mock()
        confirm.return_value.result = True
        confirm.return_value.startup = True
        monkeypatch.setattr(gui, "Confirmation", confirm)
        prompt = Mock(side_effect=AssertionError)
        monkeypatch.setattr(gui.simpledialog, "askstring", prompt)
        run = Mock(
            side_effect=[
                FRESH,
                installer.Problem("exists"),
                installer.ActionResult("update_boot_ok", "verified"),
            ]
        )
        monkeypatch.setattr(installer, "run", run)
        action("install")
        assert wizard.result == "exists" and not wizard.fields["pin"].get()
        wizard.choose(lang=1)
        action("update")
        prompt.assert_not_called()
        assert confirm.call_args.kwargs["boot_choice"] is True
        assert run.call_args.args[6:8] == ("test-ssh", "test-sudo")
        assert run.call_args.args[-1] is None and run.call_args.kwargs["startup"] is True
        assert wizard.result == "update_boot_ok" and wizard.detail == "verified"
        for key, value in (("user", "owner"), ("port", "2222"), ("host", "other.local")):
            wizard.fields["password"].set("example")
            wizard.fields["sudo"].set("example")
            wizard.fields[key].set(value)
            assert not wizard.fields["password"].get() and not wizard.fields["sudo"].get()
        for result in ("auth", "changed", "sudo_error"):
            wizard.fields["password"].set("example")
            wizard.fields["sudo"].set("example")
            wizard.messages.put((result, ""))
            wizard.poll()
            assert not wizard.fields["sudo"].get()
            assert bool(wizard.fields["password"].get()) == (result == "sudo_error")
        wizard.close()
        assert not wizard.fields["password"].get()
    finally:
        if root.winfo_exists():
            root.destroy()


@pytest.mark.parametrize(
    "args", [["lang=ja"], ["screen=de"], ["screen=en", "screen=ru"], ["stream"], ["pin=1234"]]
)
def test_bad_language_options_rejected(args):
    with pytest.raises(ValueError):
        on_q2.options(args)


def test_screen_transport_is_independent_of_pin(channel):
    assert on_q2.options(["screen=en", "lang=ru"]) == {"screen": "en", "lang": "ru"}
    with pytest.raises(installer.Problem):
        installer.exchange(channel, "settings", "stop", installer.config.DEFAULT, "", screen="en")
    with pytest.raises(installer.Problem):
        installer.exchange(channel, "language", "stop", None, "")
    channel.exec_command.assert_not_called()
    channel.recv.side_effect = [b"Q2-READY\n", b"Q2-DONE\n", b""]
    installer.exchange(channel, "install", "stop", installer.config.DEFAULT, "", screen="en")
    command = shlex.split(channel.exec_command.call_args.args[0])
    assert command[-4:] == ["install", "stop", "stream", "screen=en"]
    assert (
        json.loads(channel.sendall.call_args.args[0].split(b"\n", 1)[0]) == installer.config.DEFAULT
    )


@pytest.mark.parametrize("route", ["stock", "panel"])
def test_wizard_only_accepts_complete_ordered_session(channel, route):
    guide = installer.Guide(Mock(side_effect=["targets", "keys", route]))
    channel.recv.side_effect = [
        b"Q2-READY\n",
        b"Q2-GUI",
        b"DE targets 1.2-3 69 auto\n",
        b"Q2-GUIDE keys 1.2-3 69 auto\n",
        b"Q2-GUIDE save 1.2-3 69 auto\n",
        f"Q2-QUALIFIED {route} auto\nQ2-DONE\n".encode(),
        b"",
    ]
    reply = installer.exchange(channel, "hardware", "standard", None, "", guide=guide)
    assert reply.status == "qualified_auto_ok"
    upload, *answers = [a.args[0] for a in channel.sendall.call_args_list]
    size, payload = upload.split(b"\n", 1)
    assert int(size) == len(payload) < 512 * 1024
    assert "desktop/qualification.py" in json.loads(payload)
    assert answers == [b"targets\n", b"keys\n", (route + "\n").encode()]
    channel.shutdown_write.assert_called_once()
    assert guide.ask.call_count == 3


@pytest.mark.parametrize(
    "bad",
    [
        b"Q2-GUIDE save 1.2 69 auto\n",
        b"Q2-GUIDE keys 1.2 71 auto\n",
        b"Q2-GUIDE keys 1.3 69 auto\n",
        b"Q2-GUIDE keys 1.2 69 off\n",
        b"Q2-GUIDE keys 1.2 69 auto extra\n",
        b"Q2-QUALIFIED panel auto\nQ2-DONE\n",
    ],
)
def test_guide_rejects_skipped_or_changed_steps(channel, bad):
    guide = installer.Guide(Mock(return_value="targets"))
    channel.recv.side_effect = [b"Q2-READY\n", b"Q2-GUIDE targets 1.2 69 auto\n", bad, b""]
    with pytest.raises(installer.Problem, match="unconfirmed"):
        installer.exchange(channel, "hardware", "stop", None, "", guide=guide)
    guide.ask.assert_called_once()


def test_guide_cancel_before_save(channel):
    channel.recv.side_effect = [
        b"Q2-READY\n",
        *(f"Q2-GUIDE {stage} 1.2 72 off\n".encode() for stage in ("targets", "keys", "save")),
    ]
    with pytest.raises(installer.Problem, match="cancelled"):
        installer.exchange(
            channel,
            "hardware",
            "stop",
            None,
            "",
            guide=installer.Guide(Mock(side_effect=["targets", "keys", None])),
        )
    assert channel.sendall.call_count == 3
    assert channel.sendall.call_args.args == (b"keys\n",)


@pytest.mark.skipif(sys.platform != "win32", reason="Native Tk window test")
def test_hardware_guide_requires_deliberate_choice(monkeypatch, tk_root):
    import windows_setup as gui

    def hidden(dialog, parent, title):
        gui.tk.Toplevel.__init__(dialog, parent)
        dialog.withdraw()
        dialog.parent = parent
        dialog.result = None
        body = gui.tk.Frame(dialog)
        dialog.body(body)
        body.pack(padx=5, pady=5)
        dialog.buttonbox()
        dialog.update_idletasks()

    monkeypatch.setattr(gui.simpledialog.Dialog, "__init__", hidden)
    root = gui.tk.Toplevel(tk_root)
    root.withdraw()
    try:
        wizard = gui.Wizard(root)
        wizard.fields["host"].set("q2.local")
        for lang in (0, 1):
            wizard.choose(lang=lang, tab="options")
            root.update_idletasks()
            labels = [w for w in root.winfo_children() if isinstance(w, gui.tk.Label)]
            for label in labels:
                if label["text"] in (wizard.t("pin_note"), wizard.t("delay_note")):
                    y = int(label.place_info()["y"])
                    assert y + label.winfo_reqheight() <= (267 if y == 222 else 373)
            for stage in ("targets", "keys", "save"):
                dialog = gui.HardwareStep(
                    root, wizard.t, "mks@q2.local:22", stage, "01.01.02.01-1", "69", "auto"
                )
                assert dialog.winfo_reqwidth() <= 560 and dialog.winfo_reqheight() <= 622
                assert dialog.initial_focus["text"] == wizard.t("cancel")
                assert dialog.approve["state"] == "disabled" and not dialog.validate()
                assert not dialog.mode.get()
                dialog.checked.set(True)
                if stage == "save":
                    assert not dialog.validate()
                    dialog.mode.set("panel")
                assert dialog.validate()
                dialog.approve.invoke()
                assert dialog.result == ("panel" if stage == "save" else stage)
            wizard.report_target = ("q2.local", "mks", "22")
            for key, step in (
                ("install_ok", "set_pin"),
                ("update_boot_ok", "hardware"),
                ("update_ok", "set_pin"),
                ("current", None),
                ("current", "hardware"),
            ):
                wizard.choose(tab="report", last="update")
                wizard.messages.put(installer.ActionResult(key, "summary", step))
                wizard.poll()
                buttons = {
                    w["text"]: w for w in root.winfo_children() if isinstance(w, gui.tk.Button)
                }
                for name in ("hardware", "set_pin"):
                    assert (wizard.t(name) in buttons) == (step == name)
                if step == "set_pin":
                    buttons[wizard.t(step)].invoke()
                    assert wizard.tab == "options"
            wizard.choose(tab="report", last="settings")
            wizard.fields["pin"].set("1234")
            wizard.fields["timeout"].set("300")
            wizard.messages.put(("cold_ready", ""))
            wizard.poll()
            assert wizard.fields["pin"].get() and wizard.fields["timeout"].get()
            wizard.messages.put(("settings_ok", ""))
            wizard.poll()
            assert not wizard.fields["pin"].get() and not wizard.fields["timeout"].get()
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows wizard")
def test_install_detects_existing_pin_before_reading_form(monkeypatch, tk_root):
    import windows_setup as gui

    root = gui.tk.Toplevel(tk_root)
    root.withdraw()
    wizard = gui.Wizard(root)
    wizard.fields["host"].set("q2.local")
    wizard.fields["password"].set("session-password")
    confirm = Mock()
    confirm.return_value.result = True
    confirm.return_value.startup = False
    monkeypatch.setattr(gui, "Confirmation", confirm)
    monkeypatch.setattr(gui.messagebox, "showwarning", Mock(side_effect=AssertionError))
    run = Mock()
    monkeypatch.setattr(installer, "run", run)

    def wait():
        until = time.monotonic() + 3
        while wizard.busy and time.monotonic() < until:
            root.update()
            time.sleep(0.01)
        assert not wizard.busy

    def detect(report):
        run.reset_mock()
        confirm.reset_mock()
        run.side_effect = [report]
        wizard.start("install")
        wait()
        confirm.assert_not_called()
        run.assert_called_once()
        assert run.call_args.args[2] == "diagnose" and run.call_args.args[-1] is None
        assert run.call_args.kwargs["startup"] is False
        return {
            w["text"]: w
            for w in root.winfo_children()
            if isinstance(w, gui.tk.Button) and int(w.place_info().get("y", 0)) >= 400
        }

    try:
        current = dict(
            REPORT,
            files="same",
            pin="configured",
            settings="valid",
            guard="inactive",
            startup="disabled",
            pending="absent",
            profile="unverified",
            client="active",
            klipper="active",
            moonraker="active",
            language="ru",
            backup="absent",
            arch="aarch64",
            display="found",
            touch="found",
            python="3.9.4",
            kernel="5.10.160",
        )
        actions = detect(current)
        assert wizard.t("hardware") in actions and wizard.t("install") not in actions
        assert any(
            isinstance(w, gui.tk.Label) and w["text"] == wizard.t("saved_pin")
            for w in root.winfo_children()
        )
        run.side_effect = ["verified"]
        actions[wizard.t("enable_boot")].invoke()
        wait()
        assert wizard.result == "enable_boot_ok"
        assert run.call_args.args[2] == "enable_boot" and run.call_args.args[-1] is None
        assert run.call_args.args[6] == "session-password"
        wizard.choose(lang=1)
        assert wizard.t("enable_boot") not in detect(dict(current, startup="enabled"))
        wizard.from_copy = True
        actions = detect(dict(current, files="other"))
        assert wizard.t("update") in actions
        wizard.fields["pin"].set("12")
        actions = detect(dict(current, files="other"))
        run.side_effect = [installer.ActionResult("update_boot_ok", "verified")]
        actions[wizard.t("update")].invoke()
        wait()
        assert run.call_args.args[2] == "update" and run.call_args.args[-1] is None
        assert wizard.result == "update_boot_ok"
        actions = detect(dict(current, pin="unset"))
        assert wizard.t("enable_boot") not in actions and wizard.t("hardware") not in actions
        actions[wizard.t("set_pin")].invoke()
        assert wizard.tab == "options"
        for state in (
            dict(current, settings="unsafe", pin="unknown"),
            dict(current, pending="valid"),
            dict(FRESH, guard="active"),
            dict(FRESH, pin="configured"),
            dict(REPORT),
            installer.Problem("auth"),
        ):
            actions = detect(state)
            assert wizard.t("set_pin") not in actions and wizard.t("enable_boot") not in actions
    finally:
        root.destroy()
