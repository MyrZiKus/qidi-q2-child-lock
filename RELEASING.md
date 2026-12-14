# Building a release

Use the same reviewed revision on both machines. [VERSION](VERSION) supplies the Python package metadata, setup version and artifact names. Check it with `python desktop/setup_q2.py --version`. Use three numeric components with an optional `aN`, `bN` or `rcN` suffix. Update [the changelog](CHANGELOG.md) and [the compatibility table](COMPATIBILITY.md) when the evidence changes. Keep offline checks separate from physical trials.

## GitHub Actions

**Build release** runs on pull requests into `main`, manual dispatch and pushes of tags starting with `v`. A tag must equal `v` followed by the contents of VERSION. A mismatch fails the build.

Linux assembles a source ZIP and tests its extracted contents. Windows validates that archive against its checkout, runs the desktop tests and builds the unsigned x64 EXE from the extracted sources. A hidden startup test checks the embedded version, installer payload and local backup handling.

Only a push of a matching version tag produces the `QidiChildLock-<version>` workflow artifact. Manual runs use `QidiChildLock-<version>-test-<ref>-<commit>`, even when run against a tag. The ref is sanitized and the commit is the first 12 hexadecimal characters of the Git SHA. Keep this name when sharing a test build. The five files inside use the same names in either case. Pull requests use a temporary source artifact for the Windows job. The workflow has read-only repository access. It never creates a tag, publishes a GitHub Release, signs the executable or connects to a printer.

## Local build

Run from the repository root. Start with an unused output directory. To retry, pass the same fresh `--out <directory>` to all three steps. If the two machines have separate checkouts, transfer the complete `source` directory under the selected output directory after Linux succeeds.

On Linux with Python 3.12 and a virtual environment, run

```sh
python -m pip install pytest==8.4.2 ruff==0.17.7
python desktop/release.py source
```

On Windows with x64 CPython 3.13 and Tk, start with a fresh virtual environment. The [build lock](desktop/requirements-build.txt) pins the direct and transitive dependencies to specific Windows or platform-independent wheels.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r desktop/requirements-build.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe desktop/release.py windows
.\.venv\Scripts\python.exe desktop/release.py verify
```

The default output directory is `dist/release-build`. The `release` subdirectory must contain exactly these files.

- `qidi-q2-child-lock-<version>.zip` and its `.zip.sha256` file
- `QidiChildLock-<version>-Windows.exe` and its `.exe.sha256` file
- `SHA256SUMS` with both digests, ZIP first

## Updating Windows dependencies

1. Resolve the intended versions of Paramiko, cryptography, PyInstaller and pytest in a new CPython 3.13 x64 virtual environment. Use binary wheels only. Review the dependency changes with `python -m pip freeze --all --exclude pip`.
2. Download the pinned wheels into an empty directory with `python -m pip download --only-binary=:all: -r versions.txt -d wheels` using the reviewed list as `versions.txt`. Check the package sources and compare the SHA-256 of every wheel with the release metadata. Record each reviewed version and wheel digest in `desktop/requirements-build.txt`.
3. Install from the updated lock in another fresh environment with the commands above. Run both build stages and verify the checksums. If a wheel is missing or the hash differs, investigate before updating the lock.

These hashes cover the Windows build dependencies. Python, the runner image and the build environment can still affect the EXE digest. Record the checksum for each build.

## Verify a download

Check the origin of the build and obtain the expected hashes from a trusted source. A matching checksum alone cannot establish who built the files. Compare the hashes before opening the EXE or extracting the source ZIP.

From the directory containing the files and `SHA256SUMS`, run `sha256sum -c SHA256SUMS` on Linux or `shasum -a 256 -c SHA256SUMS` on macOS. In PowerShell, compare the two file hashes with the manifest.

```powershell
Get-FileHash -Algorithm SHA256 -Path .\*.zip, .\*.exe
Get-Content .\SHA256SUMS
```

Retain the reviewed commit ID, workflow run and checksums with the release record. Confirm the [documented limitations](COMPATIBILITY.md) before distributing a build.
