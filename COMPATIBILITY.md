# QIDI Q2 compatibility

**No Q2 firmware has been qualified for continuous use with [the current version of Child Lock](VERSION).** The 0.6.2 display fixes were observed during a cold boot on one Q2. Both screen variants capture all touchscreen input, including taps intended for the stock emergency controls. Keep the service disabled on unverified hardware.

## Physical observations

Each row describes only the device and test recorded in its source. Unknown fields were left unreported in the original evidence.

| Model | Q2 firmware | Linux kernel | Child Lock | Screen variant | Date | Observation and source |
|---|---|---|---|---|---|---|
| QIDI Q2 | 01.01.02.01 | Unknown | Early build, revision unknown | Unknown | 2026-12-12 to 2026-12-13 | [Initial checks](QUALIFICATION.md#evidence-by-version) recorded passive PIN input, visible output and status samples roughly one second apart. Exclusive capture was outside the test. |
| QIDI Q2 | Unknown | Unknown | 0.2.0a7, exact installed revision unknown | With STOP | 2026-12-13 | [Supervised trial](QUALIFICATION.md#evidence-by-version) covered cold-idle capture, PIN release, overlay STOP and continuous service startup on a stationary printer. Active printing and reboot persistence remain unverified. |
| QIDI Q2 | Unknown | Unknown | 0.6.1 development build, exact revision unknown | Unknown | 2026-12-14 | The owner reported successful startup after testing the guided setup. Operation during printing and emergency controls were outside this report. |
| QIDI Q2 | 01.01.02.01 | 5.10.160 | 0.6.2 display code (`d73de68`) | With STOP | 2026-12-29 | [Cold boot](QUALIFICATION.md#evidence-by-version) showed initialization followed by standby. No Busy or No printer data message appeared in 597 sampled frames. The release installer, active printing and STOP delivery were outside this trial. |

The [stock panel investigation](QUALIFICATION.md#cooperative-panel-trial--2026-12-13) found that the Q2 on 01.01.02.01 reads the touch device directly. Immediate access to the stock emergency actions during exclusive capture remains unverified. From 0.2.0a8 onward, the overlay STOP appears only while printing. The earlier cold-idle trial cannot validate this behavior.

## Offline checks and simulations

Firmware and kernel values below are test inputs. A simulated version change exercises the comparison logic without installing firmware or connecting to a Q2.

| Model or environment | Q2 firmware | Linux kernel | Child Lock | Screen variant | Date | Check and source |
|---|---|---|---|---|---|---|
| Simulated Q2 on WSL | — | — | 0.2.0a8 | With STOP | 2026-12-14 | [Input, display and HTTP simulations](QUALIFICATION.md#evidence-by-version) covered PIN entry, cancellation and STOP feedback. |
| Desktop replay | — | — | 0.3.0 | Standard and with STOP | 2026-12-14 | [Print screen replay](QUALIFICATION.md#evidence-by-version) rendered 121 recorded samples in four layouts. |
| Windows x64 and Linux | — | — | 0.4.0 | Installer | 2026-12-14 | [Setup checks](QUALIFICATION.md#evidence-by-version) used a local SSH fixture and tested startup, settings and errors. |
| Simulated Q2 on Linux | — | — | 0.5.0 | Installer | 2026-12-14 | [Maintenance tests](desktop/test_maintenance.py) covered replacement, rollback and recovery with a temporary filesystem and simulated services. |
| Simulated Q2 | 01.01.02.01 | 5.10.160 | 0.5.0 | Diagnostic report | 2026-12-14 | [Diagnostic tests](desktop/test_diagnostics.py) supplied device and system information to the report generator. |
| Simulated Q2 | 01.01.02.01 → 01.01.03.04 | 5.10.160 | 0.5.0 | With STOP saved in preferences | 2026-12-14 | [Firmware preparation tests](desktop/test_firmware.py) exercised encrypted backup and comparison with a changed firmware value. |
| Desktop and simulated Q2 | — | — | 0.6.0 | Standard and with STOP | 2026-12-14 | [Bilingual screen tests](tests/test_languages.py) covered both layouts and PIN entry. [Maintenance tests](desktop/test_maintenance.py) covered the language preference across update and rollback. |
| Windows x64 and simulated Q2 on Linux | — | — | 0.6.1 | Standard and with STOP | 2026-12-14 | [Setup](desktop/test_installer.py), [startup](desktop/test_firmware.py) and [guided checks](desktop/test_qualification.py) cover PIN detection, cold Ready, startup selection and panel prompts. Separate isolated runs exercised fresh installation, upgrades from 0.3.0 through 0.6.0, different and identical 0.6.1 builds, and rollback. |

The [research notes](RESEARCH.md) also mention Q2 firmware 01.01.02.03 in another project's documentation. That observation provides no Child Lock test result.

## Checking another device or firmware

1. Save a [diagnostic report](INSTALL.md#diagnostic-report) and record the model, firmware, kernel, exact Child Lock build, screen variant and date. Remove private information before sharing evidence.
2. Follow the [physical checklist](README.md#physical-qualification-checklist) under supervision. Record what you observed, which checks failed or remain open and a link to the test record. A successful software probe alone cannot verify touch calibration, panel visibility or emergency access.
3. Repeat the checks after firmware or hardware changes, even if the version string stays the same. See [firmware preparation](INSTALL.md#prepare-for-a-q2-firmware-change) for how to save preferences and disable Child Lock.
