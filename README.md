# QIDI Q2 Child Lock

[Русский](README.ru.md) · [Compatibility](COMPATIBILITY.md) · [Changelog](CHANGELOG.md) · [Build and verify](RELEASING.md) · [Code signing policy](SIGNING.md)

Experimental, offline touchscreen guard for the QIDI Q2. A locked screen hides the digits until an adult taps the small lock beside **QIDI Q2**. The keypad clears and hides after 15 seconds without a key. This timeout leaves the screen locked and is separate from the configurable auto-lock timer. Cold-idle is the default policy. The optional continuous policy separates the local lock from the status display. The extension leaves the vendor executable, startup script, Klipper configuration and printer services alone.

**Experimental [build](VERSION).** A Q2 owner reported successful startup with an earlier 0.6.1 development build. The latest installer changes were tested offline. See [compatibility and test coverage](COMPATIBILITY.md). Continuous capture during a real print has yet to be verified. The driver captures the entire touchscreen and requires a compatible spare display plane. Installation leaves the screen unlocked. The example profiles cannot start the guard.

## Choose the screen

Both 480 × 272 layouts support Russian (default) and English. Choose **Q2 screen language** under the preview independently of the setup language. Filenames and printer messages stay in their original language. During PIN entry, the left column keeps the current status, progress, remaining time and temperatures visible when available. **Сброс** clears all entered digits. The backspace icon removes one digit. [Artwork and rebuild instructions](ARCHITECTURE.md#panel-artwork).

| Standard · default | With STOP · opt in |
|---|---|
| ![Status view](demo/printing-en.png) | ![Status view with hold-to-stop control](demo/stop-en.png) |
| The lock icon opens PIN entry. No printer commands. | During printing, hold STOP for two seconds to send one request without a PIN. This can end a print and put Klipper in shutdown. |

**[Windows, macOS and Linux installation guide](INSTALL.md)** · [Diagnostic report](INSTALL.md#diagnostic-report) · [Update and rollback](INSTALL.md#update-and-rollback) · [STOP during PIN entry](demo/stop-keypad-en.png) · [Uninstall](INSTALL.md#remove-or-change-variants)

Before a planned Q2 firmware change, the Windows installer can [save preferences and disable Child Lock](INSTALL.md#prepare-for-a-q2-firmware-change). The installer never flashes the printer. Preparation leaves the touchscreen unguarded. Owner supervision and physical checks are required.

Both editions run on Q2 Linux. The desktop launchers provide an offline preview, diagnosis, compatibility check, inactive installation and removal. Installing does not lock the printer. **Neither edition is qualified for unattended use.**

[Research and sources](RESEARCH.md) · [Architecture and failure modes](ARCHITECTURE.md) · [MIT license](LICENSE)

### Windows setup

The standalone Windows EXE is **unsigned**. [Check the download](RELEASING.md#verify-a-download) before opening it.

Already installed? Use **Connection → Save preferences** for an optional encrypted copy on your computer, then **Update** without uninstalling. A new installation with a PIN offers optional startup and auto-lock. The service stays stopped until a boot with a verified profile. See [startup](INSTALL.md#windows-setup) and [update and rollback](INSTALL.md#update-and-rollback).

Open `QidiChildLock-<version>-Windows.exe` if you have the standalone build, or run `Install-Windows.cmd` from the extracted source package with Python and Tk. The GUI starts in Russian and switches to English with **EN**. The language below the preview applies on a confirmed installation. For an existing installation, use **Set language on Q2** with the service stopped and startup disabled. This preserves the PIN, delay and screen variant. Open the [installation guide](INSTALL.md#windows-setup) for dependencies, SSH key verification and optional PIN setup. Use `Install-Windows.cmd --cli` for the console menu.

![Windows setup with the standard print screen](demo/windows-setup-en.png)

## Reading the print screen

The locked screen shows the filename, progress, estimated time left, expected local finish time and layer counts. Each temperature reads current / target °C when a target is set. The keypad keeps the time left in view. Pause and fault screens show a brief printer message when supplied.

The estimate uses the slicer's total duration and the remaining fraction of the job. It can drift during preparation or speed changes. If the panel still reports 100% when a job restarts, the screen uses the current file position. A dash means the printer has not supplied usable data. The reader retries missing duration estimates every 30 seconds, even if a layer count is already available. Pausing hides the finish time. [Estimate sources and limits](ARCHITECTURE.md#print-estimates).

## Safety first

The stock touchscreen cannot accept an emergency tap during exclusive capture. Never rely on this software for child safety or emergency stopping. Keep children away from the machine. The standard profile requires verified stock emergency routing. The [continuous STOP profile](#continuous-mode-and-hardware-limits) uses the overlay's button with explicit owner approval.

Run the bounded hardware trials on a supervised, cold, idle machine with remote starts prevented and a second administrative session available for recovery. The default policy and cold trials refuse known active, hot, stale and unknown states. The offline trial cannot check printer state and is restricted to fully qualified continuous profiles. Polling cannot eliminate the race with a remote start. After a bench trial, stop the guard and verify the stock panel before starting a job.

## Try it without hardware

Use Linux or WSL with Python 3.9+ and pytest. Run these commands on a development machine from the repository root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install 'pytest>=7,<10'
python -m pytest -q
for file in scripts/*; do sh -n "$file" || exit 1; done
```

Tests use simulated input, DRM and printer responses. They also exercise the Unix control socket, process signals and descriptor lifetime on Linux. No printer connection or root access is needed. The desktop tests also run separately with `python -m pytest desktop -q`. The installed software uses only the Python standard library.

### Interactive preview on a PC

Run `python demo/preview.pyw --language en --screen-language en` with Python 3.9+ and Tk, or double-click the script on Windows with Python installed. Tap the lock in the upper left, set a temporary four-digit demo PIN and open the keypad again to try unlocking. Switching scenes during entry preserves the partial PIN. Try **Нет данных** (no data) and **Ошибка** (fault). A successful unlock lasts until a tap or 60 seconds of inactivity. Close the window to forget the PIN. The simulator has no printer connection or hardware access.

The small lock opens the keypad. Its 48 × 48 touch area sits outside every number key. Choose **Printing** and select the simulated STOP option or pass `--with-stop` to preview the other edition. Press and hold the lower-left button until the ring fills. Release early or move outside to cancel. [Preview during PIN entry](demo/stop-hold-en.png). This demo never connects to a printer. Only the daemon can submit a request, with the STOP option enabled and a current printing status.

![Proposed printing view using simulated values](demo/printing-en.png)

[Idle](demo/idle-en.png) · [Keypad during printing](demo/keypad-en.png) · [Finished](demo/finished-en.png)

### Test action filtering on a PC

Run `python demo/preview.pyw --panel` for the offline panel prototype. Select **Finished**, press **Unload** and verify that it is blocked. Try **STOP** before and during PIN entry. The simulated host receives STOP directly. Enter the temporary demo PIN shown in this window. After the last contact clears, **Unload** should be allowed. Press **Lock now** or wait 60 seconds after the last accepted action. No printer connection or real commands are involved.

This mode demonstrates [action filtering](ARCHITECTURE.md#cooperative-panel). It needs a UI that can call the filter before ordinary actions. No supported adapter was identified for the observed stock Q2 client. Installing the module alone leaves the stock UI unchanged.

## Continuous mode and hardware limits

On startup the display shows **Инициализация принтера…** with an animated indicator while the local services connect. The wait lasts at most 60 seconds from reader startup. A valid reading or a known fault replaces it immediately. Once connected, data loss shows **Нет данных** without a new startup delay. The lock and keypad remain usable throughout. Select **Запуск** in the desktop preview to inspect this screen.

The daemon has a separate continuous policy. It can start and renew a lock during standby, printing, pause, heating or cooling even when Moonraker is absent. Its local 650 ms watchdog still releases the input device on manager stalls. A background reader supplies display values. **Нет данных** replaces invalid or expired readings. **Ошибка** reports a known error. The standard edition is read-only. The optional button calls only the local [Moonraker emergency stop endpoint](https://moonraker.readthedocs.io/en/latest/external_api/printer/#emergency-stop). It depends on the guard, OS, input routing and local services. Do not rely on it as an independent stop.

With automatic locking enabled, continuous mode attempts the initial lock after 250 ms of quiet. After a successful unlock the configured inactivity timeout applies. Job transitions never change authorization. If an adult unlocks shortly before completion, the remaining timeout still applies. Use manual locking before leaving the machine.

The default profiles require verified routing of the stock emergency action. Continuous mode also checks active-state validation. The overlay's exclusive grab covers the stock interface. See the [failure audit and test record](QUALIFICATION.md).

**The overlay STOP is available only while the display reports printing.** It remains available during PIN entry and while waiting for fingers to lift. Pause, idle, heating, cooling, completion, faults or loss of current data hide the button and cancel any unfinished hold. The screen stays locked on telemetry loss, even if the machine is still printing. Stock touchscreen controls remain suppressed during capture. The default cold-idle policy and standalone trials never show STOP.

The experimental `allow_continuous_with_panel_stop` setting requires a continuous daemon profile with `stop_button` enabled and explicit owner acceptance. It permits operation before full active-state qualification. An earlier stationary trial cannot verify the new printing-only control. Leave this option disabled on unqualified machines. The firmware, touch calibration and overlay checks still apply.

## Read-only diagnosis

After obtaining permission to access the target, run the following from a reviewed checkout on the machine.

```sh
sudo sh scripts/diagnose.sh
```

This reads local package, kernel, OS, input, framebuffer, selected process and systemd metadata. It does not open the touchscreen or DRM device, send HTTP requests, write a report file or change services. Missing information stays unknown. Review output for identifying details before sharing it. Check the stock menus for a native lock first.

## Physical qualification checklist

Windows users can open [Settings → Test screen and touch](INSTALL.md#guided-screen-and-touch-checks) after installation or update. The wizard measures touch calibration and checks the overlay. It cannot verify emergency access, crash recovery or active printing. The manual path below covers the additional bench checks.

This checklist covers stock emergency routing. Keep a record of firmware version, observations and recovery before progressing. Stop on any mismatch.

1. Confirm the model, package version, system Python 3.9+, ARM64, systemd, active stock client and its actual evdev and framebuffer use. Confirm there is exactly one suitable Goodix device. Exclude touch remappers, remote input injectors and competing display managers. Verify that stock emergency controls remain reachable during capture. Record the original service state. Keep a trusted offline copy of this checkout for removal.
2. Run `sudo sh scripts/install.sh` with **no arguments** for preflight only. Unlike diagnosis, this opens devices for capability queries. It checks slot support, one active 480×272 display, a compatible XR24 plane and DRM object access without grabbing or painting. If no free legacy overlay is available, a single free cursor plane above the primary must pass an atomic TEST_ONLY request with a private 480×272 framebuffer. This does not switch the visible image. An unsupported or denied GET_LEASE check stops preflight. The runtime repeats the check on its own display descriptor before grabbing. No eligible plane means this build is unsupported. Do not edit the vendor launcher or stop a printer service to obtain access.
3. Only after preflight passes, `sudo sh scripts/install.sh --install` (standard) or `sudo sh scripts/install.sh --install-with-stop` (STOP preset) copies files to `/opt/qidi-child-lock`, `/usr/local/bin/qidi-child-lock`, `/etc/qidi-child-lock` and `/etc/systemd/system/qidi-child-lock.service`. It reloads systemd unit metadata. It refuses collisions and does not start or enable the service.
4. The STOP installation already includes an unqualified profile. For the standard installation only, install the unqualified profile once with `sudo install -m 0600 config/profile.example.json /etc/qidi-child-lock/profile.json`. Use a root editor to enter the exact `qd-q2-system` version. Use a fresh profile for this build. Unknown fields from earlier profiles cause validation to fail. Leave `emergency_route_verified` false unless physical evidence confirms that the lock preserves immediate access to the stock emergency controls. The observed Q2 fails this condition. Leave all other verification flags false and retain the cold-idle policy. Files must be root-owned and private.
5. For the input-only proof, run `sudo qidi-child-lock poc`. The stock image remains visible. The grab lasts **at most ten seconds by design**, including preparation and drain. No autostart is involved. Keep hands away during transitions. Confirm a harmless test contact is suppressed, normal input resumes, and termination with Ctrl+C releases ownership. Verify on a benign screen that no residual action occurs. Confirm protocol B coordinates against known pixel positions, including edges and center. Record the measured affine `matrix` and only then set `input_verified` to true.
6. Enter the candidate `plane` ID printed by preflight. Run `sudo qidi-child-lock display-test`. This separate bounded test displays the keypad and captures touches without accepting a PIN. Check visibility, colors, coverage, stock updates behind it and automatic restoration. On a supervised bench verify recovery on process death, including last-close behavior, before marking `overlay_verified` true. If cleanup, visibility or emergency access is uncertain, remove the extension.
7. Set the PIN and start the service manually. Check manual lock, wrong PIN, clear, backspace, correct PIN, held touches, multiple contacts, SSH unlock, configuration failure, loss of telemetry and inactivity. Use synthetic data for hot and active transitions. Never initiate a real job to test these cases. Confirm stock screen controls and emergency access again after release.

### Trial results

### Ten-second trial modes

- `poc` and `display-test` wait up to four seconds for two independent cold-idle readings before the trial. A local timer renews the input lease. A background monitor aborts the trial on unsafe data, a failed request or a stale stream. One-second updates can now work. All hardware prerequisites still apply.
- `local-test` is a standalone test of a previously qualified continuous profile. It displays the trial keypad and captures touches with no Moonraker requests. It has no way to detect job starts, heating or faults. Use only on a supervised cold, idle bench with remote starts prevented and verified emergency access. The 650 ms local input watchdog and ten-second process alarm remain active. This trial cannot qualify a new printer. It does not accept a PIN, send STOP or enable a service.

For all three trials, check the exit status immediately after the command. Only zero indicates normal completion. Physical observations are still required.

| Exit status | Meaning |
|---|---|
| 0 | Trial completed and returned control normally. |
| 1 | Refused or failed, including loss of safety clearance. |
| 124 | The soft deadline expired before a clean release, for example with a finger still down. |
| 130 | The operator cancelled the trial, including during startup. |

The independent ten-second alarm can terminate a stalled process by signal. Treat any signal exit as a failed trial. Keep the extension disabled after any incomplete test.

## Operation after qualification

```sh
sudo qidi-child-lock set-pin
sudo systemctl start qidi-child-lock.service
sudo qidi-child-lock status
sudo qidi-child-lock lock
sudo qidi-child-lock unlock
sudo qidi-child-lock status
```

Use an interactive terminal for `set-pin`. Enter four ASCII digits twice at the hidden prompts. There is no default PIN. Replacing the PIN ends an existing lock session. Never put it on a command line. The display checks the fourth digit automatically. The backspace icon deletes one digit. **Сброс** resets the entry. A normal unlock can report `draining` until every finger lifts. Verify `open` before using the stock panel. A refused lock returns a nonzero exit code. Check local telemetry, quiet time, PIN setup and the service log.

| Command with sudo | Effect |
|---|---|
| `qidi-child-lock set-timeout 90` | Set inactivity in seconds, 1–86400. Default 60. Keeps the current lock. |
| `qidi-child-lock enable` | Enable inactivity locking after PIN setup. Default off. Keeps the current lock. |
| `qidi-child-lock disable` | Turn off inactivity locking. Use `unlock` to release an existing lock explicitly. |
| `systemctl enable qidi-child-lock.service` | Optional startup on boot, only after successful supervised tests. |
| `systemctl disable --now qidi-child-lock.service` | Stop the extension and turn off boot startup. |
| `journalctl -u qidi-child-lock.service -n 40` | Inspect recent service messages. |

In the default mode a timeout cannot override the printer's idle state. Every cold-idle lock requires fresh local Moonraker data, all three heaters below 40 °C with zero targets and power, and no active job or pause. See [the complete policy](ARCHITECTURE.md). A changed profile requires a fresh service start. Repeat qualification after firmware or hardware changes. Do not enable unattended use based on the software tests.

## Recovery and removal

Lift all fingers. From the second administrative session, try `sudo qidi-child-lock unlock`. For a service fault or invalid config, use `sudo systemctl disable --now qidi-child-lock.service`. A standalone trial runs independently and has its own alarm. Interrupt it in its terminal. Confirm the stock image and benign tap response physically. If either fails, leave the guard disabled and keep the printer out of service pending inspection. Do not restart Klipper, Moonraker or the vendor UI as part of this procedure.

With trials finished, run `sudo sh scripts/uninstall.sh` from the saved checkout. It disables and stops only the extension, removes its unit, launcher, installed Python files, profile and PIN verifier, then removes empty project directories. Review any unexpected files separately. The checkout and system journal history remain with the operator.
