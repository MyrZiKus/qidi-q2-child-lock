"""Build the portable alpha archive from a reviewed list of public files."""

import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from setup_q2 import FILES, ROOT

NAME = "qidi-q2-child-lock-0.5.0"
PUBLIC = (
    "README.md",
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
    "desktop/test_installer.py",
    "desktop/test_maintenance.py",
    "desktop/test_diagnostics.py",
    "desktop/test_firmware.py",
    "desktop/on_q2.py",
    "desktop/package.py",
    "desktop/test_setup.py",
    "demo/preview.pyw",
    "demo/windows-setup.png",
    "demo/Manrope-OFL.txt",
    "demo/build_art.py",
    "demo/idle.png",
    "demo/printing.png",
    "demo/finished.png",
    "demo/keypad.png",
    "demo/stop.png",
    "demo/stop-hold.png",
    "demo/stop-keypad.png",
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


def build(out):
    out.mkdir(exist_ok=True)
    package = out / (NAME + ".zip")
    if len(set(PUBLIC)) != len(PUBLIC):
        raise ValueError("Duplicate archive entry")
    with ZipFile(package, "w") as archive:
        for name in sorted(PUBLIC):
            p = ROOT / name
            if p.resolve() != p or not p.is_file():
                raise ValueError(f"Untrusted path: {name}")
            data = p.read_bytes()
            if p.suffix != ".png":
                data = data.replace(b"\r\n", b"\n")
            if p.suffix == ".cmd":
                data = data.replace(b"\n", b"\r\n")
            entry = ZipInfo(f"{NAME}/{name}")
            entry.create_system = 3
            executable = p.suffix in (".command", ".sh") or name == "scripts/qidi-child-lock"
            entry.external_attr = (0o100755 if executable else 0o100644) << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED)
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    package.with_suffix(".zip.sha256").write_bytes(f"{digest}  {package.name}\n".encode("ascii"))
    print(f"{package}  {digest}")
    return package


if __name__ == "__main__":
    build(Path(ROOT) / "dist")
