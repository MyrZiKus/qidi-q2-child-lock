"""Build and check release artifacts locally or in a read-only Actions workflow."""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

import package
from build_windows import prepare_windows
from setup_q2 import ARCHIVE_NAME, ROOT, VERSION, WINDOWS_NAME

ZIP = ARCHIVE_NAME + ".zip"
EXE = WINDOWS_NAME + ".exe"


def check_ref(kind, name):
    if kind == "tag" and name != "v" + VERSION:
        raise ValueError(f"Expected tag v{VERSION}, got {name!r}")


def artifact_name(event, kind, ref, sha):
    check_ref(kind, ref)
    base = f"QidiChildLock-{VERSION}"
    if event == "push" and kind == "tag":
        return base
    if event != "workflow_dispatch" or not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("Unexpected artifact source")
    # Branch names can include slashes and shell metacharacters.
    label = re.sub(r"[^a-zA-Z0-9._-]+", "-", ref)[:64].strip("-.") or "ref"
    return f"{base}-test-{label}-{sha[:12]}"


def verify_pair(folder, name):
    path = folder / name
    sidecar = folder / (name + ".sha256")
    for item in (path, sidecar):
        if item.is_symlink() or not item.is_file() or not item.stat().st_size:
            raise ValueError(f"Missing or invalid file: {item.name}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    line = f"{digest}  {name}\n".encode("ascii")
    if sidecar.read_bytes() != line:
        raise ValueError(f"Checksum mismatch: {name}")
    return line


def verify_files(folder, names):
    if folder.is_symlink() or {p.name for p in folder.iterdir()} != names:
        raise ValueError(f"Unexpected file set in {folder}")


def unpack(source, destination):
    verify_files(source, {ZIP, ZIP + ".sha256"})
    verify_pair(source, ZIP)
    with ZipFile(source / ZIP) as archive:
        # Validate the Linux build against the current checkout before Windows
        # can execute anything from it. This also rejects duplicates and extras.
        expected = [f"{ARCHIVE_NAME}/{name}" for name in sorted(package.PUBLIC)]
        if archive.namelist() != expected:
            raise ValueError("Unexpected ZIP contents")
        for entry, name in zip(archive.infolist(), sorted(package.PUBLIC)):
            metadata = package.source_entry(name)
            if (
                entry.create_system != metadata.create_system
                or entry.external_attr != metadata.external_attr
            ):
                raise ValueError(f"Incorrect ZIP permissions: {name}")
            data = package.source_bytes(name)
            if entry.file_size != len(data) or archive.read(entry) != data:
                raise ValueError(f"Source mismatch: {name}")
        archive.extractall(destination)
    return destination / ARCHIVE_NAME


def checks(folder):
    expected = {ZIP, EXE, ZIP + ".sha256", EXE + ".sha256", "SHA256SUMS"}
    verify_files(folder, expected)
    sums = verify_pair(folder, ZIP) + verify_pair(folder, EXE)
    manifest = folder / "SHA256SUMS"
    if manifest.is_symlink() or manifest.read_bytes() != sums:
        raise ValueError("Incorrect SHA256SUMS")
    print(sums.decode("ascii"), end="")


def assemble(source, windows, output):
    sums = verify_pair(source, ZIP) + verify_pair(windows, EXE)
    output.mkdir(parents=True, exist_ok=False)
    for folder, name in ((source, ZIP), (windows, EXE)):
        for suffix in ("", ".sha256"):
            shutil.copyfile(folder / (name + suffix), output / (name + suffix))
    (output / "SHA256SUMS").write_bytes(sums)
    checks(output)


def build_source(source):
    source.mkdir(parents=True, exist_ok=False)
    package.build(source)
    with tempfile.TemporaryDirectory() as work:
        root = unpack(source, Path(work))
        for args in (["ruff", "check", "."], ["ruff", "format", "--check", "."]):
            subprocess.run(args, cwd=root, check=True)
        for script in [
            *(root / "scripts").glob("*"),
            root / "Install-Linux.sh",
            root / "Install-macOS.command",
        ]:
            subprocess.run(["sh", "-n", str(script)], check=True)
        subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=root, check=True)


def build_windows(source, output):
    prepare_windows()
    with tempfile.TemporaryDirectory() as work:
        root = unpack(source, Path(work))
        # Isolate native Tk interpreters and SSH worker threads between test modules.
        modules = sorted((root / "desktop").glob("test_*.py"))
        if not modules:
            raise ValueError("Missing desktop tests")
        for module in modules:
            print(module.name, flush=True)
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    str(module),
                    "--basetemp",
                    str(Path(work) / ("temp-" + module.stem)),
                ],
                cwd=root,
                check=True,
            )
        subprocess.run([sys.executable, "desktop/build_windows.py"], cwd=root, check=True)
        assemble(source, root / "dist", output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("source", "windows", "verify", "artifact-name"))
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "release-build")
    args = parser.parse_args()
    kind, ref = os.getenv("GITHUB_REF_TYPE", ""), os.getenv("GITHUB_REF_NAME", "")
    if args.step == "artifact-name":
        print(artifact_name(os.getenv("GITHUB_EVENT_NAME"), kind, ref, os.getenv("GITHUB_SHA", "")))
        return
    check_ref(kind, ref)
    source = args.out.resolve() / "source"
    output = args.out.resolve() / "release"
    if args.step == "source":
        build_source(source)
    elif args.step == "windows":
        build_windows(source, output)
    else:
        checks(output)


if __name__ == "__main__":
    main()
