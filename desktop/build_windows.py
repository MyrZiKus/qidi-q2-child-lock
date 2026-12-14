"""Build and smoke-test the standalone Windows installer in a build-only venv."""

import hashlib
import os
import subprocess
import sys
import sysconfig
from pathlib import Path

from setup_q2 import FILES, ROOT, VERSION, WINDOWS_NAME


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
    data = [
        "VERSION",
        *FILES,
        "desktop/on_q2.py",
        *(f"demo/{image}.png" for image in ("printing", "keypad", "stop", "stop-keypad")),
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
