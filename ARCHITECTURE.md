# Architecture and failure model

## Boundaries

The foreground manager owns DRM, PIN processing and the local input lease. The continuous status reader has no handle to the input owner. A dedicated [input process](src/qidi_child_lock/owner.py) opens the only guard-side evdev descriptor and communicates over a private Unix socket pair. It starts with a fresh interpreter, without inherited DRM or evdev descriptors. A directory lock prevents overlapping trials and daemon sessions. Only a local root client can use the Unix `SOCK_SEQPACKET` socket under `/run/qidi-child-lock`. It accepts `status`, `lock` and `unlock`. Config commands update a private file atomically. There is no network listener. The default variant only issues GET requests to loopback port 7125 for printer status and file metadata. The opt-in STOP variant adds one fixed POST on the same local port.

The service needs device and configuration access. It runs as root under systemd with a read-only system view, private temporary directory, disabled core dumps and no automatic restart. It has no dependency that starts or stops another printer service. Startup has a ten-second timeout. The daemon signals readiness after it opens its control socket, then sends event-loop heartbeats to the two-second systemd watchdog. The separate ten-second trial uses a process alarm. Scheduling delays, uninterruptible kernel operations and broken device drivers can delay recovery.

## Lifecycle

| State | Entry | Exit |
|---|---|---|
| Open | Startup or release | Observe without grabbing. Reset the monotonic timer on input. A manual request or enabled inactivity timer can attempt acquisition. |
| Acquiring | Policy clearance and at least 250 ms quiet | Allocate a private buffer if needed. Reject stale preparation, queued events or active contacts. Grab, recheck, present the overlay and check safety again. Roll back on failure. |
| Locked | Verified profile and valid PIN verifier | A tap on the upper-left lock reveals the keypad. The opening batch cannot enter digits. Clear and backspace edit the entry. An incorrect PIN clears the entry. After 15 seconds without a key the keypad hides and partial digits are discarded. A correct PIN, SSH unlock or verifier replacement requests draining. Changing the inactivity timeout or toggling automatic locking preserves the current session. |
| Test | Supervised `poc` or `display-test` | The first captures input only. The second additionally displays the keypad. A separate local-test displays the keypad on qualified continuous profiles without querying Moonraker. Trials ignore PIN input. The alarm starts before acquisition, with early drain and release inside ten seconds. |
| Draining | Normal unlock | Discard ordinary taps. Keep displaying current telemetry and processing the optional printing STOP while the overlay is visible. Wait for 250 ms quiet, complete reports, empty queue, BTN_TOUCH up and all tracking IDs inactive. Remove the overlay while holding the grab. Recheck for contacts before ungrabbing. |
| Forced release | Lost permission, invalid input, device or application fault | Release input first, then clean up display resources. An independent timer expires even when the manager cannot run. A cold-idle telemetry refusal returns to open. Continuous status loss changes only the display. Fatal I/O and malformed configuration terminate the service. |

The process revalidates the profile, current settings and shutdown flag immediately before grabbing. An ordinary contact during acquisition cancels the attempt and resets inactivity. The daemon keeps running. A trial that loses safety clearance exits with a failure status.

The input queue preserves all complete taps across reads. Each loop verifies at most one PIN, keeping later reports queued for the next safety check. Events left after a correct entry are consumed during draining. The frame parser follows slot selection across reports and seeds X/Y from kernel slot state because evdev can suppress unchanged coordinates. It rejects multi-contact taps, ignores off-key releases and abandons a desynchronized stream. Nothing is replayed to the stock application. A signal requests orderly exit with bounded draining for the daemon. The trial exits promptly on termination. An error, forced stop or SIGKILL can bypass draining. There is also no atomic Linux operation combining the last contact query and ungrab. Absolute zero residual events under abrupt failure cannot be promised. Check this physically with harmless screen areas.

## Input recovery independent of the UI

The fourth digit starts a single background PIN check with a private verifier snapshot. The main loop displays CHECKING and keeps renewing the input lease. The worker has no device handles or permission to renew. The main loop checks the result after validating the lease. Closing a session or requesting unlock detaches the pending result. Later contacts remain ordered and are drained after a correct PIN. A four-second verification timeout, worker error or backlog beyond 4,096 events follows the ordinary fault release path. The 650 ms input timer stays in effect throughout.

