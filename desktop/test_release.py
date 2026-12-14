"""Offline tests of the source-to-Windows release handoff."""

import hashlib
import re
from zipfile import ZipFile

import installer
import package
import pytest
import release
import setup_q2


def test_only_a_matching_tag_push_gets_the_release_name():
    tag = "v" + release.VERSION
    name = "QidiChildLock-" + release.VERSION
    sha = "0123456789abcdef" * 2 + "01234567"
    assert release.artifact_name("push", "tag", tag, sha) == name
    for kind, ref, label in [
        ("branch", "main", "main"),
        ("branch", "codex/new-build", "codex-new-build"),
        ("branch", "тест", "ref"),
        ("tag", tag, tag),
    ]:
        result = release.artifact_name("workflow_dispatch", kind, ref, sha)
        assert result == f"{name}-test-{label}-{sha[:12]}"
    for event, kind, ref, commit in [
        ("push", "tag", "v0.0.0-invalid", sha),
        ("push", "branch", "main", sha),
        ("workflow_dispatch", "branch", "main", "broken"),
        ("pull_request", "branch", "main", sha),
    ]:
        with pytest.raises(ValueError):
            release.artifact_name(event, kind, ref, commit)


def test_build_lock_pins_each_windows_wheel():
    lock = setup_q2.ROOT / "desktop/requirements-build.txt"
    names = set()
    for line in lock.read_text(encoding="ascii").splitlines():
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([a-z0-9-]+)==[\w.]+ --hash=sha256:[a-f0-9]{64}", line)
        assert match and match[1] not in names
        names.add(match[1])
    assert {"paramiko", "cryptography", "pyinstaller", "pytest"} <= names


def test_single_version(capsys):
    version = setup_q2.read_version(setup_q2.ROOT)
    assert installer.VERSION == version
    assert package.NAME == f"qidi-q2-child-lock-{version}"
    assert release.ZIP == f"qidi-q2-child-lock-{version}.zip"
    assert release.EXE == f"QidiChildLock-{version}-Windows.exe"
    with pytest.raises(SystemExit) as result:
        setup_q2.main(["--version"])
    assert result.value.code == 0
    assert capsys.readouterr().out.strip() == f"QIDI Q2 Child Lock {version}"
    release.check_ref("branch", "main")
    release.check_ref("tag", "v" + version)
    for tag in (version, "v" + version + "-extra", "v0.0.0-invalid"):
        with pytest.raises(ValueError, match="Expected tag"):
            release.check_ref("tag", tag)


@pytest.mark.parametrize(
    "value", ["", "0.5", "00.5.0", "0.5.0\nbad", "../0.5.0", "0.5.0+build", "1.2.3rc"]
)
def test_unsafe_version_rejected(tmp_path, value):
    (tmp_path / "VERSION").write_text(value)
    with pytest.raises(ValueError):
        setup_q2.read_version(tmp_path)


@pytest.mark.parametrize("value", ["0.2.0a7", "0.5.0", "1.0.0rc1"])
def test_supported_version(tmp_path, value):
    (tmp_path / "VERSION").write_text(value + "\n")
    assert setup_q2.read_version(tmp_path) == value


def sidecar(path):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_name(path.name + ".sha256").write_bytes(f"{digest}  {path.name}\n".encode())


def test_portable_package_is_repeatable_and_contains_docs(tmp_path):
    one = package.build(tmp_path / "one")
    two = package.build(tmp_path / "two")
    assert one.read_bytes() == two.read_bytes()
    root = release.unpack(one.parent, tmp_path / "unpacked")
    assert setup_q2.read_version(root) == release.VERSION
    assert setup_q2.bundle(root) == setup_q2.bundle()
    for name in ("README.ru.md", "COMPATIBILITY.md", "CHANGELOG.md", "RELEASING.md"):
        assert (root / name).is_file()
    assert not (root / "ROADMAP.md").exists()
    assert not (root / "dist").exists()


@pytest.mark.parametrize("platform", ["win32", "win-arm64"])
def test_wrong_windows_architecture(monkeypatch, platform):
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.setattr("sysconfig.get_platform", lambda: platform)
    with pytest.raises(SystemExit, match="Windows x64"):
        release.prepare_windows()


@pytest.mark.parametrize("damage", ["extra", "source", "hash", "mode", "platform"])
def test_no_extraction_before_verification(tmp_path, damage):
    source = tmp_path / "source"
    archive = package.build(source)
    if damage == "hash":
        archive.write_bytes(b"damaged")
    elif damage == "extra":
        with ZipFile(archive, "a") as built:
            built.writestr("../outside", "extra")
        sidecar(archive)
    else:
        with ZipFile(archive, "w") as built:
            for name in sorted(package.PUBLIC):
                data = (
                    b"modified"
                    if damage == "source" and name == "desktop/build_windows.py"
                    else package.source_bytes(name)
                )
                entry = package.source_entry(name)
                if name == "Install-Linux.sh":
                    if damage == "mode":
                        entry.external_attr = 0o100644 << 16
                    if damage == "platform":
                        entry.create_system = 0
                built.writestr(entry, data)
        sidecar(archive)
    with pytest.raises(ValueError):
        release.unpack(source, tmp_path / "extracted")
    assert not (tmp_path / "extracted").exists()
    assert not (tmp_path / "outside").exists()


@pytest.mark.parametrize("damage", ["missing", "exe", "extra", "sidecar", "manifest"])
def test_only_verified_artifacts(tmp_path, damage):
    source = tmp_path / "source"
    package.build(source)
    windows = tmp_path / "windows"
    windows.mkdir()
    exe = windows / release.EXE
    exe.write_bytes(b"fixture")
    sidecar(exe)
    (windows / "private.txt").write_text("leave out")
    target = tmp_path / "output"
    release.assemble(source, windows, target)
    assert not (target / "private.txt").exists()
    with pytest.raises(FileExistsError):
        release.assemble(source, windows, target)
    if damage == "missing":
        (target / release.ZIP).unlink()
    elif damage == "exe":
        (target / release.EXE).write_bytes(b"changed")
    elif damage == "extra":
        (target / "local.json").touch()
    elif damage == "sidecar":
        (target / (release.ZIP + ".sha256")).write_bytes(b"wrong")
    else:
        (target / "SHA256SUMS").write_bytes(b"incorrect")
    with pytest.raises(ValueError):
        release.checks(target)
