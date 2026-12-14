"""No network or real printer devices. Use the same managed tree as rollback tests."""

import json
import shutil
import subprocess
from unittest.mock import Mock

import diagnostics as d
import maintenance as m
import on_q2
import pytest
from test_maintenance import printer as printer

from qidi_child_lock import config


def test_complete_report_schema_and_translations():
    assert d.FIELDS.keys() == d.OPTIONS.keys() | d.VERSIONS.keys()
    for codes in d.OPTIONS.values():
        for code in codes:
            assert len(d.VALUES[code]) == 2 and all(d.VALUES[code])
    report = dict.fromkeys(d.FIELDS, "unknown")
    assert d.parse(d.PREFIX + json.dumps(report)) == report
    for lang in (0, 1):
        assert len(list(d.rows(report, lang))) == len(report)
        assert d.GUIDANCE["unknown"][lang] in d.render(report, lang)


@pytest.mark.parametrize(
    "changes",
    [
        {"password": "super secret"},
        {"kernel": "5.10.1-privatehost"},
        {"firmware": "192.168.10.20"},
        {"firmware": "192.168.10.20-1"},
        {"expected": "1" * 65},
        {"expected": "01.01.02.01\nprivate"},
        {"expected": "10.12.13.14"},
        {"guard": "active\nname.gcode"},
        {"profile": ["matched"]},
        {"backup": "0412"},
        {"guard": "enabled"},
        {"settings": "valid 1234"},
        {"pin": "0427"},
        {"pin": True},
        {"python": "3.9.4.1"},
    ],
)
def test_untrusted_fields_rejected(changes):
    report = dict.fromkeys(d.FIELDS, "unknown")
    report.update(changes)
    with pytest.raises(ValueError):
        d.parse(d.PREFIX + json.dumps(report))


@pytest.mark.parametrize(
    "text",
    ["", "Q2-REPORT {}", "Q2-REPORT []", "Q2-REPORT {}\nQ2-REPORT {}", "Q2-REPORT " + "x" * 2100],
)
def test_malformed_report(text):
    with pytest.raises(ValueError):
        d.parse(text)


@pytest.fixture
def device(printer, monkeypatch):
    # The printer fixture skips on systems without Linux input support.
    import inspection as i

    sysroot = printer / "sys"
    touch = sysroot / "input/event3/device"
    touch.mkdir(parents=True)
    (touch / "name").write_text("Goodix Touch 192.168.1.12")
    fb = sysroot / "graphics/fb0"
    fb.mkdir(parents=True)
    for name, value in [
        ("name", "rockchipdrmfb"),
        ("virtual_size", "480,272"),
        ("bits_per_pixel", "32"),
    ]:
        (fb / name).write_text(value)
    monkeypatch.setattr(i, "SYS", sysroot)
    monkeypatch.setattr(i.platform, "release", lambda: "5.10.160-workshop")
    monkeypatch.setattr(on_q2, "check_idle", Mock(side_effect=AssertionError))
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=AssertionError))

    def metadata(args, **kw):
        assert kw["timeout"] == 3
        if args[0] == "dpkg-query":
            return "install ok installed 01.01.02.01"
        assert args[0:2] == ("systemctl", "show")
        return "LoadState=loaded\nActiveState=active\nUnitFileState=enabled\nPrivate=192.168.1.12"

    monkeypatch.setattr(subprocess, "check_output", Mock(side_effect=metadata))
    return printer


def test_read_only_report_describes_firmware_mismatch(device, capsys):
    saved = config.read(config.CONFIG)
    p = config.read(config.PROFILE)
    p["firmware"] = "01.01.01.02"
    config.PROFILE.write_text(json.dumps(p))

    def tree():
        return {f: f.read_bytes() for f in device.parent.rglob("*") if f.is_file()}

    before = tree()
    on_q2.execute("diagnose", "standard", device, stream=True)
    raw = capsys.readouterr().out
    report = d.parse(raw)
    assert report["files"] == "other" and report["settings"] == "valid"
    assert report["pin"] == "configured"
    assert report["startup"] == "enabled" and report["guard"] == "active"
    assert report["display"] == report["touch"] == "found"
    assert report["firmware"] == "01.01.02.01" and report["expected"] == "01.01.01.02"
    assert d.guidance(report) == "mismatch"
    assert report["kernel"] == "5.10.160"
    on_q2.execute("diagnose", "standard", device)
    cli = capsys.readouterr().out
    assert cli == d.render(report, 1) + "\n"
    for secret in ("workshop", "192.168.1.12", "0427", saved["salt"], saved["digest"], str(device)):
        assert secret not in raw + cli + d.render(report, 0)
    assert tree() == before
    on_q2.check_idle.assert_not_called()
    subprocess.run.assert_not_called()


def test_pin_presence_requires_a_valid_verifier(device):
    import inspection as i

    config.write(config.DEFAULT)
    report = i.collect(device)
    assert report["settings"] == "valid" and report["pin"] == "unset"
    config.CONFIG.write_text('{"digest":"invalid"}')
    assert i.collect(device)["pin"] == "unknown"
    config.CONFIG.unlink()
    assert i.collect(device)["pin"] == "unset"


