# Changelog

## 0.6.2 (Experimental)

- Fixed false “No printer data” warnings caused by a clock mismatch. The display reader now checks timestamps against the same raw monotonic clock as Q2 Klipper. It still rejects future timestamps and expires readings after four seconds. [PR #15](https://github.com/MyrZiKus/qidi-q2-child-lock/pull/15)
- Fixed a brief “Busy” flash during startup. For the first 60 seconds, a single activity report during standby keeps the standby label and updates temperatures. A second consecutive report confirms “Busy”. Printing, pause, heating, cooling, faults and data loss still appear immediately. [PR #16](https://github.com/MyrZiKus/qidi-q2-child-lock/pull/16)

## 0.6.1 (Experimental)

- Compatibility checks, installation, updates, guided screen and touch checks, startup enablement, PIN and delay changes and preference backups accept a cold Q2 in `Ready` without waiting for the Klipper idle timeout.
- Windows setup honors explicit startup changes even when program files match. It offers installation on an empty Q2 and chooses PIN setup or screen checks from the resulting printer state.
- Windows setup checks for an existing installation before showing the fresh-install dialog. It reports whether a PIN is set and offers actions that keep the saved PIN.
- Added guided Windows checks for touch calibration, keypad accuracy and stock panel restoration. The owner chooses the lock mode before saving the profile. Setup leaves the service stopped and preserves startup settings.
- Windows updates carry the startup choice over from installation. Without an override, updates retain the Q2 startup and auto-lock settings. SSH and sudo passwords are reused only within the same window and connection target.
- Added **Update** and **Save preferences** to Windows setup and existing installation reports. A confirmed Windows update can stop and disable a recognized guard. Saving encrypted preferences alone leaves the guard unchanged.
- Added optional startup and auto-lock for PIN-protected installations, plus startup controls under **Settings**. Boot skips unverified profiles. Installation never starts the guard immediately.
- Added a Windows icon and setup file properties. The build checks the embedded product, version, original filename and icon. The EXE remains unsigned. See the [Code signing policy](SIGNING.md).
- Replaced the Windows operation prompt with a Russian or English confirmation dialog. Check the target, screen settings and PIN change before connecting. Cancel is selected initially.

## 0.6.0 (Experimental)

- Added Russian and English Q2 screens, including startup, print estimates, PIN entry and STOP feedback. Filenames and printer messages retain their original language.
- Choose the screen language independently of Windows setup, the console or the offline demo. Menu option 8 changes only the language on an inactive installation.
- Diagnostics recommends setting the screen language again when the preference is invalid. The screen defaults to Russian.
- Rollback to 0.5.0 removes the language preference so the older uninstaller can fully remove Child Lock. Select English again after upgrading. Rollback between versions with language support preserves the preference.
- Encrypted backups can carry the English preference. Use 0.6.0 or later to open those backups. Older backups default to Russian.

## 0.5.0 (Development milestone)

**Experimental.** All checks for this version used desktop tools or simulated printer environments. See [compatibility](COMPATIBILITY.md) for the limits of earlier Q2 trials.

### Update and recovery

- Windows setup and the console menu can replace the installed program from a local package and roll back once. Both operations require a stopped, disabled service and leave it off.
- Setup tracks changes to the managed Python modules and preserves the previous program, profile and configuration format. A failed replacement restores the original profile, including its calibration. After an interruption, use **Roll back** to recover the previous state.
- A successful update with changed files resets calibration and hardware approvals. A deliberate rollback restores the old calibration, carries over compatible PIN and timeout settings and clears hardware approvals. It consumes the backup.

### Diagnostics and Q2 firmware changes

- Added a diagnostic report for the printer environment, files, service state and backups. Windows setup can save it in Russian or English. The console prints it in English.
- Diagnostics now distinguish unfinished hardware checks from a damaged installation, recognize supported firmware version suffixes and share the maintenance lock with other operations.
- Windows setup can save an encrypted `.q2lock` file before disabling Child Lock. Choose a new filename and keep the passphrase separately. After a Q2 firmware change, compare a fresh report with the saved environment. A clean reinstall can reuse the screen choice and delay. Set a new PIN and repeat hardware checks.
- Setup leaves Q2 firmware changes to the owner. See the [preparation and recovery instructions](INSTALL.md#prepare-for-a-q2-firmware-change).

### Packaging and documentation

- Added a shared [version number](VERSION) and [build instructions](RELEASING.md) for the source ZIP, unsigned Windows x64 executable and SHA-256 checksums.
- Added a [Russian user guide](README.ru.md) and a [firmware compatibility table](COMPATIBILITY.md).

## Earlier development milestones

These entries describe work recorded in the [qualification log](QUALIFICATION.md#evidence-by-version). The version labels identify development milestones without implying a public release date.

### 0.4.0

- Added Windows setup in Russian and English with offline previews, SSH host verification, a compatibility probe, inactive installation, settings and removal.
- A blank delay field preserves the existing timeout when changing a PIN. Setup supports standard SSH key files and reports an uncertain outcome if the connection times out.

### 0.3.0

- Added the filename, layer counts, progress, time left, expected local finish and heater readings to the print screen. PIN entry keeps key job information visible.
- Improved handling of malformed progress values, printer restarts, stale fault messages and brief gaps in telemetry.

### 0.2.0a8

- Restricted overlay STOP to a current printing state. Losing that state cancels an unfinished hold. A resumed job requires a fresh press.
- Improved startup and STOP feedback. Turning off automatic locking preserves the current lock.

### 0.2.0a7

- Introduced the experimental continuous profile with optional overlay STOP. The recorded supervised trials took place on a stationary Q2. Later versions changed when the button appears.
