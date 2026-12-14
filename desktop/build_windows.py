"""Build and smoke-test the standalone Windows installer in a build-only venv."""

import hashlib
import os
import re
import subprocess
import sys
import sysconfig
from pathlib import Path

from setup_q2 import FILES, ROOT, VERSION, WINDOWS_NAME

ICON = "desktop/child-lock.ico"
PRERELEASE = re.compile(r"(?:a|b|rc)[0-9]+$")
METADATA = {
    "ProductName": "QIDI Q2 Child Lock",
    "CompanyName": "MyrZiKus and qidi-q2-child-lock contributors",
    "FileDescription": "QIDI Q2 Child Lock Setup",
    "InternalName": "QidiChildLock",
    "OriginalFilename": WINDOWS_NAME + ".exe",
    "LegalCopyright": "Copyright (c) 2026 MyrZiKus and qidi-q2-child-lock contributors",
    "ProductVersion": VERSION,
    "FileVersion": VERSION,
}


def fixed_version(version):
    # Keep a/b/rc in the version strings. Windows fixed fields are four WORDs.
    core = PRERELEASE.sub("", version)
    parts = (*map(int, core.split(".")), 0)
    if max(parts) > 65535:
        raise ValueError("Version component exceeds the Windows 16-bit limit")
    return parts


def write_version_info(path):
    from PyInstaller.utils.win32 import versioninfo as vi

    version = fixed_version(VERSION)
    strings = [vi.StringStruct(key, value) for key, value in METADATA.items()]
    info = vi.VSVersionInfo(
        ffi=vi.FixedFileInfo(
            filevers=version, prodvers=version, flags=0x2 if PRERELEASE.search(VERSION) else 0
        ),
        kids=[
            vi.StringFileInfo([vi.StringTable("040904B0", strings)]),
            vi.VarFileInfo([vi.VarStruct("Translation", [0x409, 1200])]),
        ],
    )
    path.write_text(str(info), encoding="utf-8")


def check_resources(exe):
    """Inspect the final PE, including fields used by the proposed signing policy."""
    import pefile

    with pefile.PE(str(exe), fast_load=True) as pe:
        pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        resources = {entry.id: entry for entry in pe.DIRECTORY_ENTRY_RESOURCE.entries}
        icons = resources.get(pefile.RESOURCE_TYPE["RT_ICON"])
        if not icons or len(icons.directory.entries) != 7:
            raise ValueError("Missing or incomplete Windows icon")
        [table] = [
            table
            for group in pe.FileInfo
            for entry in group
            if entry.Key == b"StringFileInfo"
            for table in entry.StringTable
        ]
        for key, value in METADATA.items():
            if table.entries.get(key.encode()) != value.encode():
                raise ValueError(f"Incorrect Windows metadata: {key}")


def prepare_windows():
    if sys.platform != "win32" or sysconfig.get_platform() != "win-amd64":
        raise SystemExit("Windows x64 Python required")
    for name, folder in (("TCL_LIBRARY", "tcl8.6"), ("TK_LIBRARY", "tk8.6")):
        path = Path(sys.base_prefix) / "tcl" / folder
        if path.is_dir():
            os.environ.setdefault(name, str(path))


def main():
    prepare_windows()
    name = WINDOWS_NAME
    version_file = ROOT / "build/windows-version.txt"
    version_file.parent.mkdir(exist_ok=True)
    write_version_info(version_file)
    data = [
        "VERSION",
        ICON,
        *FILES,
        "desktop/on_q2.py",
    ]
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--noconfirm",
        "--clean",
        "--noupx",
        "--icon",
        str(ROOT / ICON),
        "--version-file",
        str(version_file),
        "--name",
        name,
        "--specpath",
        "build",
        "--paths",
        str(ROOT / "src"),
        "--log-level",
        "WARN",
    ]
    for file in data:
        path = ROOT / file
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Unexpected path: {file}")
        args.extend(["--add-data", f"{path}{os.pathsep}{Path(file).parent}"])
    subprocess.run([*args, str(ROOT / "desktop/windows_setup.py")], check=True, cwd=ROOT)
    exe = ROOT / "dist" / (name + ".exe")
    check_resources(exe)
    env = os.environ.copy()
    for key in ("TCL_LIBRARY", "TK_LIBRARY", "PYTHONHOME", "PYTHONPATH"):
        env.pop(key, None)
    subprocess.run(
        [str(exe), "--self-test", VERSION], env=env, cwd=exe.parent, check=True, timeout=45
    )
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    exe.with_suffix(".exe.sha256").write_bytes(f"{digest}  {exe.name}\n".encode("ascii"))
    print(exe, digest)


if __name__ == "__main__":
    main()
