"""Build the portable alpha archive from a reviewed list of public files."""

import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from setup_q2 import ARCHIVE_NAME, FILES, ROOT

NAME = ARCHIVE_NAME
PUBLIC = (
    "VERSION",
    "README.md",
    "README.ru.md",
    "CHANGELOG.md",
    "COMPATIBILITY.md",
    "RELEASING.md",
    "SIGNING.md",
    "signpath/artifact-configuration.xml",
    "INSTALL.md",
    "ARCHITECTURE.md",
    "QUALIFICATION.md",
    "RESEARCH.md",
    "LICENSE",
    "preview.png",
    "Install-Windows.cmd",
    "Install-Linux.sh",
    "Install-macOS.command",
    "desktop/setup_q2.py",
    "desktop/windows_setup.py",
    "desktop/installer.py",
    "desktop/labels.py",
    "desktop/build_windows.py",
    "desktop/child-lock.ico",
    "desktop/child-lock.svg",
    "desktop/test_installer.py",
    "desktop/test_maintenance.py",
    "desktop/test_diagnostics.py",
    "desktop/test_firmware.py",
    "desktop/test_qualification.py",
    "desktop/on_q2.py",
    "desktop/package.py",
    "desktop/release.py",
    "desktop/requirements-build.txt",
    "desktop/test_release.py",
    "desktop/test_setup.py",
    "demo/preview.pyw",
    "demo/windows-setup.png",
    "demo/windows-setup-en.png",
    "demo/Manrope-OFL.txt",
    "demo/build_art.py",
    "demo/idle.png",
    "demo/printing.png",
    "demo/finished.png",
    "demo/keypad.png",
    "demo/stop.png",
    "demo/stop-hold.png",
    "demo/stop-keypad.png",
    *(
        f"demo/{name}-en.png"
        for name in ("printing", "idle", "finished", "keypad", "stop", "stop-hold", "stop-keypad")
    ),
    "pyproject.toml",
    *FILES,
    *(
        f"tests/{name}"
        for name in (
            "conftest.py",
            "fake_device.py",
            "test_config.py",
            "test_continuous.py",
            "test_cursor.py",
            "test_demo.py",
            "test_guard.py",
            "test_languages.py",
            "test_linux.py",
            "test_manager.py",
            "test_owner.py",
            "test_panel.py",
            "test_print_details.py",
            "test_service.py",
            "test_stop.py",
            "test_trial_guard.py",
        )
    ),
)


def source_bytes(name):
    p = ROOT / name
    if p.resolve() != p or not p.is_file():
        raise ValueError(f"Untrusted path: {name}")
    data = p.read_bytes()
    if p.suffix not in (".png", ".ico"):
        data = data.replace(b"\r\n", b"\n")
    if p.suffix == ".cmd":
        data = data.replace(b"\n", b"\r\n")
    return data


def source_entry(name):
    entry = ZipInfo(f"{NAME}/{name}")
    entry.create_system = 3
    executable = Path(name).suffix in (".command", ".sh") or name == "scripts/qidi-child-lock"
    entry.external_attr = (0o100755 if executable else 0o100644) << 16
    return entry


def build(out):
    out.mkdir(exist_ok=True)
    package = out / (NAME + ".zip")
    if len(set(PUBLIC)) != len(PUBLIC):
        raise ValueError("Duplicate archive entry")
    with ZipFile(package, "w") as archive:
        for name in sorted(PUBLIC):
            archive.writestr(source_entry(name), source_bytes(name), compress_type=ZIP_DEFLATED)
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    package.with_suffix(".zip.sha256").write_bytes(f"{digest}  {package.name}\n".encode("ascii"))
    print(f"{package}  {digest}")
    return package


if __name__ == "__main__":
    build(Path(ROOT) / "dist")
