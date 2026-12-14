# QIDI Q2 Child Lock · desktop installers

**Experimental alpha. Installation leaves the printer unlocked.** The computer launches the installer. The extension runs on the Q2 under Linux. Use the same extracted folder for preview, installation and removal. Keep a trusted offline copy for recovery.

Windows setup, the console menu, help, diagnostics and the Q2 screen support Russian and English. Type `ru` or `en` at the console menu to switch languages. The screen defaults to Russian independently of the desktop interface. The [current package](VERSION) includes an offline cooperative panel demo. Installing the Python files does not enable action filtering in the stock client. See [panel integration limits](ARCHITECTURE.md#cooperative-panel).

## Pick a variant

| Standard | With STOP |
|---|---|
| ![Silent status view](demo/printing.png) | ![Status view with STOP](demo/stop.png) |
| ![PIN entry](demo/keypad.png) | ![PIN entry with STOP](demo/stop-keypad.png) |
| Small lock at top left. No command to stop the printer. | During printing, hold the lower-left STOP for two seconds, including during PIN entry. |

The optional button requests [Moonraker emergency stop](https://moonraker.readthedocs.io/en/latest/external_api/printer/#emergency-stop). It can put Klipper in shutdown and ruin a print. Children can still trigger it by holding for two seconds. There is no additional confirmation or PIN. The two-second delay applies only to this optional software control. The button depends on the panel, guard and printer software. Both variants use the same exclusive input driver, which suppresses stock touchscreen actions. The installer leaves the service stopped. Windows setup offers optional startup after hardware checks. For the owner-approved continuous profile with overlay STOP, see [continuous locking](README.md#continuous-mode-and-hardware-limits).

## Windows setup

The Windows EXE is unsigned. Read the [Code signing policy](SIGNING.md) and [verify your download](RELEASING.md#verify-a-download). The installer shows the target and proposed changes before an operation. The initial focus is on **Cancel**. Closing this dialog or pressing Escape cancels the request.

The standalone `QidiChildLock-<version>-Windows.exe` includes Python, Tk and the SSH client for Windows x64. The source ZIP is separate. To use the GUI from source, install Python with Tk, run `python -m pip install "paramiko>=4,<6"` and open `Install-Windows.cmd`. Previews work without Paramiko.

1. Use **RU** or **EN** at the top right to change setup text. Use **Q2 screen language** under the preview to change the simulated panel. Switch between **Printing** and **Keypad** offline. Confirming **Install** applies the displayed language and variant.
2. Enter the printer hostname or IPv4 address, port and SSH username. Enter the SSH password or leave it empty to use an SSH agent or standard key files in `~/.ssh`. Use the agent for encrypted keys. Enter a separate sudo password if needed. The window reuses SSH and sudo passwords in memory for the same host, port and username. Editing any of these connection fields or closing the window clears the passwords. Host key checks still run on every connection. It requires sudo support without a terminal.
3. Use **Printer details** to inspect the system. The GUI checks the user's SSH `known_hosts` file. For a new host, compare the SHA-256 fingerprint with a trusted source before accepting it for this window. A key mismatch blocks the connection. The GUI never writes host keys to disk.
4. On a supervised, cold, idle printer with remote starts prevented, select **Check compatibility**. Review the report. Preflight cannot verify physical visibility, calibration or emergency access.
5. For a fresh install, optionally enter four digits twice in **Settings** and choose a timeout from 1 to 86,400 seconds. **Install** first runs a read-only check over SSH. If Child Lock is present, the report shows whether a PIN is set. Use [Update](#update-and-rollback) if files differ. Matching installations can use the saved PIN for startup and hardware checks. Only the PIN status is returned. For a new installation with a PIN, the confirmation dialog offers **Start and auto-lock when the Q2 boots**. The box is clear by default. Installation never starts the service immediately.
6. **Apply to existing installation** changes settings on a compatible managed installation with an inactive, disabled service. Blank PIN fields preserve the previous verifier. This operation preserves the auto-lock setting and screen variant. **Remove** stops the service and deletes the profile and PIN after confirmation. The same cold-idle requirements apply to both actions.
7. **Settings → Stop and disable** stops the guard and disables startup without resetting the profile. Check the stock screen. **Enable startup** uses the PIN already saved on the printer, requires matching program files and enables both startup and auto-lock. It ignores unsubmitted form edits. The service skips startup without a valid matching profile. Complete the [hardware checklist](README.md#physical-qualification-checklist) with owner approval before relying on startup. A new standard installation lacks a profile and the STOP template is unverified.

**Check compatibility**, **Install**, **Update**, **Test screen and touch**, **Enable startup**, **Apply to existing installation** and **Save preferences** accept Klipper `Ready` as well as `Idle`. Each check still requires fresh status, no print or pause, and all heaters off and below 40 °C. Standalone stop and disable, language changes, firmware preparation, rollback and removal still require `Idle`.

If setup offers **Set PIN**, fill in both fields and choose **Apply to existing installation**. The report offers the screen test when the service is inactive, a PIN is present and the profile needs checks. If printer state prevents writing settings, retry on the same target without retyping the form.

### Guided screen and touch checks

Choose **Test screen and touch** on the installation or update report, or under **Settings**. Use the matching installer with a saved PIN. If the guard is running, use **Stop and disable** first. An inactive guard may retain enabled startup. Keep an independent stop method and a second administrative SSH session available. Remain beside the cold, idle printer with remote starts prevented. Both trials block stock touchscreen controls for up to ten seconds each and have no STOP button. Keep hands away during transitions.

1. Check the target and firmware. Choose **Show targets**. Tap the center of each of the five crosses on the Q2, lifting your finger each time.
2. Verify that the stock screen returns and accepts a harmless tap. Choose **Show keypad**. Tap the highlighted keys **1 → 6 → 0**. Never enter your actual PIN here. Check restoration again.
3. Choose a mode only after confirming complete coverage, correct colors and clean touch recovery. Cold idle requires separate physical evidence that stock emergency controls remain accessible during exclusive capture. A touchscreen-only stop fails this condition. The experimental continuous option enables the overlay STOP even on a standard installation and requires explicit acceptance. It leaves stock routing and active-state checks unverified. Cancel if neither applies.

Only the final **Save profile** replaces the Q2 profile. PIN, delay, language, startup and auto-lock settings are unchanged. The wizard never starts the service. Enable startup separately if needed and supervise a PIN unlock at the next boot. On interruption, keep hands clear, verify stock recovery and inspect **Printer details** before rebooting. See the [full checklist](README.md#physical-qualification-checklist) for crash recovery and further tests.

### Language and preferences

To change just the screen language, select **Set language on Q2**. Use a supervised cold, idle printer with remote starts prevented, the service stopped and automatic startup disabled. Confirm the hostname and language. This preserves the PIN, timeout, auto-lock setting, calibration and STOP variant. The service stays off. The selected language takes effect on the next start. **Apply to existing installation** only changes PIN and delay.

Older versions use Russian. Update Child Lock before changing the language. Use setup 0.6.0 for rollback to 0.5.0. Rolling back to a Russian-only version removes the preference so its uninstaller can clean up the installation. Select English again after upgrading. Rollback between versions that support language selection keeps the preference. An invalid language preference falls back to Russian and is flagged in **Printer details**.

Leave the delay empty to keep the current value when changing only the PIN. A fresh installation defaults to 60 seconds. Leave both PIN fields empty to change only the delay.

If the SSH result is unknown, the operation may still finish on the printer. Leave the service off, wait and verify the files, service and PIN settings before retrying. If installation completed without settings, use **Apply to existing installation**. See [Update and rollback](#update-and-rollback) for existing installations.

To build the standalone EXE on Windows with Python 3.13 and Tk, run these commands from the extracted source root. The build performs a hidden startup test and writes a SHA-256 sidecar in `dist`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r desktop/requirements-build.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe desktop/build_windows.py
```

## 1. Prepare your computer for the console menu

Extract the ZIP first. Keep the subfolders together. Use Python 3.9 or later and the OpenSSH client. The interactive preview also needs Tk. No third-party Python packages are needed for normal use. Run the launcher as your regular computer user.

| Computer | Start the menu from the extracted directory | Check prerequisites |
|---|---|---|
| Windows | Run `.\Install-Windows.cmd --cli` in PowerShell | `python --version` or `py -3 --version`, then `ssh -V` |
| macOS | In Terminal run `sh Install-macOS.command` | `python3 --version`, `ssh -V` |
| Linux | In a terminal run `sh Install-Linux.sh` | `python3 --version`, `ssh -V` |

[Verify the download](RELEASING.md#verify-a-download) against the trusted SHA-256 checksums before opening the package.

## 2. Try the offline preview

Choose **1**, then enter `ru` or `en` for the screen. Answer **y** for a simulated STOP or press Enter for the standard version. Tap the small lock to create a temporary four-digit PIN. Tap it again to unlock. Try the printing, paused, missing-data and fault scenes. Close the window to discard the demo PIN. Nothing is sent to the printer.

## 3. Connect only to your own Q2

Use its LAN IP address or DNS name. The default SSH username is `mks` and the default port is 22. Check your printer's actual settings first. Verify the SSH host key through a trusted channel before adding it to your known hosts with an ordinary SSH session. The launcher refuses unknown or changed host keys. Never disable verification to work around an error.

Remote actions require SSH and sudo on the Q2. OpenSSH may prompt twice for login, followed by sudo on the printer. Enter credentials only at the terminal prompts. The launcher uses a temporary private transfer file, checks its SHA-256 digest and unpacks into a private temporary directory. A disconnected transfer may leave a temporary package under `/tmp`. The bundle contains only public program files and templates. Keep diagnostic output private.

| Menu | Action |
|---|---|
| 2 · Diagnose | Print the diagnostic report without opening the touchscreen or display. No installed files or service changes. |
| 3 · Check | On a supervised cold, idle Q2, query input capabilities and DRM access. The cursor fallback uses TEST_ONLY. No touch capture or visible image. |
| 4 · Install | Choose the variant. Repeat the checks, copy the files and verify their contents and disabled service state. |
| 5 · Remove | Delete the managed installation, PIN verifier, profile and local backups. |
| 6 · Update | Back up and replace the installed program with this package. |
| 7 · Roll back | Restore the previous program or recover an incomplete replacement. |
| 8 · Screen language | Set the Q2 screen language after confirmation. Requires an inactive, disabled service. |

Prevent remote starts before checking, installing, updating, rolling back or removing. These actions require explicit confirmation in the launcher. They reject active printing, pauses, stale status, active heater targets and temperatures at or above 40 °C. Check, install and update accept Ready or Idle. Rollback and removal require Idle. Never force a state or change printer thresholds. No launcher starts a print, writes firmware or enables the service.

### Command-line examples

Run from the extracted folder. Substitute your own Q2 address for `q2.local`. Windows users can substitute `python` or `py -3` for `python3`. The OS launchers accept the same arguments following the script name.

```sh
python3 desktop/setup_q2.py --language en --help
python3 desktop/setup_q2.py preview --with-stop --language en --screen-language en
python3 desktop/setup_q2.py diagnose --host q2.local
python3 desktop/setup_q2.py check --host q2.local
```

Choose **one** installation command after the checks pass.

```sh
python3 desktop/setup_q2.py install --host q2.local
python3 desktop/setup_q2.py install --host q2.local --with-stop --screen-language en
```

To change the language on an existing installation, run `python3 desktop/setup_q2.py language --host q2.local --screen-language en` under the same conditions as **Set language on Q2** above. Confirm with `LANGUAGE`.

The standard install leaves the profile absent. The STOP install places an **unqualified** preset in `/etc/qidi-child-lock/profile.json`. Both omit the PIN and leave the unit inactive and disabled. A successful installation says nothing about display visibility, physical STOP delivery or input calibration. Do not copy qualification flags from another printer. Read [hardware checks](README.md#physical-qualification-checklist) before doing any further work. Never test a stop on an active print.

## Interpreting STOP

The STOP preset starts in cold-idle mode, so it cannot show the button. In continuous mode the button appears only with a current printing status. A pause, a fault or missing telemetry hides it and cancels an unfinished gesture. The guard can still capture the touchscreen without a visible STOP. Do not rely on this control for emergency access.

Hold one finger inside the button until the ring fills. Releasing early, leaving the button or adding a second contact cancels the hold. Sliding back in cannot resume it. A completed hold sends at most one request. The cooperative panel demonstration has a separate host-owned STOP that stays immediate. The overlay never changes a native control's timing.

- **Имитация** (simulated) appears in the PC preview. No request was sent.
- **Отправляем…** (sending) means one local request is pending. Repeated taps during that request do not create more requests.
- **Запрос принят** (accepted) means Moonraker replied successfully. Verify the physical machine independently.
- **Нет ответа** (no acknowledgement) means the result is unknown. A delayed request may still take effect. Use independent emergency controls when needed. The guard never retries automatically.

## Diagnostic report

Select **Printer details** on Windows. The **Report** tab shows the result in Russian or English. Changing the language redraws the same result without reconnecting. Use **Save report** to write just the report to a UTF-8 text file. For Russian diagnostics use `python3 desktop/setup_q2.py diagnose --host q2.local --language ru`. The console defaults to English. SSH prompts and terminal banners may contain identifying information, so share only the report itself.

After a firmware update, compare **Q2 firmware** with **Profile firmware**. A mismatch requires fresh hardware checks. An unchanged version cannot rule out driver or client changes. The report accepts package versions with revision suffixes and hides address-like values. It omits usernames, SSH fingerprints, credentials, PIN data, job names and raw device strings.

Diagnostics uses the same temporary setup lock in `/run` as installation and updates, even on the first run after boot. If another operation holds the lock, wait for it to finish and try again.

- **Checks in progress** means the firmware matches but the profile still needs hardware checks. You can back up preferences before a firmware change. Complete qualification before enabling the service.
- **Program files** compares the installation with this package. Differences can indicate another version. An incomplete layout requires inspection before making changes.
- **Program backup** and **Pending replacement** describe the private copies on the printer. Validation checks the file list and checksum. Rollback still requires a supported layout, an inactive and disabled guard, cold idle and a successful probe.
- **Lock service** and **Startup** show separate systemd properties. An active unit cannot confirm a locked touchscreen. Moonraker and Klipper entries show service state only. The report never queries print data or triggers a hardware probe.

Use the installer for the shareable report. The standalone `scripts/diagnose.sh` remains a separate low-level tool whose raw output can include local paths.

## Prepare for a Q2 firmware change

The Windows wizard offers an optional preparation step for a managed installation. It never downloads, installs or rolls back Q2 firmware. The ordinary **Update** and **Roll back** buttons replace Child Lock files only.

1. Keep a trusted offline copy of the installer. Supervise a cold, idle printer and prevent remote starts. Enter connection details and open **Versions → Q2 firmware**. Review the current installation in **Printer details**. An active service alone cannot establish that the panel is locked.
2. Select **Back up and disable Child Lock** only when ready to leave the screen unlocked. Confirm the printer and action. Select a new `.q2lock` file on your computer and enter a separate passphrase of at least 12 characters twice. Keep the passphrase separately. Existing files are never overwritten.
3. Setup verifies that the encrypted file can be read back before requesting any service changes over the same SSH connection. The Q2 checks the saved preferences and environment again, checks for cold idle, stops and disables Child Lock, resets any existing profile to an unverified preset and checks that the stock client is running. It leaves the installed PIN and delay untouched.
4. Verify the stock panel image and touch response in person. If access or completion is uncertain, stop here and inspect the printer. An interrupted operation could leave the guard disabled. Keep supervising the printer.

The encrypted file uses scrypt and AES-256-GCM on the computer. It includes the delay, screen language and variant, previous auto-lock preference and a limited environment summary. It excludes the PIN, verifier, SSH identity, credentials, calibration and hardware approvals. The passphrase stays on the computer. This is separate from the diagnostic text report and from the program backup stored on the Q2.

### After the printer restarts

Run **Printer details** again. Choose **Compare backup** in the report to compare firmware, numeric kernel and Python versions, architecture, Goodix detection and display geometry. The comparison uses the report currently displayed. Choose the correct printer's file because the backup has no device identifier. Matching entries cannot establish that drivers, the stock client or emergency access are unchanged.

If the installation survived, inspect its settings and leave it disabled until the [hardware checklist](README.md#physical-qualification-checklist) is complete. Investigate partial installations before making changes. For a clean reinstall, **Versions → Q2 firmware → Load preferences** fills the delay, language and screen variant locally. Backups without a language field use Russian. Load backups containing the English preference with 0.6.0 or later. Supply a new PIN, check compatibility and confirm installation separately. The saved auto-lock preference is informational. Activation and auto-lock require separate deliberate steps.

## Update and rollback

On a supervised cold, idle Q2, prevent remote starts. **Connection → Save preferences** writes and verifies a new encrypted `.q2lock` file without changing printer settings or stopping the guard. Use a separate passphrase of at least 12 characters. The file has the same contents as the [firmware backup](#prepare-for-a-q2-firmware-change), excluding the PIN.

Choose **Update** from Connection, an existing installation report or Versions. Windows setup can stop a recognized guard and disable startup after confirmation. If the guard is running, **Check compatibility** reports the installation and defers the hardware probe until the update stops the guard. The update dialog inherits the startup selection from a failed installation attempt in this window. A mixed checkbox keeps the current Q2 startup and auto-lock settings. Selecting it requests startup and auto-lock with the PIN already saved on the Q2. Clearing it stops the guard and disables startup. These choices also apply when files match, preserving calibration and the existing backup. If setup stops the service to change settings, the screen stays unlocked until the service starts again. Inspect the stock panel and service state.

For **Roll back** in Versions or console operations **6** and **7**, stop and disable the service first. Replacement requires a successful probe. The service stays stopped even when startup is enabled. A verified profile is required at boot. The installer tracks managed Python modules in `.managed` and supports additions and removals. An empty marker denotes the original module list. Unrecognized Python files block replacement.

**Update** installs the program from the supplied package. It does not check for a newer release online or compare release numbers. Identical program files leave the profile and any existing backup untouched.

**Roll back** restores the last program, its module list and the previous profile format, including calibration and plane ID. A successful rollback consumes the backup. A second attempt cannot reinstall the newer version. The private root-owned copy under `/opt/qidi-child-lock/.previous.json` includes the old configuration without the PIN salt or verifier. The installer verifies SHA-256 and the saved file list. Backups from the earlier program-only draft lack the required profile and are rejected.

Updates require compatible settings and reset calibration and approvals. Rollback projects the current PIN verifier, delay and auto-lock preference onto the saved configuration, using the supported v1 fields. If those fields cannot be safely transferred, rollback stops. It clears hardware approvals and continuous-mode opt-in in the saved profile. Repeat the [hardware checklist](README.md#physical-qualification-checklist) before activating with the owner's approval.

On failure, setup restores the exact original program, module list and profile. An update leaves the live configuration untouched. A rollback keeps the exact current configuration, including its verifier, in the private `.pending.json` journal until commit or recovery. After an interruption **Roll back** first restores the state before that operation. Settings changes are blocked while recovery is pending. Leave the service disabled if recovery fails. Never edit a backup to bypass validation. Removal deletes both copies.

These backups only cover Child Lock. A Q2 firmware change could remove the program and backups or invalidate hardware compatibility. A changed firmware package version blocks capture with an old profile on startup. Recheck the printer after any firmware change, even if the package version looks unchanged.

## Remove or change variants

Fresh installation refuses existing files. Removal deletes the local PIN verifier, hardware profile and backups. Preserve private settings securely before removal if required. To change variants, remove the existing managed installation first, then repeat the compatibility checks and select the other variant. Requalify before enabling.

```sh
python3 desktop/setup_q2.py remove --host q2.local
```

If SSH is unavailable or the launcher refuses an active state, use the [recovery procedure](README.md#recovery-and-removal) from a trusted local administrative session. No command in this installer resets the printer.

## Troubleshooting

| Message | What to check |
|---|---|
| Python or Tk unavailable | Install Python with Tk. Check `python3 -m tkinter` or `python -m tkinter`. |
| Host key verification failed | Verify the physical device and its fingerprint independently. |
| Ineligible printer state | Wait for natural cooldown and the state required by the operation. Check Moonraker and all heater readings. |
| Already exists | Review the existing installation. No files are overwritten. |
| No compatible plane or denied DRM access | Stop at diagnosis. Keep the vendor client running. |
| Installed, inactive | Expected result. The physical screen remains under stock control. |
