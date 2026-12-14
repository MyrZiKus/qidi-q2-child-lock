"""Portable launcher, package boundaries and inert deployment."""

import hashlib
import importlib.util
import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "desktop" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


setup = load("setup_q2")
target = load("on_q2")


@pytest.mark.parametrize(
    "host",
    [
        "--help",
        "host:22",
        "foo bar",
        "host;echo hi",
        "name@host",
        "-oProxyCommand=x",
        "user/path",
        "..",
        "a\nb",
    ],
)
def test_invalid_destination(host):
    with pytest.raises(ValueError):
        setup.destination(host, "mks", 22)


def test_preview_does_not_use_ssh(monkeypatch):
    call = Mock(return_value=0)
    monkeypatch.setattr(setup.subprocess, "call", call)
    monkeypatch.setattr(setup, "deploy", Mock(side_effect=AssertionError))
    assert setup.main(["preview", "--with-stop"]) == 0
    call.assert_called_once_with([sys.executable, str(ROOT / "demo/preview.pyw"), "--with-stop"])


@pytest.mark.parametrize(
    "language,heading", [("ru", "Язык экрана Q2"), ("en", "Q2 screen language")]
)
def test_localized_help(language, heading, capsys):
    with pytest.raises(SystemExit) as result:
        setup.main(["--help", "--language", language])
    assert result.value.code == 0
    output = capsys.readouterr().out
    assert heading in output
    assert "--screen-language" in output and "--language" in output
    assert all(setup.text(language, action) in output for action in setup.ACTIONS)


