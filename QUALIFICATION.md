# Safety review and qualification record

2026-12-12 · [Issue #2](https://github.com/MyrZiKus/qidi-q2-child-lock/issues/2) · [PR #1](https://github.com/MyrZiKus/qidi-q2-child-lock/pull/1)

**No qualified Q2 deployment.** Cold idle remains the default. The observed Q2 lacks verified stock emergency routing under exclusive capture. No test here establishes safe continuous operation during an actual print.

## Evidence by version

| Record date | Version and environment | Observations and limits |
|---|---|---|
| 2026-12-12 to 2026-12-13 | Initial Q2 checks, firmware 01.01.02.01 | Early observations included passive PIN input, visible output and telemetry intervals near one second. Those checks did not exercise exclusive capture. |
| 2026-12-13 | 0.2.0a7, physical Q2, [recorded in 9aeb463](https://github.com/MyrZiKus/qidi-q2-child-lock/commit/9aeb463) | The README reports supervised cold-idle capture, PIN release and overlay STOP, plus continuous service startup on a stationary printer. The record does not establish the exact installed revision or active-print behavior. |
| 2026-12-14 | 0.2.0a8, WSL Linux, Python 3.12, simulated input, display and HTTP | Regression tests cover the PIN and STOP overlap, changes to auto-lock settings, live telemetry and feedback during draining, cancellation outside printing and fresh presses on resume. No printer connection, deployment or real STOP request. |
| 2026-12-14 | 0.3.0, desktop replay and offline tests | Rendered 121 previously recorded samples in four layouts. Tested missing and delayed metadata, repeat jobs, pause, midnight rollover and malformed fields with synthetic inputs. No physical panel or live print validation of this build. |
| 2026-12-14 | 0.4.0, Windows x64 and Linux offline tests | Checked Russian and English UI, native Tk with mocked confirmation, EXE startup, SSH negotiation against a local test fixture, inactive settings and error paths. No connection to a Q2 or physical hardware qualification. |
| 2026-12-14 | 0.5.0, simulated Linux installation | Updated files from `7c0ba9a` and restored all 16 program files with configuration unchanged. Exercised damaged backups, write and reload failures, and interrupted replacement on a temporary filesystem. Hardware checks and service control were simulated. No firmware changes or physical Q2 trials. |
| 2026-12-14 | 0.5.0, rollback regression fixtures | Verified exact profile and configuration recovery after late failures and interruptions, changes to the managed module list, preservation of a changed PIN across rollback, and refusal to toggle back to the newer version. |
| 2026-12-14 | 0.5.0, diagnostic fixtures | Simulated changed firmware, missing files, untrusted settings, damaged and pending backups, and unavailable system services. Checked both report languages and filtering of non-report data. No live firmware update or physical Q2 connection. |
| 2026-12-14 | 0.5.0, firmware preparation fixtures | Exercised encrypted preference backup and verification on Windows. Simulated stopped and active guard states, changed preferences, lost idle, incomplete shutdown and profile reset on Linux. No Q2, physical panel or firmware changes. |
| 2026-12-14 | 0.6.0, offline Windows and Linux | Checked Russian and English frames, PIN and STOP timing, language fallback and diagnostics. In a temporary filesystem, upgraded from `aee9788`, selected English, rolled back with 0.6.0, removed with the 0.5.0 script and installed 0.6.0 again. Privilege checks, system services and hardware probes were simulated. No physical Q2 trial. |
| 2026-12-29 | 0.6.2 display code, offline replay | Of 20 recorded Q2 print timestamps, the old reader accepted 8 and the corrected reader accepted 20. Simulated startup tests covered the one-sample Busy transition, sustained activity, fresh temperatures, expiry and priority states. |
| 2026-12-29 | Physical Q2, firmware 01.01.02.01, display module from `d73de68` | Updated the display module on an existing installation. Sampled the locked overlay from 30.35 to 110.02 seconds after power-on. The 597 readable frames showed initialization (152) and standby (445). At 59 seconds, Klipper briefly reported activity while the job remained in standby. All seven frames sampled during that second retained standby. Earlier frames were unavailable. This check covered one cold boot with both fixes. It did not exercise the release installer, active printing or STOP delivery. |

The printing-only STOP in 0.2.0a8 cannot be qualified by earlier cold-idle tests. During a pause or loss of telemetry the guard may still suppress stock input with no overlay STOP. The sections below preserve the scope of earlier checks.

## Product requirement revised 2026-12-13

The stock Q2 must support the lock without an extra physical emergency button. Check that the existing emergency controls remain immediately accessible without PIN entry. The current exclusive input driver cannot demonstrate this. Version 0.2.0a4 removed the hardware-specific field and checked `emergency_route_verified` in all capture modes. Version 0.2.0a7 introduced the [experimental continuous opt-in](ARCHITECTURE.md#optional-software-stop). An earlier profile with obsolete fields is rejected before the input owner starts.

## Cooperative panel trial · 2026-12-13

The offline panel exercises blocking unload, move and cancel actions while the host handles its simulated STOP directly. Testing a software callback does not validate physical emergency access. A stock Q2 on 01.01.02.01 reads the Goodix event node directly. No supported application callback for this guard was identified. The Linux [exclusive grab](https://docs.kernel.org/driver-api/input.html#c.input_grab_device) cannot reserve just one control for another reader. The cooperative panel library therefore remains disconnected from the vendor UI. Do not qualify the exclusive daemon from these results.

## Hazards and design options

A child may tap repeatedly, drag, use multiple fingers, hold a contact across an unlock or touch the screen while a remote job starts. Adults must still see machine state, faults and emergency controls. The keypad is an accidental-input barrier. Anyone with administrative access can reset the verifier. Keep children physically separated from the machine.

1. Prefer a vendor-supported lock if it consumes unintended touches while preserving status, warnings and emergency actions. Investigate menus on the exact build. Strings in a client binary cannot demonstrate this behavior.
2. The current full-screen overlay and exclusive grab hide and suppress the panel. They cannot preserve access to a touchscreen emergency action. A transparent hole in the overlay cannot route a physical touch through EVIOCGRAB. A special PIN-free software button would still depend on a working daemon. Do not emulate or forward emergency taps.
3. A future design must keep the stock emergency actions reachable without entering a PIN. Investigate vendor routing first. If that cannot be demonstrated, do not enable exclusive capture for active states. A separate physical guard also requires testing for accidental activation, removal and emergency access.
4. The standard screen presents progress and temperatures without printer controls. The optional STOP preset adds one software emergency action. The continuous reader displays timestamped job and temperature data with explicit fault and missing-data states. Stock warnings still require physical validation. No remote-control integration is changed.

## Blocking-operation audit

| Operation | Failure concern | Response |
|---|---|---|
| Preparation, config and DRM ownership checks | Stale permission before grab | Prepare first. Recheck the profile, current settings, shutdown flag and sample age before acquisition. The input owner independently checks age. |
| EVIOCGRAB, slot snapshots, reads and release | Device I/O stalls | Private process owns evdev. The timer is armed before capture and disarmed after release. IPC failure closes the connection and requests process termination. |
| Rendering, framebuffer write, SETPLANE, plane checks | Main loop may be unable to poll | The independent timer keeps running. Late work cannot renew an expired sample. Check age around rendering and before using late results. |
| PIN hashing and application logging | CPU starvation or blocked output | Background verification with a four-second deadline. Check age before accepting the result. No PIN computation or logging in the input owner. Release before reporting a safety fault. |
| Moonraker query | Slow or partial answer | Continuous mode reads the latest display value without waiting. The cold-idle daemon waits up to 250 ms, capped by remaining clearance. Cold trials use a separate veto reader. The offline trial has no reader. Discard delayed results and refuse malformed data. |
| Normal drain and RMFB | New touch during removal, blocked driver | Require quiet, contacts up and empty queue, then remove the plane, check age and contacts again. The owner timer continues throughout removal. |
| Fault cleanup, crash or stalled watchdog | DRM cleanup can block | Request input release before cleanup. On controller death the private socket closes. If the manager hangs, sample expiry ends the owner independently. A stalled display may remain visible. |

## Recovery target and limits

The software expiry is **650 ms from the last accepted policy timestamp (local heartbeat or cold-idle Klipper sample)**, including IPC delay. The bench acceptance target is **at most 1,000 ms from that sample to loss of exclusive input ownership** for every induced manager stall under normal scheduling. Record the worst latency, not just the mean. Record stock image restoration and the first benign touch accepted by the stock client separately. A released descriptor does not prove that the correct screen is visible or usable.

The 1,000 ms criterion is a project test threshold. It is not a guaranteed emergency response time. Polling permits a race with external activity. Sampling delay, stale underlying sensor values, CPU starvation, suspend, uninterruptible kernel waits and driver faults can invalidate timing assumptions. Forced release can leave a finger down or a stale keypad in front of live stock controls. Stop testing if this occurs. Keep hands away, use an independent safety path if needed and verify the stock view before further touches. Failure of any gate blocks qualification.

## Offline evidence

Linux x86_64 under WSL, Python 3.12.3. Commands from the repository root with pytest and Ruff available in the development environment.

```sh
python -m pytest -q -s --tb=short
ruff check src tests demo
ruff format --check src tests demo
for file in scripts/*; do sh -n "$file" || exit 1; done
```

- **141 tests passed** in the recorded run. The review findings on exit status and DRM authorization are covered in `tests/test_linux.py`. Cancellation and soft timeout return distinct statuses. A denied or unsupported DRM query prevents capture. A failed presentation releases it.
- `tests/test_owner.py` uses real Linux processes, sockets and timers. A temporary file lock stands in for evdev. During deliberate stalls, the test observed descriptor release by 683 ms for presentation, 679 ms for removal, 671 ms for rendering and 669 ms for PIN verification. These observations include the parent's wait for child exit. They are individual observations on the development host. A clean archive rerun passed the same 141 tests and observed 672, 690, 686 and 667 ms respectively. The worst observation across these two runs was 690 ms.
- Fake clocks and status objects cover stale work, pauses, printing, heating, hot cooldown, telemetry loss and draining. Other tests cover process termination, startup cancellation, contact-at-deadline and configuration failure. No heater, motor, real display, kernel touchscreen or real emergency control was exercised.
- An isolated staging run checked the installed launcher, systemd unit syntax, rollback, collision refusal and removal using temporary destinations and simulated privilege, service control and preflight. It did not start a system service. The desktop preview was also exercised with five synthetic scenes on Windows.

## Offline lock screen checks, 2026-12-13

155 tests passed under WSL with Python 3.12 and pytest 8.4.2. The simulated event stream checks the hidden keypad, opening batch, timeout, reset and recovery when the renderer or verifier stalls. The desktop model covers six scenes. The small lock at the upper left is the only control on the resting screen. Tests cover taps on the former STOP and keypad opener regions, drags over the icon boundary and repeated taps after the keypad opens. These checks do not establish physical stop delivery or whether a child will notice the icon. That earlier build made only read-only telemetry requests and had no STOP action. Hardware eligibility is unchanged.

## Follow-up on query timing

On 2026-12-12, a read-only check on one Q2 running 01.01.02.01 found that consecutive loopback status samples were approximately one second apart. Even when the data is recent on arrival, a 650 ms permission cannot be renewed under these conditions. This observation does not establish timing on any other build. No firmware or service settings were changed.

Cold-idle mode requires a successful renewal before display preparation or touch capture. A synthetic cold-idle test pairs a favorable first response with a one-second wait. It checks refusal on manual, automatic, input-only and display-test paths. Separate cases check state changes before and after the grab. The updated Linux suite passed 146 tests using the commands above. Timing thresholds are unchanged. Keep this configuration disabled.

## Continuous policy tests, 2026-12-13

180 tests passed under WSL with Python 3.12 and pytest 8.4.2. The real service loop ran with a simulated touch owner, overlay, profile and unavailable status reader. Separate process tests used a temporary file lock in place of evdev and exercised both policies during presentation, removal, rendering and PIN stalls. Tests covered acquiring during printing, pause, completion and standby, boot locking with or without a reader, inactivity, a blocked reader, stale data and PIN editing across transitions. Ruff and shell syntax checks passed. Installation and removal ran under temporary paths with simulated preflight and service control.

A read-only Q2 response was rendered on the workstation. The observed state was standby. No active job was used, no physical controls were tested and no qualification flag was set on the printer. The separate heartbeat addresses the dependency on telemetry. It does not restore stock emergency access.

## PIN timing on ARM, 2026-12-13

One in-memory trial on a Q2 with Python 3.9.2 measured 794 ms for verification of an ephemeral PIN. This exceeded the 650 ms input lease. Rendering four frames in RAM took 24–58 ms per frame. No physical input or display was used for these measurements. The verifier now runs in a separate thread. Linux regression tests hold verification for 900 ms with a real input-owner subprocess and a file lock standing in for evdev. Incorrect input keeps the lock and correct input requests draining. A separate set of tests stalls the main loop itself during result polling to verify that the input lease still expires.

## Q2 cursor probe, 2026-12-13

One Q2 reported no legacy overlay, an occupied primary and an unused XR24 cursor above it. The suggested cursor size was 64 × 64. The driver accepted an atomic TEST_ONLY request for a private 480 × 272 framebuffer. The cursor was still unbound afterwards. [DRM cursor capabilities](https://docs.kernel.org/gpu/drm-uapi.html#drm-cap-cursor-width) describe a usable size, not a proof of fullscreen visibility. This test does not qualify input, visibility, warning delivery or emergency access. No output was committed. A second in-memory exercise on ARM with mock input and display kept renewing the lease during both incorrect and correct PIN attempts (876 and 901 ms, three renewals each).

## Gesture change in 0.2.0a6

The optional overlay STOP uses a two-second hold. Offline tests cover silent contacts, cancellation on release or exit, extra contacts, partial reports, pending releases, completion of a print, calibration, PIN entry and one request per hold. Requests use a fake transport. This does not qualify the overlay for physical use.

## Portable alpha and optional STOP

Offline checks cover first contact, held input, entry from outside the target, multiple contacts, PIN verification, release, calibration, denied or absent acknowledgement and a blocked worker. HTTP tests use fakes. The desktop preview never transmits commands. Installation tests use temporary Linux paths and mock system services. This offline test run involved no live STOP request, installation on a printer or physical macOS run. See the separate physical Q2 observations above.

## Trial timing revision, 2026-12-13

On a Windows computer a ten-second reader exercise with live Q2 GET responses produced 40 local ticks and 11 status samples. Clock origins were aligned for that timing exercise. It cannot certify absolute age on the printer. On a WSL2 virtual touchscreen, `local-test` suppressed six test contacts at a second evdev reader and returned input after the trial. The kernel handled the grab, while firmware profile and display were simulated. No HTTP requests occurred during the offline trial. These tests do not establish physical emergency access or safe printer operation.

## Physical checks for the current exclusive input driver

Each item requires owner permission and supervised testing. Begin with metadata only. Never conduct a capture trial on a busy, heating, cooling or paused printer. Do not create a dangerous state for verification.

- [ ] Record model, firmware, native lock behavior, cancel and emergency paths, stock client descriptors, touch routing and actual display ownership. Check for additional input sources and client changes.
- [ ] Verify that the lock preserves immediate access to the stock emergency controls without entering the PIN. A software button, a power switch or a profile flag cannot demonstrate that stock touches still reach their destination. Stop at diagnosis if the driver intercepts them.
- [ ] On a cold, idle bench verify overlay visibility, touch calibration, single and multi-contact behavior, clean release, physical UI restoration and absence of unintended taps. Test startup, cancellation, process death and safe recovery with supervision.
- [ ] Measure input ownership loss and actual UI recovery under representative load. Verify that no stock emergency action is ever intercepted. Record version, timing method and worst case. Restore and verify normal operation after each trial.
- [ ] Exercise active transitions, disconnected telemetry, errors and repeated remote starts on a simulator or safe dedicated test fixture. Verify visibility of progress, temperatures, warnings and all required controls, and continued remote operation.
- [ ] Review the evidence and design in a separate decision before any change to the production gate. This checklist grants no permission to enable active locking.