A grab requires a monotonic timestamp from the selected policy. The input process arms a real-time [interval timer](https://man7.org/linux/man-pages/man2/setitimer.2.html) before EVIOCGRAB. It subtracts elapsed sample age from 650 ms. Only a strictly newer, still valid sample can renew the timer before expiry. Reads, queued taps, DRM work and service watchdog notifications cannot renew the grab. Default SIGALRM disposition ends the input process even if the manager is stalled. EOF on the private connection also closes the descriptor. Calls to the owner have a 150 ms socket timeout per operation, with no reuse after errors.

The service uses [mixed termination](https://www.freedesktop.org/software/systemd/man/latest/systemd.kill.html) to give the manager a chance to drain normally before the final group kill. The two-second systemd watchdog and ten-second trial alarm are additional limits. The shorter input timer applies to both modes. See the [failure audit and measurement procedure](QUALIFICATION.md).

## Cooperative panel

`panel.ActionLock` runs in a cooperating UI. It has no evdev, framebuffer, network or command interface. The host keeps its existing emergency controls visible and operable outside the filter, including while the keypad is displayed or a PIN is being verified. The guard must never wrap an emergency callback or decide its identity from pixel coordinates.

1. For each ordinary action, call `begin(widget)` on press and pass the returned token to `finish(widget, token)` before invoking the action on release. Use the same live widget object. Only a true result permits dispatch. Cancel on drag outside, navigation, another contact or widget reuse. Bind every ordinary command, including repeated, long-press and alternate input paths. An action fired on press cannot be protected by checking its release.
2. Route keypad keys to `key`. Call `tick(contacts=...)` on the UI thread with current contact state. A successful asynchronous PIN check requires a fresh quiet period before a new action. Outstanding gestures cannot survive relocking. A stalled or cancelled verification cannot open the panel.
3. Use a monotonic timer. An accepted ordinary action refreshes inactivity. Job state, redraws and missing telemetry do not grant access or refresh the timer. The demo displays a throwaway code for testing only.

The stock Q2 client reads Goodix directly. This library cannot register itself with that process. The demo is a separate host. The exclusive daemon retains its existing qualification checks and uses only the shared PIN worker.

## Continuous operation

The service chooses a policy once after profile validation. An omitted mode selects `cold-idle`. The daemon and the isolated `local-test` trial accept `continuous`. Capture always checks firmware. The default profile checks stock emergency routing, and continuous operation also checks calibration, overlay and active-state validation. An owner-approved `allow_continuous_with_panel_stop` profile requires both continuous daemon mode and the overlay STOP. It keeps the calibration and overlay checks and permits experimental operation before stock routing and active-state qualification. A changed profile stops the session.

`LocalLease` timestamps the manager loop on the local monotonic clock. The separate evdev owner checks each timestamp using the same clock, including IPC delay. The loop renews about every 250 ms. A gap of 650 ms ends permission regardless of network activity. A live reader cannot extend an expired lease. With auto-lock enabled, the first acquisition waits for 250 ms of quiet and subsequent locks use the configured timeout.

[Feed](src/qidi_child_lock/status.py) polls status on a dedicated thread with a fixed local GET, a 2.5 s socket timeout and a nominal one-second cadence. It publishes only an immutable timestamp and display value. The manager reads the latest pair without joining the worker. During the first 60 seconds after reader startup, connection failures, HTTP 404 or 5xx, incomplete responses, invalid JSON and Klipper startup show **Инициализация принтера…** until a reading or fault arrives. After a valid reading, only an explicit Klipper startup state starts another bounded 60-second initialization period. Repeated startup reports do not extend it. Shutdown text comes from the controller, while a file error on a ready controller uses the job message. Later request failures or four seconds without a current Klipper timestamp show **Нет данных**. Old responses cannot refresh the display. Event timestamps are compared on the printer, never across hosts. A valid fault indication takes priority over job data. The label is a summary and cannot replace stock fault details. The reader does not update PIN or inactivity deadlines. PIN processing, ordinary release, input expiry and shutdown do not wait for HTTP.

The Q2 Klipper build uses `CLOCK_MONOTONIC_RAW` in `klippy/chelper/pyhelper.c`.
The display reader uses that same clock for event age and expiry. During a print,
the adjusted `CLOCK_MONOTONIC` lagged the raw clock by about 63 ms, enough to
reject fresh samples as future data. The reader still rejects future timestamps
and samples aged four seconds or more. Input leases and gesture timers keep
their own local monotonic clock.

During the reader's first 60 seconds, the Q2 can briefly report
`idle_timeout=Printing` while `print_stats` remains in standby. If the screen
already shows a fresh standby reading, the first such BUSY sample updates
temperatures and keeps the standby label. A second consecutive BUSY sample
with a newer timestamp shows **Занят**. Printing, pause, heating, cooling,
faults and loss of data still take effect immediately.

## Print estimates

Only the continuous display reader requests `display_status`. [Klipper progress](https://www.klipper3d.org/Status_Reference.html#display_status) can include M73 updates or fall back to file position. Zero is valid during preparation. Missing or invalid panel progress falls back to `virtual_sdcard.progress`. If both are invalid, only progress and time are unavailable. Job status, temperatures, layers and the printing-only STOP remain independent of progress. A panel reading of 100% can belong to the previous job. During printing or pause, the reader uses the current file position for that reading. If the position is unavailable, the screen shows dashes for progress and time while retaining the job status. If both sources still report 100%, their values alone cannot identify a restart. The guard does not send G-code.

One separate worker requests [metadata](https://moonraker.readthedocs.io/en/latest/external_api/file_manager/) for the URL-encoded relative filename. The name must match exactly, as must a positive file size reported by the printer. New filenames, file sizes, plate or UID changes, elapsed time resets, inactive states and telemetry gaps of four seconds or more invalidate the cache. A shorter interruption hides live values immediately. The next fresh sample must match the cached job before its estimates can reappear. Late replies belong only to the original request. A stalled worker can delay estimates but cannot block status polling. Missing estimates are retried after 30 seconds. A repeat with identical identifiers and no observable boundary cannot be distinguished.

The estimate in seconds is `estimated_time × (1 − progress)`. The display rounds remaining minutes up and uses the printer's local clock for completion. Progress can stop during warmup or change unevenly. Pausing hides the completion clock. Layers come from `print_stats.info` with a metadata fallback for the total. A layer count alone does not stop retries for the duration. A later response with only the duration preserves the known layer count for this job. The first line of a supplied error or pause message is shortened to fit, with unsupported glyphs replaced. Messages and filenames are never logged by the reader.

## Bounded trials

Every trial uses the local manager heartbeat. The child process keeps its independent 650 ms expiry. The ten-second trial alarm covers acquisition and release.

For `poc` and `display-test`, one background reader checks two different cold-idle samples within four seconds before the alarm starts. Every arriving sample must pass the original schema, thermal limits, state checks and 650 ms sample-age limit. The last reading is rechecked before capture. During the trial the reader can veto a grab but cannot renew it. A failed request, non-advancing timestamp, unsafe reading or elapsed sample age of 1.6 seconds ends the trial. This accommodates an observed one-second update period and about 0.22 seconds of age at receipt. A remote start can race that interval. The local input watchdog is independent of this detection delay.

The separate `local-test` requires all continuous-mode qualifications, creates no status reader and has no cold-state detection. It is intended for regression checks on isolated benches with verified emergency routing. No CLI trial changes the daemon policy or records a qualification.

Windows setup runs two supervised trials from the transferred package on a cold, idle printer with an inactive guard and a saved PIN. A single authenticated SSH channel holds the setup and panel locks. Each stage requires a separate reply within three minutes. The child inherits the panel lock, uses the trial guard, isolated input owner and ten-second alarm, and has no PIN verifier or STOP sender. Raw contacts remain on the Q2. Four corner taps fit an affine transform. Both ends of every tap, including an independent center tap, must project within 14 pixels per axis. The second trial verifies three highlighted keys using the same hit testing as the guard.

The runner rechecks the installation, service states, settings, previous profile, firmware, touch device, display plane and cold-idle state before each capture and the final write. It saves a private daemon-validated profile only after successful trials and explicit owner observations. Stock routing requires independent owner evidence. Continuous operation requires separate acceptance of overlay STOP and leaves both emergency routing and active states unverified. The wizard never claims to test crash recovery, printing or emergency stop.

The installer accepts both `Ready` and `Idle` for preflight, installation, updates, guided panel checks, enabling startup, writing PIN and delay settings, and reading preference snapshots. Each operation uses the same policy for its initial check and all rechecks. Only the guided Windows trials opt into accepting `Ready` in the background trial monitor. Standalone CLI trials and the default daemon still require `Idle`.

## Cold-idle safety policy

The [guard](src/qidi_child_lock/safety.py) compares a local Klipper monotonic timestamp against the host clock. A usable response must be at most 650 ms old and strictly newer than the last accepted sample. The service requires two consecutive safe samples before any display preparation or exclusive grab, another after grabbing, and fresh renewals about every 250 ms while held. A first request just before a slow firmware update can return quickly even when subsequent requests would exceed the deadline. The second sample must advance the timestamp within the original clearance and the request budget. This synchronous policy applies to the default daemon. The manager waits at most 250 ms for an entire telemetry request, capped by the previous sample’s remaining lifetime during renewal. A stalled worker prevents another query until it exits. Late responses are discarded. Slow preparation, an expired sample, connection failure, unauthorized response, unknown state or incomplete schema denies or revokes the grab.

All of the following must hold together.

- Klipper webhooks ready, idle_timeout exactly Idle, print_stats standby, complete or cancelled.
- No active virtual SD job or pause. The profile expects exactly extruder, heater_bed and heater_generic chamber. An extra heater requires a code and test review.
- Every heater reports target and power zero, with a measured temperature strictly between 0 and 40 °C. These are conservative project limits. They do not certify a safe surface temperature.

An inactivity timeout is only an eligibility threshold. The printer's own idle timer can be much longer. Failed automatic checks retry after five seconds. Never shorten printer safety timers to force a lock.

A remote start can occur between samples, and the stock emergency control cannot be operated through an exclusive grab. An operator using the default profile must verify that stock emergency controls remain immediately reachable without the PIN throughout capture. The owner-approved continuous profile uses the overlay's STOP, which depends on the daemon and local Moonraker. Keep remote jobs and unattended operation out of bench tests. Neither variant sends G-code. The optional software STOP can put Klipper in shutdown.

## Optional software STOP

The first display commit can overlap a tap intended for the stock screen. After the commit the manager consumes queued reports without triggering STOP or PIN entry. It keeps tracking held fingers until release. A new contact can use STOP once the input queue has drained. Desynchronization, excess backlog or expiry of the input lease releases the grab.

The default profile and all legacy profiles omit this action. Only a validated daemon profile with a boolean `stop_button` set to true creates a [StopButton](src/qidi_child_lock/stop.py). No preview, trial or installer sends STOP. The optional target stays at (26, 201) with size 156 × 48 on the 480 × 272 panel. The first complete calibrated contact report inside the target starts a monotonic two-second timer. A stationary finger needs no repeat reports. Release, exit, a second contact or any transition away from `PRINTING` cancels the gesture. The renderer and input handler both require a current `PRINTING` view. Without a reader, with stale data or on pause, the button and its hit target are absent. When printing appears, the manager waits for all contacts to clear and the queue to empty before accepting a new STOP press. The manager consumes queued events before checking the deadline. A partial report or unread batch defers dispatch. Only a fresh contact can begin again.

After the queue first empties following a transition to printing, a complete release and a fresh press may arrive in the same read. Reports already queued during painting cannot start a hold. The manager rechecks the local printing snapshot after checking for pending input. The worker checks it again immediately before sending. These checks cannot detect a change that the printer has yet to report or retract a request already in flight.

The button and the response label have separate lifetimes. After a shutdown or data loss the button disappears immediately, while the result remains visible for five seconds from observation if the overlay is still present. Neither result delays unlocking. A new printing interval, a changed filename, UID or plate, or a decrease in job duration clears the old result and cancels any unfinished gesture. Late replies cannot restore the previous label.

A successful PIN check preserves the original hold deadline. During draining, STOP feedback replaces the PIN dots above the lift instruction. Removing the overlay ends display updates even if a contact delays input release.

The overlay and desktop preview share the gesture timer and a 32-step progress ring. A completed hold clears PIN input and detaches pending verification. One hold can dispatch at most once. The host-owned emergency callback in the cooperative panel prototype stays independent of this optional software control.

A dedicated worker sends an empty POST to `127.0.0.1:7125/printer/emergency_stop`. It shares no connection with telemetry and never uses an ordinary G-code queue, redirects or automatic retries. Only one request runs at a time. HTTP 200 with the expected JSON result within two seconds displays **Запрос принят**. An attempted request without acknowledgement shows **Нет ответа**. A cancelled request that never reached the sender returns to ready without an error label. Neither outcome proves physical standstill. A timeout cannot retract a request that has already reached the server. An unresponsive worker can prevent further submissions. The control is available only while its frame is displayed and the manager is running. It cannot provide independent access or satisfy hardware qualification.

## Display and persistence

The display backend is restricted to a single active 480×272 CRTC and a free XR24 plane compatible with that CRTC. Legacy overlays are preferred. If none are available, a per-descriptor atomic client also inspects universal planes. The fallback requires exactly one compatible unbound cursor, full alpha, a unique active primary plane and higher cursor z-order. An incomplete lease is a refusal. Both the probe and preparation submit the actual private buffer with DRM_MODE_ATOMIC_TEST_ONLY, without permission to switch modes. Only the separate presentation path can submit a live update after acquisition and a fresh topology check. It never writes fb0, sets a display mode, displaces a primary plane or requests forced master ownership. A driver may refuse access, expose no extra planes or place the overlay below the primary. Both preflight and overlay preparation query `DRM_IOCTL_MODE_GET_LEASE` on their own card descriptor. [Linux DRM dispatch](https://github.com/torvalds/linux/blob/v5.10/drivers/gpu/drm/drm_ioctl.c#L621-L674) requires DRM_MASTER for both GET_LEASE and SETPLANE. The [object query](https://github.com/torvalds/linux/blob/v5.10/drivers/gpu/drm/drm_lease.c#L610-L665) must include the active CRTC and selected plane. Access denial, an unsupported query or an incomplete list prevents acquisition. The guard never calls SET_MASTER or DROP_MASTER. A successful query cannot guarantee the subsequent SETPLANE or panel visibility. A late display failure still triggers input release. Manual qualification is mandatory. The private 32-bit image uses about 510 KiB before pitch padding. A new frame is drawn only when the view changes. Raw device data and PIN digits are never logged.

The profile binds the Debian package version, overlay ID, emergency routing evidence, calibration and qualification flags. Verify these again after hardware, software or boot topology changes. The example deliberately fails validation. A valid matrix maps raw coordinates to screen pixels as `u = a*x + b*y + c` and `v = d*x + e*y + f`. The file stores `[a,b,c,d,e,f]`. Measure on the target panel.

The four ASCII digits are collected through a non-echoing terminal and confirmed. The private config stores a random 128-bit salt and PBKDF2-HMAC-SHA256 verifier with 200,000 iterations. Verification uses a constant-time comparison. There are only 10,000 PINs. A privileged local user can reset the configuration. This protects against accidental taps and offers no meaningful defense against a determined attacker.

## Panel artwork

The 480 × 272 panel and the desktop preview use the same XR24 frame. The renderer receives the digit count only. It combines pre-rendered Russian and English labels, icons and numerals from [art.py](src/qidi_child_lock/art.py) with progress bars. The Stop target and all key rectangles are fixed. The printer needs only the Python standard library. The hold ring uses 32 steps plus its resting state.

The service reads the optional private file `/etc/qidi-child-lock/language.json` once at startup. Russian is the default for a missing or invalid preference. Diagnostics flags invalid values without exposing file contents. The installer writes the preference atomically under the setup and panel locks while the service is inactive and disabled. Updates and rollback between language-aware versions preserve this file. When the target lacks the language module, rollback saves the original bytes in the pending journal and removes the preference before committing. Otherwise the older uninstaller would leave a nonempty settings directory. Recovery restores the bytes if the rollback fails or is interrupted. The strict PIN configuration schema stays unchanged.

For artwork changes, use a development machine with Python and Pillow (tested with 10.4). Download the original variable font `Manrope[wght].ttf` from the [pinned Google Fonts directory](https://github.com/google/fonts/tree/b31870aff700ab7a1d74fa0c6887d95beb9e0037/ofl/manrope). See the [Manrope copyright and SIL Open Font License](demo/Manrope-OFL.txt). The builder checks the font digest. Font rendering can vary with the installed FreeType version.

```sh
python demo/build_art.py "path/to/Manrope[wght].ttf"
python demo/preview.pyw --snapshots
python demo/preview.pyw --snapshots --screen-language en
```

Review the regenerated PNGs before committing them. The screenshots use simulated values. No font file or Pillow installation is needed to run the preview.
