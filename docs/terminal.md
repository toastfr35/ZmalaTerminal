# Zmala Terminal implementation

Manual update handover reports a rejected admission with a bounded reason and a
Retry action that checks for a fresh offer before another Apply. Calls and setup
take priority over this result screen. With an older updater that keeps retrying,
the UI reports continued waiting after 30 seconds rather than claiming cancellation.
An explicit Apply can release an idle TV viewing lease after its transport lock
is free; it sends no TV command and retains call, setup, input, worker and USB guards.
The new owner stops automatic retries of a manually refused candidate for its
current process, while allowing a different candidate or a new explicit Apply.

A1 dark supplies the terminal/window mark and updated family-word-cloud boot artwork.
The artwork remains in `common/assets/`;
application updates do not rewrite the installed Plymouth host theme.

This technical guide covers the Python terminal and its Raspberry Pi runtime. It is for developers and maintainers. Preparation, enrollment
and everyday operation are covered by the multilingual release leaflet. See [Leaflet sources and printing](leaflet/README.md).

Contents: [purpose and functions](#terminal-purpose-and-functions),
[architecture](#architecture-and-thread-ownership), [deployment](#pi-deployment-pipeline),
[onboarding/reset](#onboarding-and-reset-state), [settings/input](#settings-and-controls),
[remote](#remote-status-and-recovery), [TV/display](#tv-control-and-display),
[media](#video-and-audio), [services](#appliance-services-storage-and-peripherals),
[verification](#verification-and-troubleshooting).

## Terminal purpose and functions

Zmala is a home audio and video call terminal. It connects a television,
a Nuroum C10 or C20 camera with a microphone and speaker, and a Microsoft Presenter+
remote to a Raspberry Pi. The television shows the people that the user can call.
The remote lets the user select a person and control the call.

The terminal is intended for people who need simple controls, including elderly
users. It provides a small set of actions with clear visual feedback. The user
does not need a keyboard, a mouse or a web browser for normal operation.

The server supplies the terminal identity, permitted contacts and settings. The
terminal controls its own display, devices and calls. It reports its state to the
server and sends accepted local setting changes back to the server.

This description covers the Pi terminal with its software already installed.
Software packaging and installation are outside this description. Server functions
are described only where they form an interface with the terminal.

### 1. Startup and shutdown

The terminal starts automatically when the Pi starts. It opens the application
across the television screen. It resumes initial setup when setup is incomplete.
Otherwise, it loads the saved identity and settings and starts normal operation.

The terminal can start when the server is unavailable. It shows the available
local state and tries to reconnect. A service supervisor restarts a failed
application. Shutdown stops the work and devices owned by the application.

### 2. Initial setup and reset

Initial setup guides the user through camera connection and remote pairing. A
button test confirms that the remote works before setup continues. The camera
reads a Wi-Fi code and a server code. The server code supplies the terminal
identity and access credentials.

If the saved remote is disconnected at startup, the Terminal shows how to switch it on
with a one-minute countdown. If it still has not connected, hold the Bluetooth
button as shown on the pairing screen. The previous pairing can still reconnect
until a replacement pairs successfully. The button test runs for the new pairing.

Setup shows an error when an operation fails. It continues only when that step
has completed. Enrollment then goes to the contact screen. Optional TV tests
are available on the TV setup card in Settings and use the selected language.
The user can reset the terminal from Settings → Maintenance after a separate confirmation.
Reset removes this terminal profile's setup data but does not delete server accounts.
On a combined image reset also stops the built-in server and clears its administrator
password. Set a new password after reactivating it. External credentials are unchanged.
After Wi-Fi setup, scan a fresh server QR.
To use a separate server, scan its private Terminal setup code. To use the
built-in server on a combined image, scan the Activate Server card.
Reset also forgets the terminal remote's Bluetooth bond and the pairing service's
saved bond identity, followed by fresh pairing and button verification. The pairing
service resumes interrupted removal before allowing pairing; unrelated Bluetooth
devices remain paired. Cancelling reset preserves the existing pairing.

### 3. Network connection

The terminal uses Ethernet or Wi-Fi to reach the server. Initial setup configures
Wi-Fi from the scanned code. The terminal keeps that connection for later use.
The Wi-Fi indicator shows wireless status even when server traffic uses Ethernet.

A connection failure does not close the application. The terminal detects the
failure, reports the available status and retries communication. Reset removes
only the Wi-Fi profile that the terminal created.

### 4. Server communication

The terminal uses its assigned credentials to communicate with the server. It
receives its permitted contacts, settings, contact availability and callback state.
It sends its operating status and the results of user or maintenance actions.

The terminal checks received data before it uses that data. Invalid or old data
does not replace newer accepted settings. Background communication does not wait
for portrait downloads. A late response cannot replace state from a newer operation.

### 5. Configuration

Outgoing local ringback uses the saved Ringtone volume at dial time, independently of call playback. The SDK tone is scaled into a disposable RAM-backed WAV (silent at 0%) and reused until its level changes; the SDK still controls its lifetime. The bundled 8 kHz WAV has a streaming length header, so scaling bounds reads by actual PCM size.

All terminal volume UI uses 5% steps. Settings has separate Ringtone volume and Button sounds volume editors; the middle-button overlay adjusts received call sound. The server exposes all three defaults. Left/right on the overlay moves an existing between-step level to the next boundary in the chosen direction. Settings editors display the nearest step without saving until accepted.

The ringtone editor wraps at both ends: left on the first choice selects the last, and right on the last selects the first, without saving.

Settings shows all local settings in one carousel with five visible icon cards.
The selected card is centred; current values appear below the icons. Left/right
moves between settings and green opens the selected setting directly. In the
individual editor, left/right changes the draft, green saves and returns to the
same card, and red discards and returns. Red on the carousel asks whether to exit:
green confirms; red stays on the same card. Neither exit answer changes values.


The server supplies the main terminal configuration. The local Settings page lets
the user change language, automatic answer, framing, ringtone volume, button-sound volume, ringtone, portrait count,
the return-to-TV timeout and USB power mode. Each editor lets the user accept or
cancel a change. Maintenance, Updates and Information have their own action pages.

The terminal confirms a saved change only after the server accepts it. A rejected
or failed change produces visible feedback. Settings that require a new media
configuration wait until the terminal is idle. Supported live changes do not end a call.

### 6. Remote control

The remote has left, right, green, red and middle controls. Green and red stickers
identify the two action buttons. Button actions depend on the current page or call
state. Pressing the middle button opens a compact call-volume overlay; left/right changes volume and red or a second middle press closes it.

The terminal detects remote connection, battery level and external charging power
where the device reports them. It shows help when the remote is unavailable.
A lost connection alone cannot show whether the remote is off, discharged or faulty.

### 7. Contact selection and navigation

The user moves left or right through the permitted contact list. Each contact has
a portrait, name and availability indication. The selected contact remains selected
when a compatible directory update arrives. Offline contacts remain available for
callback requests.

The same controls navigate settings and confirmation pages. Green selects or
accepts an action. Red cancels or returns where the current page permits it.
Incoming calls take priority over unfinished navigation and edits.

### 8. User interface and language

The display uses large portraits, clear text and consistent action colors. Names
stay inside their portrait cards. The settled centre card uses a larger, bold name
to emphasize the selected person; long names shrink to fit above availability.
Moving cards retain the compact name style until navigation settles.
Status symbols and words give information without
relying on color alone. Confirmation pages make the proposed action clear.

Normal operation uses the selected language. Early setup uses English before the
server supplies that preference. Text rendering supports Unicode names and scripts.
Missing pictures or translations use the defined fallback presentation.

The shared catalog contains 16 languages in displayed-native-name alphabetical order:
Deutsch, English, Español, Français, Polski, Português, Ελληνικά, Русский,
اردو, العربية الفصحى, हिन्दी, বাংলা, ไทย, 한국어, 日本語 and 普通话.
The terminal and server retain this catalog order. Language navigation wraps at
both ends; an older unsupported server preference migrates to English once.

### 9. Call control

The user confirms an outgoing call before the terminal starts it. The terminal
checks contact availability and permission again at confirmation. Incoming calls
require an authorized caller. The user can answer or decline them.
The terminal handles one active call at a time and declines a second incoming call.

Automatic answering is optional and includes a visible delay. The user can decline
a call during that delay. Red ends a connected call. Cancellation, failure and
normal call completion return the terminal to the appropriate idle state.

### 10. Audio

The terminal uses the C10/C20 microphone and speaker for calls. It plays an incoming
ringtone and an outgoing waiting tone on that speaker. Call, ringtone and
button-sound levels are independent, including their 0% silent setting, without
changing microphone gain or television volume. Idle remote navigation plays a
short low tap for left/right and middle, a rising tone for green and a low double
tap for red through the connected Pi HDMI output. Calls, ringing and ringtone
previews suppress button feedback. Navigation feedback can play while USB media sleeps.

Audio processing provides the configured echo-control behavior. The Pi waits for
all C20 media instead of starting a receive-only call or selecting TV audio.
Missing devices or rejected routes retry once per second while SIP and remote
buttons remain responsive. A cancelled or superseded call cannot resume.
USB wake restores the C20 playback route and fixed hardware gain before media is ready.

### 11. Video

The terminal sends camera video and displays received video. A small local preview
lets the user see the outgoing camera view. The local preview shares the camera
capture path with the outgoing stream.

Video size and frame rate are configurable targets. Actual delivery depends on
the camera, processing capacity and network. Before the first remote picture,
the call page shows a neutral video-starting message and an unslashed camera
icon for eight seconds. A decoded picture clears it immediately; if none arrives,
the page changes to missing-video feedback while preserving audio and the local
preview. Once video has appeared, a subsequent four-second stall uses the
missing-video message without another startup grace period. Each new call resets
the initial wait. Both message phases use the selected language.
Optional local people detection adjusts the frame
within a two-times digital zoom limit. Detector failure restores the wide view.

### 12. Call history and callback requests

The terminal keeps unread counts for missed incoming calls and authorized phone
text notifications. It shows these counts beside the relevant contacts and in a
total indicator. It does not display or save the text bodies.

The user can request a callback from an unavailable contact and cancel a pending
request. A contact tag shows the pending request. When the contact becomes
available, the terminal can notify the user. It does not dial automatically.

### 13. TV control

The TV setup page in Settings tests TV power and input switching. The user confirms
the observed result of each test. Confirmed capabilities control later automatic
TV actions. Failed or skipped capabilities remain available through manual TV control.

When the TV hides the terminal view, the first remote action can reveal that view.
That action does not also operate the terminal page. The terminal remembers the
observed previous TV state and restores it after the relevant call or idle timeout.
A bottom progress bar shows the approaching idle return.

### 14. Connected devices and power

The terminal detects required media devices and uses their identities after
reconnection. It controls the supported case fan during connected calls. Device
work that can block runs separately from display updates.

Optional USB power control can turn off the shared camera and charger supply
after 1, 2, 3, 5, 10 or 30 minutes of inactivity (default 3 minutes). Camera-only mode ignores the battery. Camera
and dock mode keeps power on when the battery is below 25% or unknown.
Calls, audible ringtone previews and camera-based setup request power restoration.
With a TV tuner, any remote input wakes USB. Viewing, recording, playback and
scans keep it awake. The terminal wakes 30 seconds before a recording. It
unmounts the configured recording stick before power-off and keeps the hub on
if the drive is busy or an unrelated device is attached. On camera-only
hardware, ordinary navigation preserves USB sleep. The webcam indicator reports confirmed hub power.

### 15. Maintenance and diagnostics

The terminal reports application, connection and media status to the server.
Each two-second management poll captures remote input/connection, battery and
charger state, C20 USB presence, confirmed power and transition/recovery state.
`peripherals.py` collects these read-only observations separately from the
management scheduler. They do not wake USB or open the camera; unsupported or stale
sensor values remain unknown. The server displays them on the selected terminal
card and suppresses stale readings after 20 seconds.
Authorized maintenance jobs run with limited duration and output. Cancellation,
reset and shutdown stop work that belongs to the terminal.

Routine logs use volatile storage to limit microSD writes. Temporary detailed
logging helps diagnose failures. Diagnostics protect credentials and distinguish
reported device state from unverified sound or picture quality.

### Qualities that apply to all functions

The terminal favors simple, predictable interaction. User messages explain the
current state and the next available action. The same terms and controls keep
the same meaning throughout related pages.

The terminal protects saved identity and settings and rejects invalid updates.
It separates background work from display and call control. It limits retained
queues, pictures and logs. Recovery behavior preserves newer state when old work
finishes late.

Access controls protect calls, server requests and maintenance actions. Stored
credentials remain private. Camera images used for framing stay on the terminal.
Automatic TV control and hardware performance require tests on the actual equipment.

The HLRs below this description's functional structure define observable product
responsibilities. The LLRs define settings, limits, state transitions and interface
rules. Code and tests trace to those LLRs; test links alone do not establish a pass.

## Architecture and thread ownership

The shared UI, models, enrollment and call logic live in `common/`. The `windows/`
and `linux/` directories provide platform rendering, network, process and native
media adapters. The common entry point is `python -m zmala_terminal.common.main`.
Linux source archives exclude Windows adapters and locally built native artifacts.

| Shared modules (under `common/`) | Responsibility |
| --- | --- |
| `main.py` | Own state/resource lifetimes and compose controllers |
| `input_control.py`, `settings_control.py`, `idle_return.py` | Input/repeat handling, drafts/hold and TV timeout |
| `model.py`, `call_control.py`, `management.py` | Call/notification state, async actions, polling and timers |
| `configuration.py`, `config_validation.py`, `configuration_control.py` | HTTP validation/cache and idle engine replacement |
| `setup_flow.py`, `provisioning.py`, `remote_test.py`, `tv_check.py` | Enrollment/reset and persisted setup verification |
| `ui/`, `theme.py`, `icons.py`, `text_renderer.py` | Display, confirmation, carousel and platform rendering |
| `engine.py`, `linphone_api.py`, `native_runtime.py` | Shared native ABI/call engine and platform loading |
| `qr_scanner.py`, `qr_worker.py`, `native_qr.py` | Isolated camera process and preview protocol |
| `maintenance.py`, `process_job.py`, `volume_control.py` | Command ownership, process cleanup and mixer worker |
| `call_photo.py` | Validated photo polling, bounded leases and the in-call image layer |

`Terminal` owns shared state; controllers do not keep independent state copies.
Tk and core iteration run on the UI thread. Native media owns worker/ticker
threads; HTTP/Wi-Fi results return through queues. Generation/serial checks discard
late results after reset, cancellation or replacement. Native callbacks/DLL handles
remain referenced until their core closes; borrowed call pointers are explicitly
retained/released. Shutdown is idempotent, though SDK/QR waits can still block.

Configuration polls and settings responses share validation, rollback rejection
and stable-cache policy; presence/callback fields are not persisted every poll.
Malformed contact photo values are rejected as configuration validation errors
before path matching or image loading.
Authenticated HTTP rejects redirects. Failed engine setup retains the newest
desired configuration for idle retry after five seconds, without publishing it as
successfully applied. QR capture is isolated from native decoder failure and
releases the camera before the call engine acquires it.

## Pi deployment pipeline

The terminal package contains the Pi services, launcher, native source and
stable application updater. The installer runner serializes installation,
records stage failures and prepares a root-owned release before switching
current. Local logs are under /var/log/zmalacall-install/.

### Manual package installation

Download the archive and its SHA-256 sidecar from [Terminal releases](https://github.com/toastfr35/ZmalaTerminal/releases), or build them from a clean checkout with `make package`. The commands use version 0.4.0 as an example. Copy both files to the Pi:

```sh
scp ZmalaTerminal-0.4.0-linux-arm64.tar.gz* zmala@zmala.local:~/
```

Over Ethernet on the Pi:

```sh
sha256sum --check ZmalaTerminal-0.4.0-linux-arm64.tar.gz.sha256
mkdir -p ~/zmala-install
tar -xzf ~/ZmalaTerminal-0.4.0-linux-arm64.tar.gz -C ~/zmala-install
cd ~/zmala-install
sudo ./install.sh --argon-one
sudo reboot
```

The shell installer uses `--argon-one` explicitly
for the case. It verifies the archive manifest, physical Ethernet, boot mount,
3 GiB free on `/var` and 128 MiB on `/boot/firmware`; failures identify the stage
and return nonzero. Dependency download failures are fatal. Retrying preserves
enrollment; OS/package changes are not automatically rolled back.

| Shell option | Purpose |
| --- | --- |
| `--user zmala` | Non-root service user; default is `zmala` |
| `--ssh-interface eth0` | Physical wired interface for SSH |
| `--display-mode 1080p50` | Default 1920×1080 at 50 Hz with a 1280×720 fallback. Other choices are `1280x720`, `1920x1080` (near 60 Hz) and `auto`. |
| `--no-splash` | Leave boot presentation unchanged |
| `--without-framing` | Skip detector installation; leave framing disabled |
| `--data-from PATH` | Explicit migration of missing old state |
| `--bootstrap PATH` | Administrator-supplied connection JSON instead of server QR |
| `--wifi-mode existing-link` | Development-only bypass of joining the scanned Wi-Fi |

The Plymouth boot screen overlays `Zmala vX.Y.Z` in the bottom-right corner, with
text size and inset scaled to the display. `zmalacall-boot-version.service` runs
after local filesystems mount and before Plymouth quits. Its installer-owned helper
reads `/opt/zmalacall-updates/confirmed.json` and the confirmed slot's
`update-release.json`; an interrupted trial therefore shows the recovery target's
version. Later confirmed application updates and rollbacks need no artwork edit or
initramfs rebuild. The early initramfs frames show the artwork alone. Missing or
invalid release metadata or an unavailable Plymouth daemon leaves the label absent
and startup continues. Existing hosts need a trusted installer run to provision the
helper, unit and updated theme; `--no-splash` leaves their boot presentation alone.
Portable tests check metadata and the command boundary; actual Pi/TV rendering
and readability still require a boot check at 720p and 1080p.

Use the system Python on Pi: apt-installed GI, Cairo, Tk and OpenCV are not
automatically visible in a pip virtual environment. The installer supplies Xorg,
Openbox, Picom, BlueZ, NetworkManager, Liblinphone 5.3, native media plugins,
framing runtime/model and fonts. Linux packages include shared/Linux source only.

## Configuration validation

`common/config_validation.py` validates the complete server reply before it reaches
the model or persistent configuration cache. Schema version 1 and the revision
are JSON integers; Python's equality between `True`, `1.0` and `1` is not used
as a type check. Contact permissions are Boolean, SIP addresses match the account
and configured domain, and names and collections are bounded. An omitted portrait
or empty string means no picture; null, numbers, Booleans and collections are
invalid even when empty. Nonempty paths identify local hash-named PNG/JPEG/GIF files.
Polling and settings responses share these checks through `Configuration`.

## Onboarding and reset state

`setup_flow.py` coordinates USB readiness, pairing/button verification, Wi-Fi QR,
and server QR enrollment. `ui/tv_setup.py` owns the optional TV checks opened
from Settings. `provisioning.py` persists accepted
identity and owns reset cleanup; `qr_scanner.py` owns a separate camera process.
The Linux preview releases partially acquired decoder, window and X11 resources
if embedding or capture initialization fails; closing it is idempotent. The parent
ignores malformed JSON and non-object pipe messages before dispatching QR strings.
The application entry function keeps CLI parsing and final cleanup testable without
starting a real kiosk.
Each asynchronous completion is checked against the current setup generation.

| Stage | Advancement condition and retained state |
| --- | --- |
| USB readiness | C20 detected; charger is power-only and cannot itself be detected |
| Pairing | A unique advertising Presenter+ with HID service; BlueZ pairing alone is insufficient |
| Button verification | Distinct physical left/right/green/red/middle press and release sequence, saved against pairing identity |
| Wi-Fi QR | Actual join succeeds, followed by an unskippable five-second confirmation. The camera stays ready for the server QR with its preview hidden during confirmation. Existing-link is a development mode. |
| Server QR | URL, device ID and token decode; authenticated, validated configuration succeeds before committing enrollment |
| Optional TV checks (Settings) | Independent power/input outcomes and TV binding persist before enabling automatic TV actions; power-only success does not authorize active-source announcements |

Before enrollment, prompts use English. Enrollment applies the selected language;
detailed diagnostic catalogs use English fallback where a translation is absent.
Invalid codes, unreachable servers and rejected credentials retain the current
stage with retry feedback. The visible positioning guides flash amber for 1.5
seconds when the camera worker reports a QR, then return to mint. This indicates
detection, not successful enrollment. Valid codes immediately show connection
progress; invalid codes identify the expected QR type. Wi-Fi failures distinguish
recognized missing networks, authentication failures, denied permissions,
unavailable adapters, address allocation failures and timeouts. Authentication
feedback asks the helper to check the password and router security settings;
it does not assert that the password alone is wrong. Unknown causes use a generic
retry message. Error text remains visible until a new operation or stage change.
`setup_feedback.py` owns the allowlisted English messages. The Linux adapter forces
nmcli's C locale and matches known activation reasons; unfamiliar output stays
generic. D-Bus permission errors use their error names. Raw diagnostics and QR
credentials never become UI text or setup logs, and failed joins still clean up
only their owned UUID. Temporary Ethernet debugging is separate from normal image
SSH policy and does not bypass this Wi-Fi join stage.

The offline terminal and combined images explicitly include `wpasupplicant`.
Their package intake disables APT recommendations, so NetworkManager alone does
not supply this backend. Application validation checks the target executable,
shared-library loading, D-Bus activation/policy files and systemd unit before
accepting a root. Without the backend, the radio can report enabled with firmware
present while the device remains unavailable and every QR-based join fails.

Both QR stages show mint corner guides with a dark
outline around a centred square in the unmirrored camera picture. Hold the whole
code inside the guides; the centre stays clear. Guides resize with the displayed
picture, including letterboxing, and are added only to its display copy: decoding
still receives the entire untouched camera frame. QR preview remains contained
within the screen and its process releases the camera before call-engine startup.

Reset is entered through Settings with a separate confirmation. It invalidates
workers and clears the current profile's enrollment, configuration cache, missed
counts, button verification and TV results. The pairing service forgets the current
remote's Bluetooth bond and saved identity; pairing and the button test repeat.
Interrupted Bluetooth removal resumes before setup can accept another pairing.
Only application-owned Wi-Fi profiles are removed.
A secret-free cleanup record survives failures/reboot; cleanup retries block new
Wi-Fi enrollment. Other profiles and server accounts are unaffected.

The Terminal reads the compact Base45 server QR from the Server's Setup menu
to obtain the server origin and private enrollment credentials.

The device ID is supplied by the server QR and is independent of hostname or
hardware serial. New physical hardware needs its own Bluetooth and Samsung
permissions even when it reuses an account enrollment. Wi-Fi status is sampled
independently of the Ethernet path used to reach the server.

## Settings and controls

`input_control.py` maps keyboard and physical reports to model actions.
`settings_control.py` owns drafts and the long-red gesture; `volume_control.py`
coalesces mixer work. The multilingual release leaflet explains everyday use.
Its authoring and printing instructions are in the [leaflet guide](leaflet/README.md).

| Control | Action |
| --- | --- |
| Left/right | Select contacts; navigate settings/options or change a value |
| Green | Open confirmation, call/request/answer, open a setting or accept its draft |
| Red | Cancel/decline/end, cancel a selected callback request, or discard/leave an editor |
| Hold red for 7 seconds on the carousel | Open Settings; progress appears after two seconds |
| Press middle | Open/close the compact horizontal call-volume overlay |
| Left/right while volume is open | Decrease/increase received call volume in 5% steps |

Windows equivalents are Left/Right, Enter and Escape. F11 toggles fullscreen
outside confirmation. Each distinct left/right press advances one contact, even
while the carousel is moving. Further presses retarget the animation from its
current position; they do not wait for the previous movement to finish. Green
confirms the selection reached by all presses, including during animation.
Held-arrow repeats remain suppressed; navigation clicks bypass the 80 ms
confirmation debounce.
Keyboard release/down timestamps distinguish X11 autorepeat from distinct clicks
even when a busy canvas delays the idle release callback. Physical HID releases
continue to dispatch immediately.
Button repeat cannot confirm a call; release, another
button, focus loss, disconnect or an incoming call cancels the settings hold.
The Presenter green sticker covers the microphone button; red covers Teams.
Middle is Pointer. Remote motion is ignored for volume. While the overlay is open, physical buttons do not navigate contacts, dial, hang up or open Settings. Internal timeouts and permission revocations still cancel calls. `input_control.py` routes physical input (including delayed TV checks) through `physical_press`; logical `press` remains available to the call/timer controllers. Call/state changes and setup/focus changes dismiss the overlay; an existing call continues.

Settings has a five-card icon carousel containing all settings, and individual
editor pages. Each page has full-width control hints. Status icons are hidden,
the transparent Zmala logo remains at the top left, and the terminal ID and
running Terminal release appear in the footer. Installer-based Terminals show
the application version there. Confirmed edits
go back to the server. Failed/conflicting saves retain visible error guidance.
The main background is black. Cards and frames retain their dark-blue fills.
After reconciliation, retry expectations use the editor defaults for optional
fields omitted by older valid configurations.
The label renderer reduces the font to fit each settings region. Current values
appear below the coloured carousel pictograms. Language uses the saved language's
flag; the language editor reuses the flags with native names. Language and
ringtone editors show up to five unique cards. Lists with fewer than five choices
show each item once in a centred group; longer lists centre the draft selection.
The TV-model carousel follows the same rule. Portrait count uses two cards with miniature contact-screen previews
of three and five portraits. Automatic framing uses matching cartoon room views
before and after reframing, labelled No/Yes. Volumes and delays use a stepped bar
with a large draft value and labelled endpoints. The highlighted box/card is
the draft selection. Control captions use initial capitals, including Select,
Accept and Cancel in English.
Delay bar ticks represent the supported choices, including Never, rather than
a continuous time scale. None of these previews saves until green is pressed.
If a long translation still wraps beyond the region, it uses an ellipsis and keeps
combining marks with their preceding character. This also keeps the button hints
inside the small-window layout.

| Setting | Local choices |
| --- | --- |
| Language | 16 native labels in alphabetical order, wrapping at both ends |
| Automatic answer | Never, 10 seconds, 30 seconds, 1, 2, 5 or 10 minutes |
| Automatic framing | On/off; Pi C10/C20 only |
| Ringtone | Nokia (default) and the private server library |
| Ringtone volume | 0–100%, in 5% steps; incoming/outgoing tones and previews |
| Button sounds volume | 0–100%, in 5% steps; idle navigation feedback |
| Portraits | Three/five; short contact lists retain three positions |
| Automatic return to TV | 30 seconds, 1, 2, 5, 10, 20, 30 minutes (default), Never |
| USB power | Always on, automatic for camera activity, or automatic with remote charging protection |
| TV setup | Guided TV power and input checks. The model and completed outcomes are saved to the Server |
| Maintenance | Shut down, reboot or reset to factory defaults, each with a separate confirmation |
| Updates | Check now and choose whether to apply the offered version |
| Information | Terminal ID, OS version, software version, IP address, and enrolled account ID, name and portrait |

For an appliance, the Terminal release is the date of the full OTA bundle.
Later releases on the same date include a revision in parentheses.
An OS security update can advance it while the app build stays the same.
Updates shows the offered Terminal release. Information lists the OS and app
versions separately and shows a usable local IPv4 address when present, with
IPv6 available on IPv6-only networks.

Open Ringtone with green, then use left/right to hear the highlighted choice.
Preview starts as soon as the highlighted audio is ready and plays for at most ten
seconds through the C20 at Ringtone volume. The Ringtone volume editor also previews the selected tone. It waits for a waking C20;
zero volume remains silent. Green saves the choice after server acknowledgement;
red cancels it. Leaving the editor or receiving a call stops preview immediately.
The editor shows waiting, playing, muted or playback-failure feedback.

`ringtones.py` downloads selected private audio asynchronously from the enrolled
origin with terminal authentication, validates its canonical SHA-256 path and
normalized PCM bytes, and atomically caches it under the profile's data folder.
The catalog holds Nokia plus at most 64 private choices. Each custom WAV is mono
16-bit PCM at 16 kHz and at most 30 seconds. Valid cached audio works offline;
incoming calls use Nokia until a selected download becomes available. Reset
cancels pending cache writes. `usb_power.py` owns bounded C20 preview playback,
including installations without USB power switching; incoming ringing preempts it.

The call-volume overlay uses a black frame, direction icons and the current
percentage above the existing page or video. Its width is at most 900 pixels
and its height at most 160 pixels, leaving most of the screen visible.
Press middle to open it, click left/right for
5% steps, and press red or middle again to close it. Button release does not close it,
and it has no automatic timeout. A red exclamation indicates mixer failure.
It changes received call playback, not ringtone or microphone gain/mute. Level requests
coalesce on one worker at at most ten per second, with a final pending value
flushed on closing. Volume changes survive calls/core replacement in the current
session; restart or a changed server volume restores the saved setting. A saved-
default revision also invalidates any pending volume click, so closing an open
control cannot overwrite a newly applied default.

`c20_speaker_volume` retains its historical configuration key for the call default.
`ringtone_volume` defaults to the old call value for older profiles; new profiles
start at 50%. `action_sound_volume` starts at 20%. The C10/C20 hardware PCM stays at
+12 dB for both C10 and C20 without changing its mute switch. `media.py` applies the logical call level
through the SDK playback gain on its owner thread. The call scale runs from
-16.8 dB at 5% to 0 dB at 100%, with 50% approximately -8.84 dB and 0% muted
at -120 dB. Ringtone and button feedback retain their separate -28 to 0 dB curve.
`sound_levels.py` scales validated ringtone PCM into a private RAM-backed temporary
file, replacing and deleting it when the tone or level changes and on shutdown.

`action_sounds.py` keeps one raw PCM player warm for remote-button cues. It
uses the connected, enabled Pi 4 HDMI connector and its matching ALSA card.
It checks for connector changes while idle and retries if HDMI audio becomes
unavailable. Without HDMI audio, navigation stays silent.
ALSA paces 2.5 ms frames through a 4 KiB nonblocking pipe with a 200 ms write
deadline; left/right/middle use a 400 Hz tap for 20 ms with a soft decay. Green
adds a 600 Hz note; red uses two 250 Hz taps separated by 30 ms of silence.
Cold, busy or stale presses
are dropped instead of queued. Calls and ringtone previews pause the feedback
player. Call playback, microphone capture, ringtones and outgoing ringback use
the C10/C20. Helpers remove the inherited SIP `LD_PRELOAD` while preserving
the ALSA configuration.
Before opening PCM for the first time, the worker prepares all three cues at
every nonzero integer volume into a bounded RAM bank (under 4 MiB, about 3 MiB).
The three waveform shapes are synthesized once. Scaled frames remain available
across calls, previews and volume changes: warmed playback only indexes existing
frames, without file reads, synthesis or slicing. The player requests a 20 ms
ALSA buffer with 5 ms periods and starts at 15 ms of buffered audio. Normal
pauses resume immediately, while a failed player has a
one-second retry backoff. Cancellation checks preparation before opening PCM and
shares a 200 ms stop/join budget with player termination.
Native core creation and replacement pause the idle stream during ALSA device
probing. Feedback can resume once the core exists, including with USB asleep.
Before starting visual navigation, input yields for up to 20 ms for the worker's
first PCM frame. A successful handoff gives playback another 20 ms head start,
so portrait rendering does not starve sound startup. Missing audio skips that
head start and cannot block navigation beyond the bounded handoff wait.

Contact names stay within portrait frames. Online/offline bands use symbols and
words. Green opens a separate call confirmation for an online contact or callback
confirmation for an offline contact; another distinct green press confirms.
Availability is checked again before dialing. Offline contacts stay visible.
Incoming calls interrupt drafts/confirmation without late callbacks overwriting
the ringing screen. Connected calls show remote video and a bottom-right self-view.
Missing remote video shows an explanation without stopping audio/outgoing video.

Pending callbacks have a separate return-arrow badge. Red opens cancellation
confirmation. Requests update only after acknowledgement, and stale polls cannot
restore a cancelled request. Eligible callback contacts may be selected after an
idle interval, but still need call confirmation; there is no automatic callback dial.

Missed incoming calls and authenticated phone texts share per-contact unread
counts. Merely browsing preserves them; opening that contact's confirmation clears
its count, even when cancelled. Connecting an incoming call also clears its count.
After a missed incoming call, the carousel selects that caller without clearing
the badge. Selection is unchanged for other outcomes or if the caller is absent
from the callable contacts. Incoming calls discard any unfinished carousel motion,
including when cancellation arrives before the first ringing frame is drawn.
Answered/locally declined/outgoing calls do not create missed counts. Bodies are
not displayed or stored. Counts persist by SIP account/domain and are pruned for
removed/ineligible contacts. The corner badge totals them; values over 99 display
as `99+` while exact counts remain stored.

## Remote status and recovery

Bluetooth is green when Presenter input devices are open, red/slashed when
unavailable, grey where monitoring is unsupported (including Windows). The idle
recovery page appears after five seconds without input availability and clears
automatically on recovery; it does not wake the TV or supersede a call.
Background checks distinguish absent pairing, disabled adapter, blocked device
and connected-but-unready input. A disconnected remote cannot be reliably
classified as switched off, out of range, flat or faulty; the help explains
switching it on and charging it.

Battery is green above 20%, amber at 11–20%, red at 0–10%, and unknown if stale
or unavailable. Five-second checks expire after 20 seconds without an update.
The lightning bolt uses the Presenter's measured charger-connection HID report;
it indicates external power, including at full charge, not measured charging current.
Unsupported report shapes remain unknown.

For manual pairing recovery, stop `zmalacall-pairing` to avoid competing agents.
Unblock Bluetooth with `sudo rfkill unblock bluetooth` if needed, start
`bluetoothctl --agent NoInputNoOutput`, select `default-agent`, `power on` and
`scan on`, then pair/trust/connect the currently advertised Presenter address.
Keep the agent running until completion; stop discovery and restart the pairing
service afterward. A pairing-mode address can change. Moving an SD card to a
different Pi does not transfer the Bluetooth controller identity.

## TV control and display

The first mapped button when TV power/input hides the UI wakes/selects the
terminal and is consumed, as are presses while HDMI settles. It cannot also dial
or change contacts. This includes the first middle/Pointer press: that consumed
press does not open volume. Release and press again to open the volume overlay.
With no CEC, normal button behavior remains available; unknown routing limits
detection.
After restart, a missing power observation still permits a previously qualified
power-on, even if the separate source-switching check was skipped or failed.
The first press configures the CEC playback identity if needed and wakes the TV;
it remains consumed. Unknown power is never saved as a standby restoration target.
If power control was not qualified, an unknown state cannot authorize waking it.

Incoming calls remember observed power/source before revealing the UI. Answered,
declined, cancelled, failed and missed calls leave the terminal view available
for a fresh configured inactivity interval (30 minutes by default; Never disables
return). The TV goes back to standby if originally off, or its previous input if
originally on, only when this interval expires. The same browsing timer and thin
blue bar are used: the bar appears after ten seconds idle, and any button activity
restarts it. Calls and pending saves suspend the timer. Consecutive calls preserve
the original TV baseline; a manual power/input change releases the pending return.
`TVControl.cancel(defer=True)` stops pending wake commands and transfers the saved
baseline to a browsing lease outside Tk, after any in-flight command finishes.
The lease's `idle_started` timestamp prevents a short missed call from inheriting
an expired idle anchor. Shutdown still uses immediate cancellation. Volume/mute
are not changed by CEC. Unknown previous input is not guessed.

Idle return requires a live observer heartbeat (under five seconds old) and a
TV-originated selected-input report received within 30 seconds. The observer
publishes `selected_source` and `source_observed_at` separately from ordinary
`active_source` routing hints. Pi commands, source-device announcements and later
heartbeats cannot renew this evidence. A read-only active-source request runs
every ten seconds; a TV is not assumed to answer it with selected-input evidence.
Missing, stale or legacy observer fields pause the countdown without using the
saved baseline as proof of visibility. A fresh confirmation restarts a full
interval; confirmation of another input or standby releases the pending return.

The asynchronous worker rechecks the current input before restoration and each
standby retry, including the paired driver's checks around authentication. An
originally-off TV goes directly to standby while the terminal input is confirmed;
it is not switched to another input before that guarded power command. An
originally-on TV returns to the observed previous input without a standby command.
TVs that do not supply selected-input confirmation remain on for manual control.
Older stable observer installations fail safe until the trusted manual installer
refreshes the host helpers; application-only updates never replace root host files.
Existing explicit timeout settings are preserved; only new/missing values adopt
the 30-minute default.

If an incoming call needed to reveal the terminal, source selection is retried
up to three times after the initial wake/selection sequence, waiting five seconds
before each attempt. The retries use the paired driver's verified HDMI input,
with CEC Active Source as fallback, and never repeat a power toggle.
The initial readiness/auto-answer gate does not wait for this retry sequence.
Each attempt and the driver's post-authentication send require the same native
call still to be ringing; answer, cancellation, replacement or shutdown stops
further requests. A power-On report or accepted command alone cannot establish
that HDMI is visible. Logs identify each ringing input retry and its transport.

### Remote developer access

The server administrator can enable one terminal through **Terminals → Developer
access**. Live HTTPS settings carry the tunnel credentials and server host key;
ordinary configuration caches omit them. The client rejects another device ID,
non-HTTPS enrollment or a host different from its enrolled server.

`linux/developer_access.py` applies settings through a narrow root helper. A
separate SSH service listens on `127.0.0.1:2223` and allows the configured Pi user.
The reverse-tunnel account on the Server has its own generated password. The outbound client
pins the server's Ed25519 key, forwards server-loopback port 22001 to this local
listener, and reconnects every ten seconds while enabled. Normal network SSH
policy remains separate; the dedicated shell listener is never bound to Wi-Fi
or Ethernet. Runtime secrets live under root-only `/run/zmalacall-developer`.

Disabling on the server immediately breaks the tunnel; the next successful
settings refresh stops local reconnects, the shell listener and its sessions,
then clears the operator password and runtime secrets. After a terminal reboot, a fresh authenticated refresh is needed
to recreate them. A temporary network failure does not change the administrator's
manual enable/disable choice. Developer-helper failures do not prevent normal
configuration or calling. Installation uses `install-developer-access.py terminal
--user <service-user>` after that user has been created.

Appliance images install these services declaratively. Ordinary `ssh.service`
and `ssh.socket` remain masked. The dedicated shell admits the separate `zmala`
operator account. Password-capable images use the current password displayed
to the Server admin. The root helper gets approval directly from the enrolled
HTTPS Server, pins its origin and device ID in
`/etc/ssh/keys/developer-enrollment.json`, and installs the password verifier
only for the active session. The application account cannot set the password.
To transfer Developer Access to another Server, a local root operator can
clear that file while Developer Access is off and then enroll with the new
Server. The operator account has passwordless sudo for diagnostics. Generic
image artifacts start with the operator account locked and generate each
Terminal's SSH host key on first boot.

The preparation service generates the per-device Ed25519 host identity under
`/etc/ssh/keys` after persistent storage mounts. Only a fresh server setting starts
the shell and tunnel. Combined hosts route the narrow helper by the authenticated
sudo service identity, keeping terminal and server activation state separate.
The image builder checks the target SSH configuration, operator authentication,
password rotation and listener shutdown in a private network namespace. This is not
a physical server-admin enable/disable qualification.

The image also installs the Zmala Plymouth theme and artwork, selects the theme
in `plymouthd.conf`, and sets quiet splash arguments in the U-Boot-generated
kernel command line for terminal and combined roles. Initramfs acceptance checks
the actual theme bytes and script plugin. The legacy `cmdline.txt` branding
installer is not used by image assembly. Physical logo visibility remains a
card-boot check.

For TV plugin development, point the C20 at the television and inspect its video
while trying a driver. This provides visual evidence in addition to TV status
reports. Avoid replacing/restarting software during a call, preserve the existing
pairing file and keep a recoverable copy of the plugin. Ordinary calls do not
implicitly start a developer preview or change TV settings.

### Internal TV qualification tool

The Pi terminal package installs `/usr/local/sbin/zmala-tv-test`. Its CLI, report
generator, continuous camera, process cleanup and fullscreen test-card helpers are bundled together under the active
release's `build_tools/linux/` directory. The wrapper follows
`/opt/zmalacall/current`, so updates and rollback use the matching tool version.
OpenCV and Tk are already part of the terminal dependencies. No service, UI entry
or additional passwordless sudo permission is installed.

During an idle maintenance window, point the C10/C20 at the TV and run:

```sh
sudo zmala-tv-test --help
sudo zmala-tv-test --driver samsung --input 2.0.0.0 --input 0.0.0.0 \
  --operate-tv --pause-terminal --output /home/zmala/tv-test.zip
```

Use that terminal's verified driver/input identifiers and a new output filename.
This deliberately operates the TV and temporarily stops the terminal; never run
during a call. It attempts to restore the TV state and restarts the terminal after
testing. Camera loss stops further experimental actions while restoration is
still attempted. Cleanup tries every helper and restarts a previously active
terminal even after child shutdown failure or a timed-out stop command. Helpers
have bounded termination waits; cleanup failures return a nonzero exit. A
previously stopped terminal is not started. Retrieve the ZIP through the developer shell and inspect its embedded
HTML photos alongside power/input readings. Pictures may contain private household
content; reports stay on the terminal until retrieved and are not published.
The tool is for internal deployment/plugin qualification, not automatic support
certification. Use `zmala-tv-test --help` for the installed timing and output options.
Existing installations receive the command on their next installer update.

### TV driver plugins

`linux/tv_plugins/<model-family>/driver.py` exports one `TVDriver` class.
`tv_plugins/api.py` defines the seven-method contract: `get_model`,
`get_capabilities`, `get_power_status`, `set_power_on`, `set_power_off`,
`get_current_input` and `set_current_input`. Each future model/family has its own
folder and a `DriverInfo(module, brand, model_family)` entry in the bundled registry.
Configuration cannot load arbitrary modules. Settings lists Samsung Smart TV and
Other TV / HDMI-CEC, the two bundled control profiles. The latter uses standard
CEC with no vendor network fallback. Brand artwork is ready for Samsung, Sony,
LG, Toshiba, Panasonic, Philips, Sharp, TCL, Hisense and Vizio; adding artwork
does not advertise an unimplemented driver. Unknown brands use the TV pictogram.

Capabilities contain supported optional method names, independently of the
wizard's user-confirmed power/source results. Unsupported methods raise
`NotImplementedError`; unavailable observations return `None`. Power is `True`
for on and `False` for standby, with transitions remaining unknown. Setters return
whether the command was sent (or the requested power state was already observed),
not confirmation that the picture changed. Inputs are opaque, round-trippable
identifiers; no input enumeration or channel/volume API is required.

The Samsung driver reuses the existing private `tv-remote.json` and pairing
workflow. Its LAN input identifiers are the TV/tuner `0.0.0.0` and the verified
terminal HDMI physical address. Other inputs and smart-TV apps cannot be restored
by this LAN driver. It reports the paired TV's model through a bounded local
metadata request, or `None` when unavailable. Settled CEC power replies take
precedence; when CEC is ambiguous or unavailable, fresh `/api/v2/` metadata on
port 8001 can report `on` or `standby`. The tested QE55Q60CAUXXU reports CEC
`to-on` while in standby; its metadata endpoint remains available even when the
TLS remote port closes. Unknown values, oversized responses, redirects and network
failures remain unknown. Metadata is a local, unauthenticated observation and
contains no credentials; command authentication still uses pinned TLS.
Current-input observation and wake capability still require controller-supplied
bounded CEC callbacks. Samsung wake first observes power: already-on is a no-op.
Confirmed standby allows a paired network power key, with another fresh standby
check after authentication. If the network attempt is unavailable or rejected,
the driver rechecks power and cancellation before using the existing CEC wake
fallback. It never sends a network toggle when power is unknown. This keeps
repeated wake requests from disturbing an already-on source. Power/input getters
report control state, not proof that the programme picture is playing. Capabilities describe these mechanisms, not current reachability.
The open wake and picture investigation is tracked in
[Terminal issue #1](https://github.com/toastfr35/ZmalaTerminal/issues/1).

CEC remains the primary transport. The controller dispatches network fallbacks
through the common API and creates a driver instance per operation so cancellation
belongs to that operation. It supplies a private config path, cancellation predicate
and CEC callbacks; these callbacks are internal services, not serialized settings.
Only the guided source test supplies a temporary trial binding. Ordinary calls
require the persisted user-verified binding. Power toggle fallback checks a fresh
settled on-state again after authentication and rechecks cancellation before send.
Driver I/O runs on existing workers with timeouts; failures cannot stop calls.
Restoration, qualification, retries and idle policy remain in the controller.
Normal incoming calls invoke the qualified model driver's `set_power_on` before
CEC fallback. A successful driver result suppresses redundant Image View On;
cancellation is rechecked after driver I/O before any fallback. On Samsung this
leaves an already-on TV's picture untouched. Standby restoration can delegate
ambiguous CEC replies to the guarded driver, which requires fresh confirmed on
before a network toggle. Record real-call results with the TV model and input in
[the wake investigation](https://github.com/toastfr35/ZmalaTerminal/issues/1) or
[the idle restoration investigation](https://github.com/toastfr35/ZmalaTerminal/issues/2).

### Installation TV checks

TV checks are optional: open Settings > TV setup, choose a model in the carousel,
then answer “Do you want to test the TV controls?”. No saves the profile without
testing; red on the carousel cancels its draft. Enrollment and
startup go straight to ordinary use. Saved capabilities are checked against the
TV identity in the background; incomplete checks stay disabled without opening
a wizard. Opening TV setup pauses maintenance and ordinary call/idle TV actions.
The completed wizard returns to the same TV setup card. Reopening completed checks
allows retesting while keeping attempt counts; incomplete checks resume at a prompt.
Green starts the standby/wake test; a three-second off interval follows a bounded
standby-report wait. The user confirms whether the picture went off and returned.
For input testing, switch to another channel/input with the TV remote. The wizard
detects departure, returns to Zmala, restores the previous source, then returns
again, allowing three seconds between commands. Select the input manually if it
does not return within 30 seconds. Green confirms success; red offers recovery/retry
or manual operation. CEC acknowledgements alone do not count as a pass.

`/var/lib/zmalacall/<profile>/tv-check.json` stores attempts, performed/results/
skips, completion, EDID hash, HDMI address and driver profile. The separate
`tv-profile.json` stores the selected bundled driver. Switching profiles disables
old qualifications; legacy records retain their Samsung interpretation. Save
failures block completion. Factory reset clears both files.
Interrupted tests never resume automatically at startup. Open TV setup again to
resume them; no power command runs until the user starts a test.
A changed TV/route invalidates previous results on startup; reset clears them.
Failed/skipped features are disabled independently; keep the TV remote available.
The saved `network_paired` flag separately enables the paired network fallback.
A credential file installed by a development experiment does not enable it in
normal calls. Standalone tests bypass these setup gates: always inspect both
power/source results and pairing state before comparing them with a real call.
Do not mark an unobserved setup check as passed to hide a routing failure.

Samsung recovery covers Anynet+/Network Control, local discovery and permission
approval. The user selects among discovered TVs. The fallback stores private
`tv-remote.json` credentials with mode 600 and a pinned TLS certificate, and sends
`KEY_TV` for the remembered tuner source. A power-toggle fallback is used only
after rechecking a settled on-state, never for unknown/transitional/off status.
It does not restore arbitrary smart-TV apps.
If the Q60C displays “Check Device Power” despite an active Pi HDMI output, inspect
its source identification and Universal remote setup. Term2's HDMI 2 had retained
a Sky box profile; remove only that obsolete association from the Pi's port and
repeat physical call qualification. Do not reset all TV settings or remove other
devices. The plugin does not silently rewrite the TV's universal-remote profiles.

Some Samsung models need a verified HDMI key bound to their actual physical
address, for example `"terminal_source":{"address":"1.0.0.0","key":"KEY_HDMI"}`.
The wizard saves it only after the user confirms the complete round trip.
`KEY_HDMI1` and `KEY_HDMI` are not interchangeable on every model. Cable moves
invalidate the binding; changed TV address/certificate requires pairing again.
For manual recovery, run `build_tools/linux/pair-samsung-tv.py <TV-IP>` as the
terminal service user and approve the TV prompt. Removing the private credential
file disables network fallback without removing CEC.

Sony BRAVIA uses standard CEC, not Samsung commands. Enable BRAVIA Sync control
and TV auto power on, and check its device list under External inputs (menu names
vary). Older models call this Control for HDMI/HDMI CEC. Physical BRAVIA operation,
especially tuner restoration, has not been qualified; use the wizard's actual
picture checks rather than assuming protocol support guarantees switching.

### HDMI presentation

On a Pi 4 running the 1080p50 kiosk, set `ZMALA_GPU_CAROUSEL=1` in the
terminal service environment and restart the service to try GPU motion.
The family carousel scales cached card layers with OpenGL ES on a dedicated
thread during movement. Tk keeps processing calls and remote input.
The compositor stays enabled. Moving cards use the same portrait filtering
and label styling at their endpoints as the resting cards. Tk draws settled cards and handles unavailable
layers or a missing accelerator. Remove the variable and restart to revert.

HDMI desktop resolution is independent of transmitted call resolution. The kiosk
prefers 1080p50 when advertised and falls back to 720p near 60 Hz. The shell
installer also supports explicit modes and automatic selection. Plymouth displays the logo/family word cloud;
firmware/HDMI negotiation may still produce brief blank screens. Original boot
files are saved as `*.before-zmala`; rescue consoles remain on other VTs.

If U-Boot is visible and the display loses signal during Linux startup, check
the DRM connector status over SSH while the fault is present. On a Pi 4 cold
boot, both Linux HDMI connectors reported `disconnected` and had empty EDID
data, while the Terminal service kept running. A fresh probe found the display
on `HDMI-A-1` and enabling 1280×720 restored the picture on the same port.
For explicit display modes, the kiosk repeats the hardware query up to three
times when Xorg reports disconnected HDMI and no connected display. It applies
the requested mode as soon as a connected output advertises it.

To recover a running session, identify the connector for the cable in
`/sys/class/drm/`. The following commands show the successful recovery on the
affected Pi. Use the actual DRM path and the output name and mode reported by
the XRandR query.

```sh
printf 'detect\n' | sudo tee /sys/class/drm/card1-HDMI-A-1/status >/dev/null
terminal_user=$(systemctl show zmalacall-terminal.service --property=User --value)
sudo -u "$terminal_user" env DISPLAY=:0 XAUTHORITY=/run/zmalacall-display/Xauthority xrandr --query
sudo -u "$terminal_user" env DISPLAY=:0 XAUTHORITY=/run/zmalacall-display/Xauthority \
  xrandr --output HDMI-1 --mode 1280x720 --rate 60
```

The kiosk owns display `:0`/VT7 and disables a competing desktop display manager.
Picom uses XRender/VSync with fullscreen composition. Supported Pi 4 Xorg drivers
receive the `msdri3` override in `/etc/X11/xorg.conf.d/21-zmalacall-pi4.conf` to
permit synchronized page flips; Tk buffering alone did not prevent scanout tearing.
The override is board/driver-specific. The Xorg 21.1 driver does not implement
the newer `TearFree` option. The Full HD carousel prepares nearby card sizes
while idle and moves cached cards on a 50 Hz schedule. Other layouts keep
60 Hz scheduling. Slow frames skip missed deadlines. Incoming calls show
rounded answer and decline buttons. A crossed-out camera indicates missing
video after the initial wait while audio remains available.

CEC adapter selection prefers connected EDID-bearing outputs, then enabled
scanout, retaining the current adapter when disconnected for standby wake.
An explicit observer `--device` stays fixed; saved restoration is not redirected
mid-call. Check TV input, cable, EDID, display service and observer selection before
forcing HDMI boot modes. A fresh supported image is preferable to Pi 3 migration
settings, which can retain obsolete display and Bluetooth configuration.

## Photos during calls

When server configuration advertises `call_photo_sharing`, `common/call_photo.py`
polls the authenticated current SIP Call-ID while IN_CALL. Network and JPEG decode
run off Tk; Tk owns the full-window, aspect-preserving black-backed image layer.
It covers received video and self-view while retaining both native surfaces and
the voice call. Remote volume/hangup controls remain available. The app sender
stops sharing; call end/change and expired leases also remove the layer.

The receiver accepts only bounded JPEGs (2 MiB, 1600 pixels per side), checks
revision and owner identity, and never extends its local deadline after a failed
request. Old servers without the capability flag are not polled. Display-fixture
tests cover resizing and retained surfaces; physical audio/video continuity must
be qualified separately on the deployed Pi.

`fetch_photo` performs the background request and returns a named `PhotoResult`.
Status requires a nonnegative integer revision, Boolean sharing and an integer
remaining time when supplied. Missing remaining time means zero. Polling has a
nominal one-second interval and permits one worker at a time. An unchanged revision
reuses decoded pixels. The deadline starts when polling begins and is capped at
12 seconds, so network and decoding time consume the available lease.

Expired status skips the image request. A transfer that finishes after expiry skips
decoding, and an image that expires before UI processing is never shown. Malformed
responses and request failures preserve the previous expiry. Worker-start failure
allows a later poll. The UI checks result ownership before changing the layer.

## Video and audio

Fresh profiles use 720p at 15 fps. Each terminal independently selects 480p
(640×480), 720p (1280×720) or 1080p (1920×1080), with 10/15/20/25/30 fps targets.
Legacy 360p maps to supported 480p. Media graph changes wait until idle;
framing and speaker volume have live controls.

| Resolution | Upload budget at 15 fps (kbit/s) | Receive allowance (kbit/s) |
| --- | ---: | ---: |
| 480p | 700 | 2000 |
| 720p | 1500 | 4000 |
| 1080p | 2500 | 6000 |

Upload is `ceil(base × target_fps / 15)`; receive allowance is independent of the
local FPS to support a faster peer. These are SDK bandwidth allowances, not
reserved network bandwidth or guaranteed quality. Camera exposure, scene detail,
codec/UI work and network jitter affect delivered frames. Read actual capture,
negotiated and decoded dimensions/rates, not just configuration or transmit counters.

Linux uses explicit C20 MJPEG capture, Pi `bcm2835-codec` H.264 encoding and
FFmpeg software H.264 decoding. It does not silently choose another camera or
HDMI audio when the C20 is absent. Camera format/size checks avoid the SDK's
YUYV/VGA fallback. The admin page offers no camera, microphone or speaker selector for the Pi.
Pi peers use H.264 with software decoding.

Capture keeps the latest pending frame. JPEG decode, framing and preview reduction
run on a separate worker with one waiting JPEG and one completed picture. The
H.264 decoder uses two threads and ordered compressed queues; arbitrary compressed
frame dropping would corrupt references. Encoding reuses buffers and scales only
when input/target sizes differ. Encoder overflow recovers with fresh headers;
recovery requests are coalesced. Queue count/age diagnostics exist; byte budgets
and bounded stuck-native shutdown remain outstanding.
When a damaged received access unit is discarded, its received SPS/PPS NALs
remain cached and precede the next intact unit. Discarding those setup NALs as
well can leave every later frame undecodable after an initial loss over a relay.
The native filter regression checks this recovery without submitting damaged
slices to the decoder worker.
Before the first decoded picture, the receiver also requests a keyframe once per
second. Waiting only for decoder errors can leave it stuck after ICE drops the
initial setup frame: accepting later inter frames need not report a fresh error.
Retries stop after a decoded picture and resume if the first-picture notification
is reset during a stream update.
The pinned TURN correction also retries TLS short writes and socket backpressure
through the shared `common/native/turn-write.h` helper. It polls in 100 ms steps
and shuts down the connection if a frame cannot finish within three seconds.
This avoids dropping the middle of large keyframes when the SDK's small socket
send buffer fills. The native TURN regression exercises exact output bytes,
retry buffer identity, timeout and closed/error paths.
The Pi correction also reads the actual operating-system socket error in the
TLS callbacks. The pinned SDK instead negates `send`/`recv`'s `-1` result and
mistakes temporary backpressure for a disconnected peer. Under video load that
can close the video relay connection while the separate audio connection survives.
`T-LLT-080` fills a real local socket buffer to EAGAIN, checks read/write retries
and peer closure, and fails against the original SDK callbacks before passing
against the correction. TLS verification and the three-second write bound remain.

The local preview shares camera capture, averages pixels before final display
scaling and uses NEON for common 2×/4× reductions with scalar fallback. Small
frames avoid another reduction copy. Drawing occurs for new frames/state changes
plus a 250 ms recovery refresh, rather than every empty ticker pass.
Current short Pi 4 checks established two-way 1080p20 when the peer camera exposure
could supply 20 fps; they do not qualify sustained 30 fps or uniformly low latency.
An old 15 fps observation is not a hard limit. Low-light exposure can limit capture
below its advertised format rate; a faster server does not fix that bottleneck.

C20 routing uses both core default audio-device objects and the pending call's
input/output objects, with readback validation. This matters when an incoming
call is created while USB is off: changing only core defaults leaves that call's
old HDMI route intact. Native references remain owned until all setters/readbacks
finish, then are released. Dial/answer refresh the devices before allocating call
parameters. Setup also retries missing C20 hardware after one second (other
engine failures retain the five-second retry).

On 19 October 2026, `tests/terminal/HLT/c20_audio_native.py` passed on term2
with its installed Debian SDK: a loopback incoming call initially selected HDMI,
then reported C20 input and output after rebinding and reaching StreamsRunning.
This checks native route selection; physical listening and USB wake timing are
separate checks. Run this opt-in test only with the terminal service stopped and
the C20 powered on; it uses temporary SDK data, no account credentials, external
peer or recording, and releases both cores afterwards.

C20 microphone input is 16 kHz stereo; playback is 48 kHz stereo. The speech
profile limits echo processing to the native input rate while retaining the
48 kHz Opus clock and playback resampling. Normal processing remains selectable.
Before loading Liblinphone, the Pi adapter selects the process-local
`linux/media/audio/c20-alsa.conf` policy. It retains the distribution configuration
for other cards and replaces the Nuroum C10 and C20 default PCMs with separate
capture/playback converters to its hardware rates and stereo S16_LE format.
The supplied ALSA card identity is retained, including after USB renumbering.
This avoids generic `dsnoop` opening the C20 input at its default 48 kHz and
keeps ringback/call conversion in software. Missing policy prevents SDK startup
with an explicit installation diagnostic. The real ALSA parser regression
expands both directions without opening hardware.
Echo cancellation uses a 500 ms window/automatic delay; assess real speech before
changing it. Packet counters alone do not establish intelligibility or acoustic
echo performance. Earlier USB/control timeouts require separate capture/audio
diagnosis; changing codec bitrate cannot repair a stalled physical device.

On 19 October 2026, a test terminal's C20 returned UVC/ALSA USB timeouts and failed device
opens. Stopping the terminal, cycling C20 power through the existing guarded USB
helper and restarting restored capture. The underlying timeout trigger remains
undetermined; this was an operational recovery, not a new automatic recovery
feature. After the first-picture keyframe retry change and Android 0.3.6's
deferred notification acceptance, four Pi-to-OnePlus calls showed remote video
at both ends (two app-closed, then two app-open, with the phone on cellular data).
The native filter regression passed, including a negative control against the
old first-picture behavior. See the [Android guide](https://github.com/toastfr35/ZmalaApp/blob/main/docs/android.md) for the bounded hardware run
and its limitations; it does not establish sustained C20 reliability.

On 25 October 2026, intermittent missing terminal video was reproduced together
with C20 UVC/ALSA control timeouts and failed camera/microphone opens. A guarded
USB power cycle restored the device. The C20 PCM policy above corrects the
incompatible generic capture configuration; it does not establish that every
possible USB timeout has the same trigger. Repeated real phone calls must still
check decoded images at both ends, including alternating callers and USB wake;
configured/sent FPS alone can remain nonzero when the camera has failed.
The C20 was also configured for USB runtime autosuspend after two idle seconds.
The host rule `linux/99-zmalacall-c20.rules` now keeps only that USB device awake
while powered, including after re-enumeration. This removes automatic runtime
suspend from the idle path; it does not change the opt-in guarded five-minute hub
power-off. Confirm `power/control` is `on` on the actual C20 USB device when
investigating an installation or upgrade.

Further checks on the same day reproduced a C20 stall with `power/control=on`
and zero runtime-suspended time. Independent, concurrent ALSA/V4L2 start/stop
cycles also reproduced audio-parameter failures and video `STREAMON` errors,
without either calling application. Runtime-suspend prevention alone is therefore
not a complete resolution of this intermittent device-control failure. A USB
power cycle recovers the tested unit; successful short call sequences cannot
establish that a particular workaround eliminates the fault. Trials of fixed-rate,
interface-close and settling-delay driver quirks were inconclusive; long control
runs also passed without those overrides, so they are not installed as fixes.
Moving the same C20 from a USB 3 port to a USB 2 port did not prevent recurrence.
After an initial playback-volume write, separate 40-cycle audio-duplex and
camera-only checks passed, but concurrent microphone/camera startup failed on
its fifth cycle. An additional control-message-delay trial failed on its
seventeenth combined-media cycle. These comparisons narrow the reproduction
conditions; they do not distinguish camera firmware, cable or host-driver faults.

The C20 camera worker waits for its microphone PCM to remain `RUNNING` for
750 ms before camera open, format negotiation and streaming. Size queries retain
the requested size without opening the camera. The readiness gate uses a
five-second deadline and 20 ms polling, and runs off the UI/media ticker. Stop
cancels and joins the worker; failed camera initialization releases partial
buffers and descriptors. This sequencing addresses a reproduced USB-control
startup interaction without changing the audio rates or relay policy.

The explicit hardware plan `tests/terminal/LLT/c20_media_cycle.py` requires the
terminal service to be stopped. It captures three seconds of native 16 kHz stereo
microphone data and plays native 48 kHz stereo silence, then captures 30 full-HD
MJPEG frames after the microphone has remained `RUNNING` for 750 ms.
Results contain aggregate byte counts; temporary
capture files are removed. Run it with the installed `c20-alsa.conf` policy and a
private `--output` path, specifying the intended `--cycles` count. This verifies
USB media startup, not speech quality, call transport or indefinite reliability.
On October 25 this staged hardware plan completed 50/50 cycles on term2 after
an initial playback-volume write. Native boundary tests also checked the
production worker's readiness reset, timeout, cancellation and cleanup paths.
The installed startup sequence also completed eight terminal/OnePlus calls in
alternating directions, including an app-closed call and two calls after verified
USB power-off/wake. Both ends displayed actual camera pictures in every call.
These bounded checks do not establish indefinite hardware reliability.

The eight October 25 calls with the startup sequence through the encrypted relay
made received video available about 2.1–3.6 seconds after answer at the terminal and 2.2–2.7 seconds at
the OnePlus phone. Phone measurements use its decoded-frame callback; the Pi
measurement uses the decoded-video gate sampled by its UI. These are bounded
samples with healthy C20 media, not a latency guarantee or display-scanout measure.
The earlier failed C20 control-stall case is excluded from that timing range.
In the captured successful trace, relay ICE checks completed about 1.9
seconds after answer, before the first usable video picture.

### Automatic framing

Framing defaults off, is per-terminal and currently supports the Pi C10/C20 only.
Windows leaves its view unchanged. The detector samples the uncropped picture
every two seconds, frames the group with margin, and limits digital zoom to 1–2×.
Zoom-in needs stable observations; new people outside the crop widen promptly.
Pan/zoom ease over about two seconds. Temporary misses retain people for six
seconds; no people or detector failure returns wide, with an eight-second native
watchdog. New calls start wide and discard previous session results.

At 2×, a 1080p source contains only a 960×540 crop enlarged to the output; digital
zoom adds no optical detail. People on a TV or in a photo can be detected too.
No images are normally saved or sent to the server for inference.

The installer prepares LiteRT 2.3.0 and a checksum-pinned SSD MobileNet V2 COCO
quantized model (Apache-2.0, 300×300 input). A lower-priority worker thread uses two
inference threads and one replaceable thumbnail slot; media never waits for it.
Session/sample tokens reject old results after toggles, size changes or calls.
The MJPEG worker crops YUV once for preview and encoder. With framing off/wide,
decoded frames pass through without a crop copy. CPU affinity is not restricted.
Repair an omitted/broken runtime from the installed project using
`sudo sh build_tools/linux/setup-auto-framing.sh`, then restart the terminal.
Source archives omit downloaded models/runtime; calls never download them.

## Appliance services, storage and peripherals

SD-card assembly, shared host identity/storage, A/B boot and whole-appliance
updates are owned by the separate Zmala repository. Its image guide describes
the current build steps and qualification limits. Host requirements use the
IDs maintained there. Consult that guide when changing an appliance image.
[Image build and host documentation](https://github.com/toastfr35/Zmala/tree/main/zmala_images)

The Terminal repository owns the application, its Pi adapters and the standalone
package installer. Appliance images provide their own host update services;
standalone installations use the application updater described below. Settings
communicates with either owner through the local update interface.
[Local update contract](../requirements/interfaces/terminal-host-update.md)

The following service, filesystem and 64 MiB journal instructions describe a
standalone package installation. Use the image repository's instructions for an
appliance's storage, boot recovery and complete-system updates.

```sh
sudo systemctl status zmalacall-terminal zmalacall-display zmalacall-pairing
sudo systemctl restart zmalacall-terminal
sudo systemctl stop zmalacall-terminal zmalacall-display
sudo systemctl start zmalacall-display
sudo journalctl -u zmalacall-terminal -u zmalacall-display -b
```

Use `disable --now` for both terminal/display services to disable autostart.
Display controls the separate compositor; CEC and pairing have separate services.
Application failures restart automatically, while explicit stops stay stopped.
Code is root-owned under `/opt/zmalacall/releases`; private state is in
`/var/lib/zmalacall`. `current` changes after preparation and `previous` retains
the old release. This is not transactional rollback of OS/configuration/data.

SSH is Ethernet-only after installation. Its nftables guard covers configured
ports, IPv4/IPv6 and traffic arriving over Wi-Fi even if addressed to Ethernet.
Preserve its include/service dependencies. The application runs without root;
scoped Polkit, input permissions and fixed-action helpers handle required hardware.

Journals are volatile/capped at 64 MiB; zram replaces SD-backed swap, `/tmp` is
RAM-backed and root uses `noatime`. Locks/status live under `/run/zmalacall`.
Enrollment, Bluetooth/Wi-Fi, settings, photos and SDK security databases remain
persistent. Export logs before reboot. To enable bounded verbose diagnostics:

```sh
python3 /opt/zmalacall/current/build_tools/linux/diagnostics.py 10
sudo journalctl -u zmalacall-terminal -f
python3 /opt/zmalacall/current/build_tools/linux/check-low-wear.py
```

Maintenance result authorization failures (HTTP 401/403) retire the pending result
without resubmitting a diagnostic or replaying its command. Transient failures
retain the existing lease for retry.

Periodic status includes available audio/video transport measurements, frame rates
and negotiated sizes. The Pi plugin supplies read-only encoder/decoder queue, drop,
peak, maximum queue-age and produced-frame counters for the current codec lifetime.
Sampling does not open media or consume frames. Older plugins and SDK sentinel
values remain unavailable; counters do not establish picture or speech quality.

Diagnostics expires after the selected minutes (maximum 60) or restart; use `0`
to stop early. The filesystem remains writable; this is not a read-only overlay.

### Argon fan

To enable fan control during package installation, use `--argon-one`.
Terminal and terminal+server images always use the Argon ONE Pi 4 V2 case.
Their build automatically provisions the call-only controller, I2C group/device
permissions and module loading. Assembly requires this configuration and enables
I2C in both slot device trees and the firmware configuration. There is no case
selection option for these images. Server-only images do not enable this control.
It is off outside connected calls, 55% during calls and 100% at 65°C during calls.
Hangup/stop requests fan-off. Reads/writes run off the UI thread. There is no
outside-call thermal override; firmware throttling remains active. Only I2C bus 1,
address `0x1a`, duty values 0–100 are used. Power-button/IR/vendor power-mode
software is not installed. An enabled competing `argononed` causes install refusal.

Hourly TURN credential renewal updates the existing idle core's relay policy and
replaces its superseded TURN authentication entry. It does not request USB power,
probe devices, recreate the core or refresh SIP registration. During a call renewal
waits until idle. Failure preserves the core and retries after five seconds; expired
credentials still block new calls. Real media/transport changes use normal preparation.
Successful renewal logs `Relay credentials refreshed without waking USB media`.

### Optional USB power control

Routine USB power transitions and shutdown restoration are quiet. Power-operation
failures and failed-off rollback remain reported in `journalctl -u zmalacall-terminal`.
Shutdown still restores shared USB power for charging. Runtime power telemetry
continues to drive the camera indicator and server status. The temporary wake-cause
tracing and periodic wake monitor have been removed; kernel USB disconnect and
re-enumeration events remain available in the kernel journal.

The Pi 4's external USB ports switch together, including the camera and charger.
The Server stores the selected mode and defaults to Always on. Both automatic
modes switch off the shared supply 60 seconds after the last call, audible
ringtone preview or camera-based setup activity ends. Camera and remote dock
also restores or retains power when the remote battery is below 25% or the
battery reading is unavailable. Camera only ignores the battery.
If a reboot restores power to a connected C10/C20, the idle Terminal
resumes USB power management even when the updater recorded a sleep hint.
Incoming and outgoing calls request wake before TV routing or call preflight.
Ringtone choice and ringtone volume wake USB when an audible preview starts.
Navigation, call-volume adjustments, muted previews and ordinary Settings
changes leave USB idle timing alone. Native media initialization and device
changes request power before probing. A stale app heartbeat keeps or restores
power. Another USB peripheral or an open camera or USB audio handle can block
power-off. The host helper excludes verified onboard HDMI playback from that
check, so the idle HDMI click stream can stay open.
Do not use with USB storage; disable before attaching extra equipment to an
unpowered port, where it cannot yet be detected.

Automatic switching requires the Pi 4 host helper. Enable it on a matching installed release:

```sh
terminal_user=$(systemctl show -p User --value zmalacall-terminal.service)
sudo sh /opt/zmalacall/current/build_tools/linux/install-usb-power.sh "$terminal_user"
sudo systemctl restart zmalacall-terminal
```

On a manually installed Terminal that already uses automatic USB power, refresh
the host helper with the same steps when moving to HDMI feedback. A Terminal
application-only update cannot replace the root-owned helper.

The helper deauthorizes C20 interfaces before switching; wake waits for camera/
audio enumeration, refreshes SDK devices on their owning thread and reapplies
volume. Operations run off-thread and fail toward power-on. A stop hook restores
power after app exit. Status is `/run/zmalacall/usb-power.json`. Wake adds device
startup latency before auto-answer; no electrical energy-saving claim is made.
After a failed shutdown attempt, the worker restores power and waits for a new
idle interval before trying again.

To qualify this on a Pi 4, select Camera only and let the camera power icon
show off. Browse contacts and adjust Click volume. Confirm the TV plays the
cues and the USB icon stays off. Preview a ringtone, then leave the editor
open and confirm the C10/C20 plays the tone and USB powers off 60 seconds
after it ends. At zero ringtone volume the same action should leave USB off.
From sleep, check a call in each direction for ringtone or ringback, two-way
audio and video, and confirm USB remains powered until 60 seconds after the
call ends. Repeat on the second HDMI port and after reconnecting the TV.

The webcam icon immediately left of the battery represents shared USB power. Its
gap before the battery matches the gap after Bluetooth. It uses the compact status
style: mint means powered, grey with a slash means off, and a grey question mark
means transitioning or unconfirmed. The helper checks all ports of both shared
hubs after switching; `powered` in the runtime JSON and the icon reflect that
confirmation, independently of camera/SDK readiness. Settings hides this strip,
and installations without the experiment omit the USB icon.

Disable while preserving power:

```sh
sudo systemctl stop zmalacall-terminal
sudo /usr/local/libexec/zmala-usb-power on
sudo rm /etc/systemd/system/zmalacall-terminal.service.d/usb-power.conf
sudo systemctl daemon-reload
sudo systemctl start zmalacall-terminal
```

## Verification and troubleshooting

Requirement-based unit tests live in `tests/terminal/LLT/`; system and integration
scenarios live in `tests/terminal/HLT/`. Their leading comments identify the test,
linked requirements, procedure and expected observations. Installer unit tests
are included in `make test-adhoc`, outside Pi runtime RBT coverage. They exercise release preparation with temporary
state, including restoration of directory mode 0700 after archive copying so an
imported directory cannot make enrollment credentials readable to other users. See the [development guide](general.md) for trace validation and
the generated trace report. Every terminal LLR has direct unit-test links and
every HLR has a system-test plan; validation rejects additions without a
corresponding test. This does not establish complete behavioral or hardware coverage.

`xvfb-run -a make test-hlt test-hlt-display` runs controller/HTTP/Tk integration
and the standalone display scenarios. The controller fixtures use real queues,
worker threads, input file handlers and persistence, substituting native devices,
CEC transport and privileged hardware writes. They cover stale replies, rejected
settings, remote releases, relative volume, notification persistence, USB wake,
fan transitions, TV restoration and framing cancellation. Inspect each plan's
limits before treating a result as device acceptance.

After a Pi reboot, run `sudo env ZMALA_INSTALLED_HOST_TESTS=terminal python3 -m
unittest tests.terminal.HLT.test_installed_storage -v` from a prepared checkout
to inspect effective storage policy. This is read-only and skips by default.
For real network/reboot acceptance, `tests/terminal/HLT/network_restart.py`
requires both Ethernet and a configured controlled Wi-Fi access point. Run it
as root with `--before --provisioning <profile>/provisioning.json --evidence
<private-path>/network.json`, reboot normally, then repeat with `--after`.
It binds authenticated requests separately to both interfaces and compares the
Wi-Fi UUID, terminal identity and boot ID. It neither reboots nor changes network
settings, and it does not retain credentials. Record the two results together.

Historical terminal rewrite evidence used the local generated path
`tests/coverage/terminal-rebaseline/index.html`; it is not distributed with a fresh
checkout. Generate current LLT execution evidence with `make test-llt` and
trace/plan reports with `make requirements`. Executed HLT and physical hardware
evidence remain separate from the plan matrix.

Portable tests do not operate the TV or prove native SDK compatibility. For real
rendering use `tests/terminal/HLT/render_cache_ui.py` (Linux under Xvfb);
`--benchmark` measures synthetic cache pressure. UI probes such as `settings_ui.py`,
`tv_setup_ui.py` and `terminal_languages_ui.py` exercise layouts without CEC.
`tests/support/terminal/run-native.sh` checks JPEG workers, preview pixels,
framing, stale tokens, camera-failure size retention, coalesced recovery, encoder
buffer reuse/exact-size scaler bypass and UBSan
paths; a Pi run additionally covers ARM NEON. The opt-in hardware resize scenario
is `tests/terminal/HLT/test-video-resize.c`; its header gives the build command
and idle-device prerequisite. Native size readback and QR-worker lifecycle checks
also live under HLT and require the installed SDK.
Exploratory encoder/decoder probes in `tests/adhoc/native/` require the native SDK.

Live HLTs and shared fixtures under `tests/support/terminal/` can use real cameras/accounts: read their
entry points first, use disposable accounts, and stop any normal terminal whose
registration/camera would conflict. Launcher integration tests start/stop actual
terminal processes.
Restore normal services and volume after tests. Run hardware HLTs separately and
record their IDs/platform/results; a portable pass does not qualify them.

| Symptom | First checks |
| --- | --- |
| No TV image | Power/input/cable, `zmalacall-display`, EDID and selected HDMI/CEC adapter |
| Remote unavailable | Charge/power, BlueZ pairing/adapter state, pairing service and input-device readiness |
| Server QR rejected | Current URL/token/ID, reachable server, correct QR and account association |
| Pixelated/slow video | Actual negotiated/captured dimensions, exposure, bitrate, CPU/thermal state, jitter/loss |
| No C20 audio and video | Kernel USB errors and independent capture/audio probes before blaming SIP or codecs |
| Call connected but no sound | C20 connection and effective call routes, actual decoded levels and physical listening in both directions |
| Old backup rejected | Follow server re-enrollment recovery; do not disable revision checks |

Long idle/repeated calls, USB reconnect/power faults, network loss, CEC across TV
models, echo/listening and intended-user readability still need physical acceptance.
Keep failures distinct from old tests on different hardware. Remaining engineering
work is in [the historical engineering notes](https://github.com/toastfr35/ZmalaCall/blob/main/astra.md).


## Secure relay transport

A server can select `secure_calls.mode = tls-relay` in its authenticated HTTPS
configuration. The terminal disables SIP UDP/plain TCP, enables SIP TLS, verifies
the server certificate and name against the local CA bundle, and requires SRTP
for outgoing and incoming media. ICE gathers TURN candidates through TLS on the
configured port (443 by default) and forces relay selection. Separate SIP/TURN
ports support a single public server IP. Network failure does not trigger plaintext fallback.
The installed trust store is authoritative; a server response cannot supply a CA.
For a private deployment, install its CA in the OS trust store before enrollment.
`SSL_CERT_FILE` can select a locally administered CA bundle for both HTTPS and SIP.

Configuration validation rejects incomplete or expired TURN credentials and secure
configuration received through an HTTP enrollment. Re-enroll using the server's
new HTTPS QR code when changing deployment mode. Hourly credential changes pass
through normal configuration application even when the server revision is unchanged;
they rebuild the core only while idle, preserving active calls. Dial and answer
recheck expiry on the running core before opening media, even after a polling outage. An offline cache with expired
credentials cannot start a secure call; reconnect to the configuration server.
The normal user call and answer controls do not change.

Debian Trixie mediastreamer2 5.3.105 has a fragmented TURN ChannelData padding bug
which breaks SRTP authentication. `build_tools/linux/build-turn.py` fetches pinned,
SHA-256-checked upstream source, applies the framing, complete-write and socket-error
patches under `linux/native/`, and builds
a process-local interposition library under `linux/turn-runtime/`. The original
parser must reproduce the defect; the corrected parser must pass 3,804 chunk sizes.
The socket callback fixture must likewise fail on original EAGAIN handling and
pass with the correction, including a successful retry and real peer closure.
The installer runs this build on the target architecture and retains upstream source
and test evidence. It does not replace the system SDK library. Upstream source is
AGPL-3.0-or-later, with its original notices retained in the downloaded files.

The Linux launcher checks the exact installed Debian SDK package version before
loading this library with `LD_PRELOAD`. A version mismatch stops startup and requires
rebuilding/requalifying the correction. Secure mode refuses to run without the loaded
correction. Ordinary LAN-only source launches can run without it. No ARM binary or
local SDK source download is committed. See the server guide for endpoint routing,
certificates, coturn configuration and network limitations.

## Android companion accounts

Zmala Phone uses the same palette and logo with an **App** account. Pi enrollment still requires a **Terminal** account. An account cannot belong to both; changing its type revokes its previous device and SIP credentials and requires a fresh setup QR. Zmala Phone supports LAN or encrypted relay calls and Firebase incoming alerts while closed. A blue App contact can be reached through push without an active SIP registration; delivery still depends on notification permission and connectivity. Both clients must use HTTPS enrollment when secure mode is enabled. See [Android implementation](https://github.com/toastfr35/ZmalaApp/blob/main/docs/android.md) for build and qualification status.


### Contact presence colours

Contacts distinguish confirmed activity from unconfirmed push delivery: **Available**
(green) means a current SIP registration remains reachable under the server's
five-second checks; **Try calling** (blue) means only push eligibility remains;
**Offline** (red) means neither. Both green and blue permit an attempted call.
A push registration is not proof that the app is installed, online or ready to answer.
The API adds `presence` (`available`, `push`, `offline`) to full, delta and preflight
responses; `online` remains true for both callable states for older clients.
Terminal live information expires after six seconds without a successful refresh,
and cached configurations discard both live fields. Android clears the directory
when a configuration refresh fails. Name buttons show a smaller status line;
terminal cards show the status with a check, question mark or cross. New terminal
labels are translated in English and French, with English fallback elsewhere.

Terminal cards reserve a 56-pixel status area below the name, with separate
regions for the symbol and shaped label. Text fits within 48 pixels vertically
at no less than 11 points; exceptionally narrow cards elide overflow while keeping
combining marks with their base. French status phrases fit in full in the 720p
and full-HD three/five-card TV layouts. Animation uses the smallest card's label
width to reuse shaped images without overlapping the symbol. The display HLT
checks actual text/icon bounds, rather than only the coloured band's rectangle.

Incoming callback requests from a current app contact show a persistent yellow flag banner over that contact portrait, including adjacent cards. The localized callback-requested label stays separate from the name and availability. The flag disappears when the server reports cancellation or completion. Outgoing requests keep their existing return-arrow tag and cancellation controls. Neither marker starts a call.

When an outgoing call ends before answer, including timeout, refusal or caller cancellation, the terminal offers to request a callback from the same contact. Green submits the request; red returns home. It waits for media teardown, does not repeat an existing pending request, and does not show this question after a connected call or declined incoming call. Late native events cannot dismiss the offer or start a cancelled call.

### Sound and settings verification on 26 October 2026

The candidate passed 506 portable terminal LLTs (11 platform-specific skips),
the two real-Tk feedback/remote controller HLTs and the Settings display scenario
across all 16 languages at 900x620 and 1280x720. Thirteen focused server tests
checked field validation, independent defaults and legacy language migration.
`make lint requirements` passed with reciprocal code/test traces intact.

On term2, the user confirmed immediate first-press feedback with the warmed
stream, approved the lower navigation pitch and confirmed the rising green cue.
The compact black overlay was inspected over the live carousel. The isolated
T-HLT-034 native call test also passed on the C20, restoring both routes from an
obsolete HDMI output before connected streams. This checks native routing, not
acoustic quality. Fresh phone-to-terminal call-volume and video acceptance is
pending because the phone was unavailable. The final bounded audio-first handoff
has automated lifecycle coverage; term2 logged first-frame submission in 5-12 ms
and the user confirmed that the sound now precedes carousel movement and feels right.

On 27 October, further feedback optimization passed 509 terminal LLTs on Linux
and Windows (11 Windows platform-specific skips), both feedback/remote display
HLTs and `make lint requirements`. The Linux ringtone regression now explicitly
checks that SDK ringing stays disabled on Linux and retains its legacy Windows
behavior when a core is replaced.

On term2, preparing the complete PCM bank took 562 ms once on the background
worker and used 2,747,304 bytes for its frames/indexes. Warm lookup measured
about 1 microsecond. The C20 accepted 120-frame periods and a 240-frame buffer
(2.5 and 5 ms). Twelve alternating navigation presses logged first-frame handoff
in 2.3-4.6 ms; 773 PCM status samples remained RUNNING with one start timestamp.
The pipe held 2.5 ms of PCM instead of 5 ms. These are software/driver measurements,
not an acoustic button-to-speaker latency measurement.


### Uploaded portrait animation

`portrait_animation.py` automatically handles downloaded GIF portraits, without a
name/hash catalog or private launcher. GIFs are validated by the photo worker before
atomic publication: 480 × 480, at most 16 MiB, 2–72 frames and 5 seconds. A selected,
settled carousel card plays once, holds its final frame and replays after reselection.
Moving cards, confirmations and calls use the ordinary static first-frame rendering.
Settings and navigation interrupt playback. Setup, calls and closing clear retained frames.
One background decoder starts preparing GIF frames when the carousel loads,
prioritizing the selected portrait. A 48 MiB cache holds preloaded PNG frames.
The Tk thread creates at most four images per tick for the selected portrait and
changes only its tagged canvas item. An LRU limits retained Tk animation pixels to
64 MiB, in addition to the ordinary renderer budgets and native allocation overhead.
Missing downloads remain retryable; invalid bytes keep static/initials fallback.
The private D-drive prototypes must be disabled when testing the supported player.

Portrait bytes are validated by `portrait_validation.py`; `photo_cache.py` owns
scheduling and atomic publication. Contact changes prune obsolete queued downloads,
and the worker checks current contact ownership before publishing a late result.
Only one request runs at once; retry backoff applies only to current portraits.
`media_diagnostics.py` reads native media snapshots independently of engine setup
and always releases each acquired statistics reference, including on getter errors.


## Nuroum C10 and C20 compatibility

The Pi accepts either one C10 (USB 0525:a4b0) or one C20 (0525:a4ad).
`linux/nuroum.py` centralizes name matching and fresh ALSA card lookup. Camera,
microphone and speaker selection, setup presence and USB readiness accept both;
HDMI and unrelated devices remain excluded. Missing or multiple supported sound
cards fail closed for standalone playback. Connect one supported device at a time.
The existing `c20_speaker_volume`, environment variables and module names remain
compatible configuration identifiers for either model.

Both models expose stereo S16_LE microphone input at 16 kHz and speaker output at
48 kHz, plus 720p/1080p MJPEG at 30 camera fps. Both use explicit asymmetric ALSA
profiles and the staged microphone-before-camera startup. Playback hardware gain
is fixed at each model's maximum (+12 dB for both C10 and C20) while streams
retain independent software levels. The default is reapplied after startup and USB wake. Hardware
mute is preserved. Runtime suspend is disabled for either USB identity; the hub
helper still refuses to cut power with unrelated peripherals or open streams.

Earlier measurements in this document were made with a C20 and do not constitute
C10 qualification. The model-parameterized physical cycle and native loopback
audio plans can now be run with either device. C10 results are recorded separately.


C10 qualification on term2, 30 October 2026: ten staged 1080p MJPEG/microphone/
silent-speaker cycles passed, followed by three guarded USB power cycles. The
native loopback call asserted C10 input/output after replacing HDMI routes; both
ALSA profiles and udev policy passed their real Linux parser checks. Native camera
catalog tests exercised both models, and the worker's C10 microphone gate passed.
A real incoming call from the OnePlus displayed the C10 video on the phone and
logged C10 input/output routing on term2. This did not independently verify
acoustic listening quality, phone video on the TV, or eliminate the separate
intermittent Samsung wake problem. Auto-answer was restored off afterward.
Private captures and logs are retained under `build_tools/tmp/c10-*` and
`build_tools/tmp/tv-real-calls/c10-phone1-*`; they are not release assets.
The Pi incoming-call screen shows two distinct controls beneath the caller: green with a check mark and the localized Answer action, and red with a cross and Decline. Both remain visible alongside an automatic-answer countdown. Colours match the remote buttons; symbols and action labels make the choices clear without relying on colour alone. Only the Windows terminal shows ENTER; remote disconnection does not select keyboard hints.

Live C20 ALSA readback on term2 (31 October 2026) confirmed its PCM hardware
range is -28 to +12 dB, matching the C10. Both now use +12 dB by default; the
previous C20 0 dB setting was below its supported maximum. The separate call,
ringtone and button-sound levels still attenuate their respective streams.


### Voice-volume scale

The Pi call-volume overlay still uses 5% steps. `sound_levels.call_gain_db` maps
0% to mute, 5% to -16.8 dB (the previous 40% setting) and 100% to 0 dB. Nonzero
steps are evenly spaced in dB; legacy positive integer defaults below 5% use
-16.8 dB. The existing saved percentage remains unchanged, so most intermediate
settings sound louder after updating. C10/C20 hardware remains at +12 dB.
Ringtone, outgoing ringback and button feedback keep their independent old curve.


### Hardware construction boundary

`common/platform_services.py` constructs the fan, USB-power and TV-control adapters
for `Terminal.make_platform_services()`. The application still owns shutdown
ordering. Windows now receives explicit desktop substitutes for these Pi-only services;
they perform no hardware I/O and leave ringing to the Windows call engine.
The desktop uses labelled TV simulation even if a pairing environment variable
is inherited. Other device construction remains to be migrated. Tests replace the factory
without patching hardware classes in the UI module.

If platform construction fails, the factory closes already-created services in
reverse order before propagating the startup error. Normal shutdown remains owned
by the application.

The same platform boundary selects remote input, feedback audio, pairing/camera
status and TV-check transport. Windows uses desktop substitutes and TV simulation; these
factories do not import Pi adapters on the desktop. Fan, USB-power and television
interfaces are structural protocols, while the application retains shutdown ownership.

Callback request state belongs to `common/callbacks.py`: it owns the request list,
seen alerts, mutation serial and revision. HTTP workers capture configuration and
queue references, never the terminal UI. Named results return to the UI thread;
the owner rejects obsolete generations/serials and prevents older polls undoing
an acknowledgement. Call/screen controllers retain navigation and rendering only.
Factory reset invalidates callback work before a new enrollment is applied.

`common/server_sync.py` performs background Wi-Fi and configuration polling from
captured inputs and emits named configuration/network results. ManagementLoop
retains scheduling, busy flags and UI dispatch. Enrollment generations invalidate
results; callback revisions prevent stale poll resurrection. Reports deep-copy the
captured status so later UI mutations cannot alter queued diagnostics. Workers
have no reference to the terminal, widgets or hardware controllers.

`common/config_changes.py` classifies validated snapshots without side effects.
ConfigurationUpdate carries live language/framing and caller permissions plus the
credential-only renewal decision; MediaSnapshot compares applied SIP, transport,
resolution, frame rate and audio profile before rebuilding. ConfigurationControl
still owns idle deferral, retry deadlines and committing the applied revision only
after success. Revocation during ringing remains immediate.

The engine creates one `MediaAdapter` for its lifetime. The adapter owns the native
plugin, framing worker, applied speaker-level cache and decoded-frame probe timer.
Plugin configuration receives only DLL/core handles, FPS and framing policy; it
no longer writes resource fields into Engine. Device routing helpers still use
native engine operations on the core thread. Shutdown stops framing first, then
ends calls/stops/unrefs the core, then releases the plugin reference. If native
teardown fails the plugin stays retained, preventing dangling callback pointers.

`common/tv_session.py` owns saved call/browsing baselines and restoration policy.
It consumes observations and explicit time values without doing I/O. TVControl
owns CEC/network execution, fresh observations, locks and cancellation tokens.
Unknown power/input remain unknown: a command acknowledgement cannot establish
visibility. Manual source/off observations discard the browsing lease, and
consecutive calls inherit the original baseline. Setup resets session policy via
an explicit transport method rather than changing its individual state fields.

Ambiguous CEC power replies require a fresh paired-driver query before saving the pre-call baseline. The observer heartbeat does not date its remembered power report. Unknown fresh power cannot authorize standby during restoration. Settled direct CEC replies remain usable.

Pi installer payloads exclude local Floorplan, cache and VCS directories. Archive regression checks cover the current runtime modules; installer checks remain separate from product runtime requirements. Installation builds generated assets before root-owned deployment and preserves persistent device/account data.

### Automatic application updates

The Pi installer provisions a root-owned updater under
`/usr/local/lib/zmalacall-updater`, independently of application slots under
`/opt/zmalacall-updates`. A once-per-boot recovery unit selects the durable confirmed
application before terminal startup. The updater downloads compatible signed
releases, prepares them in a dedicated unprivileged sandbox, and activates after
safe inactivity. It never invokes an OS installer or package manager. The stable
updater in a new installation reads [Terminal releases](https://github.com/toastfr35/ZmalaTerminal/releases).
It checks once per day at local midnight, with a catch-up check after a missed
day. Settings > Updates checks immediately. Green confirms the specific offered
release and requests activation as soon as the normal safety guards permit it.
The update screen places each sentence on its own line and keeps the download
bar below the message.
Confirmation waives the inactivity timer. Calls and setup still take precedence.
Existing standalone installations need a trusted package installer run to gain
the new privileged command endpoint. Appliance images use their own host updater.
Existing installations that still use the ZmalaCall feed require a package-level
upgrade to install the new stable updater. Back up enrollment and settings before
any package-level migration.

Host compatibility level 3 places display-cookie setup, pairing, compositor and
passive CEC and fan-cleanup files under `/usr/local/lib/zmalacall-terminal-host`. Their services
never execute a candidate's boot helpers. The manual installer provisions these
before first service startup; older prototypes need one trusted bootstrap
update. Ordinary application payloads do not replace this privileged host layer.
The installer also migrates the optional root USB stop hook to maintenance-aware
restoration. Active trial/recovery fencing suppresses all USB operations in that
hook; ordinary service stops still restore power.

`update_package.py` authenticates canonical Ed25519 manifests, compatibility,
sequence and exact package size/digest, then admits only bounded regular files in
approved paths. The public trust registry is root-owned; signing material remains
in the release workflow. Native preparation reuses installed framing dependencies,
builds offline pinned corrections, and starts/iterates/closes a native core using
disposable account-free data with devices and networking isolated. Prepared trees
reject links and special files before root metadata writes.

`update_client.py` acknowledges fresh root-owned requests only after calls,
setup/settings, held input, active workers, USB transitions and TV restoration have
finished. The app fences calls/input and holds USB/TV shutdown behavior before
acknowledgement. Sleeping media remains passive across consecutive restarts until
genuine user/call activity. Configuration and console polling pause during trial.

`update_runtime.py` checks heartbeat ownership, freshness, service cgroup and working
directory. `update_supervisor.py` requires a stable same-process UI heartbeat and
rejects restarts/timeouts. Recovery never briefly releases maintenance fencing.
The UI publishes readiness after its complete event/render cycle, so repeated
cycle failures cannot keep a broken trial healthy.
The independent Pango/Tk display survives app replacement, uses the selected
language and sends no TV/USB commands. Background preparation stays quiet.

Before a trial, the stopped application's persistent data is durably copied into
a private same-filesystem checkpoint. Passive trials that change it are rejected.
Rollback uses atomic directory exchange and a durable transaction marker to avoid
swapping failed data back after interrupted recovery. Completed checkpoints are
collected; confirmed, previous and pending application slots remain protected.

The updater reads active profile enrollment and reset markers before legacy
bootstrap data. Credential-isolated HTTPS without redirects/proxies carries the
shared server feed and independent status reports; GitHub/CDN requests carry no
device credentials. Network reporting cannot prevent local recovery.

Qualification procedures and the initial checkpoint are in
[terminal-update-qualification.md](terminal-update-qualification.md); subsequent
executed hardware evidence is recorded in
[issue #131](https://github.com/toastfr35/ZmalaCall/issues/131).
Process-death recovery passes do not constitute physical SD power-loss evidence.

### Combined server setup

At the server QR prompt, scan the [Activate Server sheet](leaflet/activate-server.pdf).
The terminal starts the server on this box, enrolls with it, and opens Server
Configuration. Return via Settings to see the local administration address and
QR, or test a configured public HTTPS interface with a phone using mobile data.
For remote calling, place a real app call and confirm two-way sound and video
before recording the result.

### Windows settings acceptance

The Windows adapters recovered from `toastfr35/ZmalaCall` support the shared Tk
UI. Use an isolated fixture without the native call SDK or live server:

```powershell
$env:TEMP = 'W:/git/zmala/tmp/terminal-settings'
$env:TMP = $env:TEMP
python tests/support/terminal/run_display.py tests/support/terminal/settings_preview.py
```

Set `$env:ZMALA_PREVIEW_SERVER_CONFIGURATION = '1'` before launching to
simulate an activated combined box. The preview uses example addresses and
opens Server Configuration. From Contacts, hold Escape for seven seconds,
then select Server Configuration immediately before Maintenance and press Enter.

Left/Right selects; Enter is green; Escape is red; F11 toggles fullscreen.
The fixture opens Settings on USB power. Information shows sample OS, IP and account
details. Set `ZMALA_PREVIEW_ACCOUNT_PORTRAIT` to a local image to show a portrait.
Maintenance simulates shutdown, reboot and factory reset. USB power and TV setup
save to the in-memory Server substitute. Verify five visible setting icons and saved values, each editor's
accept/cancel return to the same card, exit confirmation and the seven-second
Escape hold from Home. TV setup offers the real model selector and test question,
then simulates standby/wake and input changes, labelled Windows TV simulation.
The user still confirms each outcome. No CEC or network TV commands are sent.
Ringtone selection previews audio through the Windows sound device; each new
selection stops the previous sample. To use a local acceptance library, set
`ZMALA_PREVIEW_RINGTONE_LIBRARY` to a directory containing `manifest.json`
(rows with `sha256`, `name`, `file`) and its WAV files. The recovered acceptance
catalog uses “Melody” for the previously misnamed ringtone. The library is local
test data, not a change to a live Server catalog.
Windows does not qualify physical CEC, Pi audio or native call media.

### Calling Astrid

1. Use the server's HTTPS administration page to configure an OpenAI project
   key for the enrolled terminal. Check the Astrid switch on the server or
   in terminal settings. With no key, or with an older server, calls to
   family members remain available without Astrid.
2. Open **Family calls**. Pending callback requests take priority. Otherwise
   Astrid is the first contact. Select her with green and wait for the
   microphone indicator before speaking. The USB microphone and speaker
   handle conversation audio. Leave a short pause between turns.
3. Speak French when the terminal language is French, or English for any
   other language. Each new conversation picks up the current language.
   The English voice is Marin. Names and TV programme titles stay as listed.
4. Press red to leave. An incoming family call takes priority over Astrid.

**Captions** are off initially. Enable them on the terminal or server to
check what Astrid understood and read the reply. With captions off the
portrait is centred and routine state text is hidden. Results can still
appear beside Astrid. For instance, ask for a shopping list, instructions
or a web search. Use the arrows to page through a long board and green to
dismiss it. Check the displayed sources for research answers.

With television configured, try these requests.

| Request | What happens |
| --- | --- |
| “Put the news on” | Astrid checks the live guide. If there are several matches, name a channel when asked. |
| “What's on tonight?” | The terminal shows programme results from its own guide. |
| “Record that programme” | Review the channel and time. Confirm on a later turn with an explicit yes or use green. The single-tuner overlap and storage rules still apply. |
| “Play my recording” | Choose a title if several match. An explicit playback or watch request starts playback directly. |
| “Cancel that booking” or “Delete this recording” | Check the item on screen and press green to confirm the change. |
| “What's playing on my radio stations?” | Astrid checks the saved stations. Some streams provide no track information. Name a station to start it. |

**Privacy.** Live conversation uses OpenAI over the Internet and can incur
charges. Users of one terminal share the household profile and memories.
Astrid does not identify speakers. Relevant notes can be sent with a
request or spoken aloud. Use the server to review notes or disable learning.
The terminal keeps a private copy of memory and retries numeric usage reports
for the same enrolment only. Removing a key stops new sessions. A lost
connection can delay usage reporting.

### Internet radio

In TV mode, **Radio** appears between channels and recordings when the
server supplies favourites. Use the arrows to choose a station and green
to listen. While listening, the arrows change stations, the middle button
opens HDMI volume, and green or red returns to the station list. Radio
pauses for calls. No TV tuner is needed for a stream.

After 30 seconds of continuous playback the entire picture goes black.
Audio continues. The first button only restores the picture. Press again
to change station, adjust sound or leave. The timer starts again after
waking or changing station. For a missing station check the server's
favourites. For a stream that will not start check Internet access and
the decoder, then try another station.

### Assistant development and packaging

The native terminal handles the calls UI, audio and media controls locally.
The live session uses GPT-Live 1.2 with GPT-6.1 Terra for delegated work.
No PC, local web server or browser is needed on the Pi. The Linux installer
provides PyAV, NumPy, SciPy and the Python websockets client. On an older
development image check the packages in `build_tools/linux/dependencies.txt`
before replacing the application alone.

The package includes the assistant runtime, radio art and board resources.
An optional locally rendered portrait adds mouth, eye and expression
animation. Without it the terminal shows an audio-reactive indicator.
To prepare frames on a development PC, run
`python render_astrid.py PATH_TO_MODEL.model3.json` with a locally licensed
model and its rendering dependencies. Keep model files and rendered frames
out of Git and release packages. The Pi can load the 26 PNG frames
(`0-0.png` through `1-12.png`) and optional expression atlas from
`/var/lib/zmalacall/kei-frames`.

Run `make test-assistant` with the dependencies in
`build_tools/assistant-test-requirements.txt` for offline checks. On Windows,
use `python -m zmala_terminal.windows.radio_preview` for the station picker
or `python open_native_kei.py --audio-test` for a headset check.
`--french-test` adds transcription and replay. `--live` uses the developer's
local OpenAI key in `~/openai-api-key.txt`. Treat live and transcription
tests as billable. Demo and comparison modes require separate local media.
Never commit keys, voice recordings, transcripts or household notes.

### HD television playback

The Pi 4 player decodes HD H.264 pictures in parallel and deinterlaces interlaced
HD at frame rate. A bounded queue lets decoding continue while HDMI waits to
present each frame. The short tuning probe sometimes reports the codec before
picture dimensions are available, so H.264 with unknown height also uses this
path. The player logs presented frames per second, late drops, process CPU and
GPU render time every 15 seconds. On a 1080i25 service, the target is 25 video
frames per second on the 50 Hz output.

### USB recording storage

For a development kiosk, mount the dedicated drive by filesystem UUID at
`/mnt/zmalausb` and create `Zmala/Recordings` on it. Give the terminal
service write access on the drive only. Leave the underlying mount point
root-owned and read-only to the service. Set `ZMALA_TV_USB=1` in the
terminal service environment and restart it. The administrator provisions
the mount separately. No formatting is required.

The terminal checks the target at capture time and keeps 512 MiB free.
A missing, read-only or full drive skips the booking with an error. There
is no automatic fallback. The guide, schedules and resume positions stay
internal. Earlier internal recordings keep their paths. Leave the drive
connected during recording and playback.

### Remote recording guide

An enrolled terminal supplies the current and upcoming seven-day listings
for a channel when an administrator selects it on the server. The terminal
uses cached tuner data, so browsing does not interrupt viewing or recording.
The available time span depends on the broadcaster and the last guide refresh.

### Optional TV preview on Windows

Run `python -m tests.support.terminal.tv_preview` from the checkout with the Windows
Terminal dependencies and Pillow. This isolated fixture starts in French with TV enabled.
The preview uses 21 French TNT channel identities and fictional programmes.
The date and clock follow local time. The guide starts at the half-hour
containing launch time and advances with the local clock. Calls and
Settings use the existing Terminal language controls. TV labels stay French.
F2 switches between the four fixed home cards and the existing contacts-first
experience. The switch is temporary. No production setting or device is changed.

Add `--presenter` for testing with a slide remote that sends Page Up/Down
or Left/Right. Focus the preview and tap Previous or Next to move. Hold
Next for at least 0.65 seconds and release to select, or hold Previous and
release to go back. This needs separate key-down and key-up events from
Windows. Enter and Esc remain available. In this mode Page Up/Down moves
one row at a time in the schedule and replaces the usual day jumps.

On Windows, installing the optional `hidapi` Python package also enables
Presenter+ Mute (green), Teams (red) and Pointer (Space) with `--presenter`.
The preview reads only the Presenter+ button interface and acts on reports
while focused. Windows may still perform its own Teams or mute actions.

Use left/right to choose, Enter for green, Esc for red and F11 for full screen.
Hold Esc (red) for seven seconds on home or contacts to open Settings.
The progress display starts after two seconds. The portrait count controls the
Family calls carousel. Home always shows four fixed cards with a moving frame.
The preview keeps changes in memory and omits hardware, maintenance, update
and system information pages.

* Chaînes TV opens the now-and-next guide directly. Long now and next
  titles end with an ellipsis before the column edge. Returning to the list
  restores the last highlighted or tuned channel for this session. If the
  channel is no longer visible, the first visible channel is selected. Eight alternating grey
  rows show channel numbers, logos and the current and next programmes.
  Arrows scroll through all 21 stations and wrap at either end. The bar at
  the right marks the visible part of the list. Enter opens a choice of
  Regarder (watch now) or Voir le guide (seven days). Each dialog shows
  the channel logo. Arrows cycle through the main actions, with dark green
  marking the selection. The red Retour button represents red or Esc only.
  Live channels fill the screen without overlays. Use the arrows to change
  channels. Tap Pointer or Space to open the simulated call volume bar.
  Arrows adjust by 5%. Pointer, Space or red closes the bar in place. Enter
  and Esc both return directly to home, including after tuning from the guide.
  The previous window mode is restored. The TV menus omit keyboard hints.
  The seven-day schedule begins with the current simulated programme.
  The channel logo precedes the
  clock. The day appears once, centred on its visible rows. Green marks
  the current programme and its remaining minutes (e.g. + 30 min). Future rows show full
  durations. The purple outline tracks the selection independently. Backgrounds
  alternate by start date. Arrows move one row and Page Up/Down jumps one
  day. Enter on the current programme tunes in.
  The schedule shows day, start time, duration and title. A miniature VHS
  cassette marks programmes in the recording list.
  For future programmes choose Enregistrer or Ne pas enregistrer. Existing
  bookings offer Annuler l’enregistrement or Maintenir l’enregistrement,
  defaulting to keep. Red dismisses the dialog without changes.
* When two programmes overlap, a dialog shows the existing booking, its channel
  and times. Only one programme can be recorded at once. Back-to-back bookings
  are allowed.
* Recordings lists programmes by descending start time with channel logos.
  Use the red Back button at the bottom right, the remote's red button or Esc
  to return to the TV home screen. The button also appears on an empty list.
  Dark yellow means scheduled, dark red means recording and dark green means
  completed. Each state also has a text label. Stopping and removing an
  in-progress sample requires confirmation.
  Enter opens the available actions. Play a completed programme and press Enter
  to pause or resume. Delete and Cancel recording require confirmation.
  Esc backs out one level.
* Family calls opens the Terminal contacts. Confirm twice to simulate a call.
  Press I while browsing or watching to simulate an incoming call from Alice.
  Enter answers and Esc declines or ends the call. Check that playback returns
  to the same scene and a paused recording stays paused.

* Éteindre la TV simulates TV standby with a black screen. A new button
  press after two seconds wakes to home with Chaînes TV selected. Earlier
  presses and held repeats are consumed. Incoming calls wake the preview.

On a Linux test terminal, explicitly add `--hdmi-cec` to send real standby
and wake commands via the connected HDMI adapter using cec-ctl. The default
preview does not send them. This action leaves the host running.

The preview substitutes hardware and services. It does not tune broadcasts,
store recordings, produce TV audio, time-shift live video or place real calls.
