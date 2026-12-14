# QIDI Q2 Child Lock · desktop installers

**Experimental alpha. Installation leaves the printer unlocked.** The computer launches the installer. The extension runs on the Q2 under Linux. Use the same extracted folder for preview, installation and removal. Keep a trusted offline copy for recovery.

The lock screen and its desktop preview are in Russian. The installer menus are in English. The 0.2.0a8 package includes an offline cooperative panel demo. Installing the Python files does not enable action filtering in the stock client. See [panel integration limits](ARCHITECTURE.md#cooperative-panel).

## Pick a variant

| Standard | With STOP |
|---|---|
| ![Silent status view](demo/printing.png) | ![Status view with STOP](demo/stop.png) |
| ![PIN entry](demo/keypad.png) | ![PIN entry with STOP](demo/stop-keypad.png) |
| Small lock at top left. No command to stop the printer. | During printing, hold the lower-left STOP for two seconds, including during PIN entry. |

The optional button requests [Moonraker emergency stop](https://moonraker.readthedocs.io/en/latest/external_api/printer/#emergency-stop). It can put Klipper in shutdown and ruin a print. Children can still trigger it by holding for two seconds. There is no additional confirmation or PIN. The two-second delay applies only to this optional software control. The button depends on the panel, guard and printer software. Both variants use the same exclusive input driver, which suppresses stock touchscreen actions. The installer leaves the service disabled. For the owner-approved continuous profile with overlay STOP, see [continuous locking](README.md#continuous-mode-and-hardware-limits).

## 1. Prepare your computer

Extract the ZIP first. Keep the subfolders together. Use Python 3.9 or later and the OpenSSH client. The interactive preview also needs Tk. No third-party Python packages are needed for normal use. Run the launcher as your regular computer user.

| Computer | Start the menu from the extracted directory | Check prerequisites |
|---|---|---|
| Windows | Double-click `Install-Windows.cmd` or run `.\\Install-Windows.cmd` in PowerShell | `python --version` or `py -3 --version`, then `ssh -V` |
| macOS | In Terminal run `sh Install-macOS.command` | `python3 --version`, `ssh -V` |
| Linux | In a terminal run `sh Install-Linux.sh` | `python3 --version`, `ssh -V` |

If you received a checksum, compare it with `Get-FileHash .\\qidi-q2-child-lock-0.2.0a8.zip` on Windows, `shasum -a 256 qidi-q2-child-lock-0.2.0a8.zip` on macOS or `sha256sum qidi-q2-child-lock-0.2.0a8.zip` on Linux. A checksum detects changes. Verify the source of the package separately.

## 2. Try the offline preview

Choose **1**. Answer **y** for a simulated STOP or press Enter for the standard version. Tap the small lock to create a temporary four-digit PIN. Tap it again to unlock. Try the printing, paused, missing-data and fault scenes. Close the window to discard the demo PIN. Nothing is sent to the printer.

## 3. Connect only to your own Q2

Use its LAN IP address or DNS name. The default SSH username is `mks` and the default port is 22. Check your printer's actual settings first. Verify the SSH host key through a trusted channel before adding it to your known hosts with an ordinary SSH session. The launcher refuses unknown or changed host keys. Never disable verification to work around an error.

Remote actions require SSH and sudo on the Q2. OpenSSH may prompt twice for login, followed by sudo on the printer. Enter credentials only at the terminal prompts. The launcher uses a temporary private transfer file, checks its SHA-256 digest and unpacks into a private temporary directory. A disconnected transfer may leave a temporary package under `/tmp`. The bundle contains only public program files and templates. Keep diagnostic output private.

| Menu | Action |
|---|---|
| 2 · Diagnose | Read metadata without opening the touchscreen or display. No installed files or service changes. |
| 3 · Check | On a supervised cold, idle Q2, query input capabilities and DRM access. The cursor fallback uses TEST_ONLY. No touch capture or visible image. |
| 4 · Install | Choose the variant. Repeat the checks, copy the files and verify their contents and disabled service state. |
| 5 · Remove | Delete the managed installation and its PIN verifier and profile. |

Prevent remote starts before checking, installing or removing. These actions require explicit confirmation in the launcher. They reject active printing, pauses, stale status, active heater targets and temperatures at or above 40 °C. Wait for the printer to reach Idle. Never force it into this state or change printer thresholds. No launcher starts a print, writes firmware or enables the service.

### Command-line examples

Run from the extracted folder. Substitute your own Q2 address for `q2.local`. Windows users can substitute `python` or `py -3` for `python3`. The OS launchers accept the same arguments following the script name.

```sh
python3 desktop/setup_q2.py preview --with-stop
python3 desktop/setup_q2.py diagnose --host q2.local
python3 desktop/setup_q2.py check --host q2.local
```

Choose **one** installation command after the checks pass.

```sh
python3 desktop/setup_q2.py install --host q2.local
python3 desktop/setup_q2.py install --host q2.local --with-stop
```

The standard install leaves the profile absent. The STOP install places an **unqualified** preset in `/etc/qidi-child-lock/profile.json`. Both omit the PIN and leave the unit inactive and disabled. A successful installation says nothing about display visibility, physical STOP delivery or input calibration. Do not copy qualification flags from another printer. Read [hardware checks](README.md#physical-qualification-checklist) before doing any further work. Never test a stop on an active print.

## Interpreting STOP

The STOP preset starts in cold-idle mode, so it cannot show the button. In continuous mode the button appears only with a current printing status. A pause, a fault or missing telemetry hides it and cancels an unfinished gesture. The guard can still capture the touchscreen without a visible STOP. Do not rely on this control for emergency access.

Hold one finger inside the button until the ring fills. Releasing early, leaving the button or adding a second contact cancels the hold. Sliding back in cannot resume it. A completed hold sends at most one request. The cooperative panel demonstration has a separate host-owned STOP that stays immediate. The overlay never changes a native control's timing.

- **Имитация** (simulated) appears in the PC preview. No request was sent.
- **Отправляем…** (sending) means one local request is pending. Repeated taps during that request do not create more requests.
- **Запрос принят** (accepted) means Moonraker replied successfully. Verify the physical machine independently.
- **Нет ответа** (no acknowledgement) means the result is unknown. A delayed request may still take effect. Use independent emergency controls when needed. The guard never retries automatically.

## Remove or change variants

No in-place overwrite is attempted. Removal deletes the local PIN verifier and hardware profile. Preserve private settings securely before removal if required. To change variants, remove the existing managed installation first, then repeat the compatibility checks and select the other variant. Requalify before enabling.

```sh
python3 desktop/setup_q2.py remove --host q2.local
```

If SSH is unavailable or the launcher refuses an active state, use the [recovery procedure](README.md#recovery-and-removal) from a trusted local administrative session. No command in this installer resets the printer.

## Troubleshooting

| Message | What to check |
|---|---|
| Python or Tk unavailable | Install Python with Tk. Check `python3 -m tkinter` or `python -m tkinter`. |
| Host key verification failed | Verify the physical device and its fingerprint independently. |
| Ineligible printer state | Wait for natural cooldown and Idle. Check Moonraker and all heater readings. |
| Already exists | Review the existing installation. No files are overwritten. |
| No compatible plane or denied DRM access | Stop at diagnosis. Keep the vendor client running. |
| Installed, inactive | Expected result. The physical screen remains under stock control. |