def test_matched_profile_is_not_a_lock_assertion(device):
    import inspection as i

    p = config.read(config.PROFILE)
    p["firmware"] = "01.01.02.01"
    config.PROFILE.write_text(json.dumps(p))
    for name, (path, _) in m.layout(device).items():
        path.write_bytes((device / name).read_bytes())
    report = i.collect(device)
    assert report["profile"] == "matched" and report["files"] == "same"
    assert d.guidance(report) == "info"
    config.PROFILE.write_text("{}")
    assert i.collect(device)["profile"] == "unsafe"
    config.PROFILE.write_bytes((device / "config/profile.example.json").read_bytes())
    assert i.collect(device)["profile"] == "unverified"


def test_invalid_or_pending_backup(device):
    import inspection as i

    data = m.snapshot(
        dict(
            action="update",
            marker=m.read_file(m.APP / ".managed", private=True),
            target=m.package_marker(device),
            files=m.installed(m.layout(device)),
            profile=None,
            settings=None,
        )
    )
    m.atomic_write(m.APP / ".previous.json", data, 0o600)
    assert i.collect(device)["backup"] == "valid"
    m.atomic_write(m.APP / ".pending.json", "bad data", 0o600)
    report = i.collect(device)
    assert report["pending"] == "unsafe" and d.guidance(report) == "damaged"
    m.atomic_write(m.APP / ".pending.json", data, 0o600)
    assert i.collect(device)["pending"] == "valid"
    assert d.guidance(i.collect(device)) == "pending"
    (m.MODULES / "config.py").unlink()
    partial = i.collect(device)
    assert partial["files"] == "partial" and partial["backup"] == "valid"
    assert d.guidance(partial) != "pending"
    (m.APP / ".previous.json").chmod(0o644)
    assert i.collect(device)["backup"] == "unsafe"


def test_changed_package_is_not_an_incomplete_installation(device):
    import inspection as i

    (device / m.PREFIX / "art.py").unlink()
    (device / m.PREFIX / "replacement.py").write_text("# replacement")
    assert i.collect(device)["files"] == "other"


def test_partial_and_absent_installations(device):
    import inspection as i

    m.UNIT.unlink()
    assert i.collect(device)["files"] == "partial"
    m.CLI.unlink()
    shutil.rmtree(m.APP)
    shutil.rmtree(config.ROOT)
    report = i.collect(device)
    assert report["files"] == "absent"
    assert d.guidance(report) == "inspect"  # stale service still listed
    report.update(guard="absent", startup="absent")
    assert d.guidance(report) == "absent"


def test_unavailable_metadata_does_not_hide_other_checks(device):
    import inspection as i

    subprocess.check_output.side_effect = subprocess.TimeoutExpired("show", 3)
    config.CONFIG.unlink()
    config.CONFIG.symlink_to(config.PROFILE)
    report = i.collect(device)
    assert report["settings"] == "unsafe"
    assert report["guard"] == report["firmware"] == report["profile"] == "unknown"
    assert report["touch"] == "found" and report["files"] == "other"


@pytest.mark.parametrize("first,second", [("diagnose", "update"), ("update", "diagnose")])
def test_first_operation_after_boot_holds_lock(tmp_path, monkeypatch, first, second):
    pytest.importorskip("fcntl")
    lock_path = tmp_path / "setup.lock"

    def run(action):
        on_q2.execute_locked(action, "standard", tmp_path, None, stream=False, lock_path=lock_path)

    def during(*args, **kwargs):
        assert lock_path.is_file()
        with pytest.raises(ValueError, match="Setup already running"):
            run(second)

    execute = Mock(side_effect=during)
    monkeypatch.setattr(on_q2, "execute", execute)
    run(first)
    execute.assert_called_once()
    execute.side_effect = None
    run(second)
    assert execute.call_count == 2


@pytest.mark.parametrize(
    "raw",
    [
        "{}",
        "null",
        '{"language":"zh"}',
        '{"language":false}',
        "not JSON",
        '{"language":"en","extra":1}',
    ],
)
def test_unknown_language_falls_back_without_leaking_input(device, raw, capsys):
    from qidi_child_lock import language

    profile = config.read(config.PROFILE)
    profile["firmware"] = "01.01.02.01"
    config.PROFILE.write_text(json.dumps(profile))
    m.atomic_write(language.path(), raw, 0o600)
    assert language.current() == "ru"
    on_q2.execute("diagnose", "standard", device, lang="ru")
    text = capsys.readouterr().out
    assert "Язык экрана Q2" in text and d.VALUES["fallback"][0] in text
    assert raw not in text
    on_q2.execute("diagnose", "standard", device, stream=True)
    report = d.parse(capsys.readouterr().out)
    assert report["language"] == "fallback"
    assert d.guidance(report) == "language"
    for lang in (0, 1):
        assert d.render(report, lang).endswith(d.GUIDANCE["language"][lang])
    assert d.guidance(dict(report, pending="valid")) == "pending"
    assert d.guidance(dict(report, profile="mismatch")) == "mismatch"
    assert d.guidance(dict(report, settings="unsafe")) == "inspect"
    assert language.path().read_text() == raw