def test_interactive_menu_keeps_languages_separate(monkeypatch, capsys):
    call = Mock(return_value=0)
    monkeypatch.setattr(setup.subprocess, "call", call)
    monkeypatch.setattr(setup, "deploy", Mock(side_effect=AssertionError))
    answers = iter(["ru", "1", "en", "д"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert setup.main(["--cli"]) == 0
    output = capsys.readouterr().out
    assert "Offline preview" in output and "Предпросмотр" in output
    call.assert_called_once_with(
        [
            sys.executable,
            str(ROOT / "demo/preview.pyw"),
            "--with-stop",
            "--language",
            "ru",
            "--screen-language",
            "en",
        ]
    )


def test_interactive_language_confirmation(monkeypatch, capsys):
    deploy = Mock()
    monkeypatch.setattr(setup, "deploy", deploy)
    for phrase in ("INSTALL", "LANGUAGE"):
        answers = iter(["8", "en", "q2.local", "", phrase])
        monkeypatch.setattr("builtins.input", lambda _: next(answers))
        result = setup.main(["--language", "ru"])
        output = capsys.readouterr().out
        assert "Язык экрана Q2 EN" in output and "автозапуск выключен" in output
        if phrase == "INSTALL":
            assert result == 2
            deploy.assert_not_called()
        else:
            assert result == 0
            deploy.assert_called_once_with(
                "q2.local", "mks", 22, "language", False, screen_language="en", language="ru"
            )


@pytest.mark.parametrize(
    "args",
    [
        ["language"],
        ["language", "--screen-language", "ru", "--with-stop"],
        ["install", "--screen-language", "fr"],
        ["diagnose", "--screen-language", "ru"],
        ["rollback", "--screen-language", "en"],
        ["update", "--language", "xx"],
    ],
)
def test_invalid_language_arguments_stay_offline(args, monkeypatch):
    monkeypatch.setattr(setup, "deploy", Mock(side_effect=AssertionError))
    with pytest.raises(SystemExit) as result:
        setup.main(args)
    assert result.value.code == 2


@pytest.mark.parametrize(
    "action,options",
    [
        ("install", {"screen_language": "en; true"}),
        ("install", {"screen_language": ""}),
        ("language", {}),
        ("language", {"screen_language": "ru lang=en"}),
        ("diagnose", {"screen_language": "ru"}),
        ("remove", {"language": "en\n"}),
    ],
)
def test_deploy_rejects_bad_language_before_ssh(action, options, monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", Mock(side_effect=AssertionError))
    with pytest.raises(ValueError):
        setup.deploy("q2.local", "mks", 22, action, **options)


@pytest.mark.parametrize(
    "arguments, expected",
    [
        (["diagnose"], ["diagnose", "standard"]),
        (["diagnose", "--language", "ru"], ["diagnose", "standard", "lang=ru"]),
        (
            ["install", "--language", "ru", "--screen-language", "en", "--with-stop"],
            ["install", "stop", "screen=en", "lang=ru"],
        ),
        (["language", "--screen-language", "ru"], ["language", "standard", "screen=ru"]),
    ],
)
def test_remote_language_protocol(monkeypatch, arguments, expected):
    calls = Mock()
    monkeypatch.setattr(setup.subprocess, "run", calls)
    monkeypatch.setattr(setup.shutil, "which", lambda _: "ssh")
    monkeypatch.setattr("builtins.input", lambda _: arguments[0].upper())
    assert setup.main([*arguments, "--host", "q2.local"]) == 0
    upload, execute = calls.call_args_list
    command = shlex.split(execute.args[0][-1])
    assert command[command.index("-c") + 3 :] == [*expected, "<", upload.args[0][-1].split()[-1]]


def test_cancel_before_connect(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "no")
    monkeypatch.setattr(setup, "deploy", Mock(side_effect=AssertionError))
    assert setup.main(["install", "--host", "q2.local"]) == 2


@pytest.mark.parametrize("variant", [False, True])
def test_ssh_package_and_integrity(monkeypatch, tmp_path, variant):
    calls = Mock()
    monkeypatch.setattr(setup.subprocess, "run", calls)
    monkeypatch.setattr(setup.shutil, "which", lambda _: "ssh")
    setup.deploy("q2.local", "mks", 22, "install", variant)
    upload, execute = calls.call_args_list
    for call in (upload, execute):
        assert "StrictHostKeyChecking=yes" in call.args[0]
        assert "mks@q2.local" == call.args[0][-2]
        assert call.kwargs["check"]
    blob = upload.kwargs["input"]
    assert len(blob) < 512 * 1024
    assert "src/qidi_child_lock/art.py" in json.loads(blob)
    command = shlex.split(execute.args[0][-1])
    i = command.index("-c")
    assert command[i + 1] == (ROOT / "desktop/on_q2.py").read_text(encoding="utf-8")
    sha = command[i + 2]
    assert command[i + 3 : i + 5] == ["install", "stop" if variant else "standard"]
    assert command[-1] == upload.args[0][-1].split()[-1]
    assert sha == hashlib.sha256(blob).hexdigest()
    with pytest.raises(ValueError):
        target.unpack(blob + b" ", sha, tmp_path)
    target.unpack(blob, sha, tmp_path.resolve())
    assert set(json.loads(blob)) == set(setup.FILES)
    assert not any(
        name.startswith(("local/", ".", "tests/")) or name.endswith("/config.json")
        for name in setup.FILES
    )
    for name in setup.FILES:
        assert (tmp_path / name).read_bytes() == (ROOT / name).read_bytes().replace(b"\r\n", b"\n")


def test_no_traversal(tmp_path):
    blob = b'{"../outside":"test"}'
    with pytest.raises(ValueError):
        target.unpack(blob, hashlib.sha256(blob).hexdigest(), tmp_path.resolve())


@pytest.mark.parametrize("with_stop", [False, True])
def test_target_selects_preset_and_verifies_inactive(tmp_path, monkeypatch, with_stop):
    root = tmp_path / "package"
    root.mkdir()
    payload = setup.bundle()
    target.unpack(payload, hashlib.sha256(payload).hexdigest(), root.resolve())
    prefix = tmp_path / "printer"
    installed = prefix / "opt/qidi-child-lock/qidi_child_lock"
    shutil.copytree(root / "src/qidi_child_lock", installed)
    for src, dst in [
        ("scripts/qidi-child-lock", "usr/local/bin/qidi-child-lock"),
        ("service/qidi-child-lock.service", "etc/systemd/system/qidi-child-lock.service"),
        ("config/profile.stop.example.json", "etc/qidi-child-lock/profile.json"),
    ]:
        (prefix / dst).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / src, prefix / dst)

    def path(name):
        return prefix / name.lstrip("/")

    monkeypatch.setattr(target, "Path", path)
    monkeypatch.setattr(target.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(target, "check_idle", Mock())
    command = Mock()
    monkeypatch.setattr(target.subprocess, "run", command)
    monkeypatch.setattr(
        target.subprocess,
        "check_output",
        Mock(side_effect=["install ok installed", "inactive", "disabled"]),
    )
    target.execute("install", "stop" if with_stop else "standard", root)
    command.assert_called_once_with(
        ["/bin/sh", "scripts/install.sh", "--install-with-stop" if with_stop else "--install"],
        cwd=root,
        check=True,
    )
    target.check_idle.assert_called_once_with(allow_ready=True)


def test_guard_failure_prevents_install(tmp_path, monkeypatch):
    monkeypatch.setattr(target.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(target, "check_idle", Mock(side_effect=ValueError))
    monkeypatch.setattr(
        target.subprocess, "check_output", Mock(return_value="install ok installed")
    )
    command = Mock()
    monkeypatch.setattr(target.subprocess, "run", command)
    with pytest.raises(ValueError):
        target.execute("install", "stop", tmp_path)
    command.assert_not_called()


@pytest.mark.parametrize("idle", ["Idle", "Ready"])
@pytest.mark.parametrize("state", ["printing", "paused", "error", "standby"])
def test_target_read_only_guard(monkeypatch, state, idle):
    heaters = ["extruder", "heater_bed", "heater_generic chamber"]
    s = {
        "webhooks": {"state": "ready"},
        "print_stats": {"state": state},
        "pause_resume": {"is_paused": False},
        "virtual_sdcard": {"is_active": False},
        "heaters": {"available_heaters": heaters},
        "idle_timeout": {"state": idle},
        **{k: dict(temperature=25, target=0, power=0) for k in heaters},
    }
    reply = Mock(status=200)
    reply.read.side_effect = lambda n: json.dumps({"result": {"eventtime": 1, "status": s}})
    conn = Mock()
    conn.getresponse.return_value = reply
    monkeypatch.setattr(target.http.client, "HTTPConnection", lambda *a, **kw: conn)
    monkeypatch.setattr(target.time, "monotonic", lambda: 1.1)

    def check():
        target.check_idle(allow_ready=idle == "Ready")

    if idle == "Ready":
        with pytest.raises(ValueError):
            target.check_idle()
    if state == "standby":
        check()
        for obj, field, value in (
            ("extruder", "temperature", True),
            ("extruder", "target", False),
            ("extruder", "power", False),
            ("extruder", "temperature", 40),
            ("heater_bed", "power", 0.1),
            ("heater_generic chamber", "target", 30),
            ("pause_resume", "is_paused", True),
            ("virtual_sdcard", "is_active", True),
            ("webhooks", "state", "shutdown"),
            ("idle_timeout", "state", "Printing"),
            ("idle_timeout", "state", "unknown"),
        ):
            previous = s[obj][field]
            s[obj][field] = value
            with pytest.raises(ValueError):
                check()
            s[obj][field] = previous
        monkeypatch.setattr(target.time, "monotonic", lambda: 3.1)
    with pytest.raises(ValueError):
        check()
    assert all(call.args[0] == "GET" for call in conn.request.call_args_list)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux mock install")
@pytest.mark.parametrize("variant", ["--install", "--install-with-stop"])
def test_inactive_install_remove(tmp_path, variant):
    # All system destinations and privileged commands are replaced with fixtures.
    import os

    root = tmp_path.resolve()
    for folder in ("opt", "etc/systemd/system", "usr/local/bin", "bin", "scripts"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for name in ("config", "src", "service"):
        shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
    for source in (ROOT / "scripts").iterdir():
        data = source.read_text()
        for path in (
            "/opt/qidi-child-lock",
            "/etc/qidi-child-lock",
            "/usr/local/bin/qidi-child-lock",
            "/etc/systemd/system/qidi-child-lock.service",
        ):
            data = data.replace(path, str(root) + path)
        data = data.replace("/usr/bin/python3 -IB", "mock-preflight -IB")
        (root / "scripts" / source.name).write_text(data)
    for name, body in [
        ("id", "echo 0"),
        ("mock-preflight", "exit 0"),
        ("systemctl", 'echo "$@" >> "$TRACE"\n[ "$1" != cat ]'),
    ]:
        script = root / "bin" / name
        script.write_text("#!/bin/sh\n" + body + "\n")
        script.chmod(0o755)
    trace = root / "trace"
    env = dict(os.environ, PATH=str(root / "bin") + ":/usr/bin:/bin", TRACE=str(trace))
    cmd = ["sh", "scripts/install.sh", variant]
    subprocess.run(cmd, check=True, env=env, cwd=root)
    assert (root / "opt/qidi-child-lock/.managed").read_text().splitlines() == setup.MODULES
    assert subprocess.run(cmd, env=env, cwd=root).returncode != 0
    subprocess.run(["sh", "scripts/install.sh", "--check-update"], check=True, env=env, cwd=root)
    assert "start" not in trace.read_text() and "enable" not in trace.read_text()
    assert (root / "opt/qidi-child-lock/qidi_child_lock/stop.py").is_file()
    profile = root / "etc/qidi-child-lock/profile.json"
    assert profile.exists() == (variant == "--install-with-stop")
    if profile.exists():
        p = json.loads(profile.read_text())
        assert p["stop_button"] and not any(v for k, v in p.items() if k.endswith("_verified"))
    language = profile.with_name("language.json")
    language.write_text('{"language":"en"}')
    for name in (".previous.json", ".pending.json"):
        (root / "opt/qidi-child-lock" / name).write_text("test")
    marker = root / "opt/qidi-child-lock/.managed"
    if variant == "--install":
        # Original installations predate the language module and manifest.
        (root / "opt/qidi-child-lock/qidi_child_lock/language.py").unlink()
        marker.write_text("")
    else:
        marker.write_text(marker.read_text().rstrip() + "\nnew_module\n")
        (root / "opt/qidi-child-lock/qidi_child_lock/new_module.py").write_text("# managed")
    subprocess.run(["sh", "scripts/uninstall.sh"], check=True, env=env, cwd=root)
    assert not language.exists()
    assert not (root / "opt/qidi-child-lock").exists() and not profile.parent.exists()
    (root / "src/qidi_child_lock/stop.py").unlink()
    assert subprocess.run(cmd, env=env, cwd=root).returncode != 0
    assert not (root / "opt/qidi-child-lock").exists() and not profile.parent.exists()
