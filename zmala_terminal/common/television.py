"""Television state and single-tuner scheduling. Only the Tk thread mutates state."""

import json
import os
from pathlib import Path
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from zmala_terminal.common.json_storage import write_json

USB_MOUNT = Path("/mnt/zmalausb")
RECORDING_WAKE_SECONDS = 30
RECORDING_PADDING_SECONDS = 120
RESERVE = 512 * 1024 * 1024


def read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return default


def ensure_recording_mount():
    if USB_MOUNT.is_mount():
        return True
    try:
        subprocess.run(
            ["sudo", "-n", "/usr/bin/systemctl", "start", "mnt-zmalausb.mount"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        pass
    return USB_MOUNT.is_mount()


def recording_readable(path):
    path = Path(path)
    if USB_MOUNT in path.parents and not ensure_recording_mount():
        return False
    return path.is_file()


def recording_state(path):
    try:
        return "recorded" if path.stat().st_size else "failed"
    except OSError:
        return "failed"


def guide_with_simulcasts(channels, events):
    guide = {}
    for sid, start, end, title in events:
        guide.setdefault(sid, {})[start] = (start, end, title)

    # Match the Freeview logical channel pair AND the full service name.
    # Regional suffixes are significant, including in names like BBC ONE NE&CHD.
    sd_numbers = {101: 1, 102: 2, 103: 3, 104: 4, 105: 5, 106: 9, 107: 23, 203: 201, 204: 202}
    for channel in channels:
        number = channel.get("number")
        name = channel["name"].strip().casefold()
        if number not in sd_numbers or not name.endswith("hd"):
            continue
        sd_name = name[:-2].rstrip()
        matches = [c["id"] for c in channels if c.get("number") == sd_numbers[number]
                   and c["name"].strip().casefold() == sd_name]
        if len(matches) != 1:
            continue
        hd = guide.setdefault(channel["id"], {})
        native = sorted(hd.values())
        index = 0
        for start, end, title in sorted(guide.get(matches[0], {}).values()):
            while index < len(native) and native[index][1] <= start:
                index += 1
            if index == len(native) or end <= native[index][0]:
                hd[start] = (start, end, title)
    return guide


def detected():
    return Path("/dev/dvb/adapter0/frontend0").exists() and any(
        file.read_text().strip() == "2040" for file in Path("/sys/bus/usb/devices").glob("*/idVendor")
    )


# @llr LLR-TERM-CONFIG-019
class Television:
    def __init__(self, root):
        self.root = root
        root.mkdir(exist_ok=True, parents=True)
        self.usb_power = None
        self.path = root / "tv.json"
        self.state = read(self.path, {})
        if "enabled" not in self.state:
            self.state["enabled"] = detected()
            self.save()
        self.channels = read(root / "channels.json", [])
        self.logos = {}
        self.logo_failures = {}
        self.usb_enabled = os.getenv("ZMALA_TV_USB") == "1"
        self.storage_notice = None
        self.guide = {}
        self.guide_request = None
        self.guide_stamp = 0
        self.viewer = None
        self.display_owner = self.previous_output = None
        self.volume_file = None
        self.resume_label = "Resume"
        self.playing_id = None
        self.restart_id = None
        self.volume_visible = False
        self.process = None
        self.task = None
        self.wanted = None
        self.pending_scan = self.state.get("scan", self.enabled and not self.channels)
        self.next_guide = self.next_sync = 0
        self.messages = queue.Queue()
        self.syncing = False
        self.error = ""
        self.active = None

    @property
    def enabled(self):
        return self.state["enabled"]

    @property
    def recordings(self):
        return self.state.setdefault("recordings", [])

    @property
    def visible(self):
        selected = self.state.get("visible")
        return [c for c in self.channels if selected is None or c["id"] in selected]

    def reset(self):
        self.stop()
        self.wanted = None
        self.pending_scan = detected()
        self.volume_visible = False
        self.state = dict(enabled=self.pending_scan, scan=self.pending_scan, recordings=self.recordings)
        self.save()

    def save(self):
        write_json(self.path, self.state)
        self.next_sync = 0

    def station(self, sid):
        return next(c for c in self.channels if c["id"] == sid)

    def file(self, item):
        directory = USB_MOUNT / "Zmala" / "Recordings" if item.get("usb") else self.root
        return directory / (item["id"] + ".ts")

    def storage_error(self, item):
        directory = self.file(item).parent
        try:
            if item.get("usb") and not ensure_recording_mount():
                return "USB unavailable"
            if not directory.is_dir() or not os.access(directory, os.W_OK):
                return "USB unavailable" if item.get("usb") else "Storage unavailable"
            if shutil.disk_usage(directory).free <= RESERVE:
                return "USB full" if item.get("usb") else "Storage full"
        except OSError:
            return "USB unavailable" if item.get("usb") else "Storage unavailable"
        return None

    def fail_storage(self, item, reason):
        item.update(state="failed", storage_error=reason)
        self.error = reason
        self.storage_notice = item
        self.save()

    def conflict(self, start, end):
        return next(
            (
                r
                for r in self.recordings
                if r["state"] in ("scheduled", "recording") and start < r["end"] and end > r["start"]
            ),
            None,
        )

    def schedule(self, sid, start, end, title, identity=None):
        self.station(sid)
        if end <= max(time.time(), start) or len(self.recordings) >= 256:
            raise ValueError("Check recording time or library capacity")
        if self.conflict(start, end):
            raise ValueError("Recording conflict")
        self.recordings.append(
            dict(
                id=identity or uuid.uuid4().hex,
                channel=sid,
                start=start,
                end=end,
                title=title[:120],
                state="scheduled",
            )
        )
        self.recordings.sort(key=lambda r: r["start"])
        self.save()

    def remove(self, item, cancel):
        if cancel != (item["state"] in ("scheduled", "recording")):
            raise ValueError("Recording status changed")
        if item.get("usb") and item["state"] != "failed" and not USB_MOUNT.is_mount():
            raise ValueError("USB unavailable")
        if item is self.active:
            self.stop()
        elif self.wanted == ("play", str(self.file(item))):
            if self.active:
                self.terminate(self.viewer)
                self.viewer = None
            else:
                self.stop()
            self.wanted = None
        self.file(item).unlink(missing_ok=True)
        self.recordings.remove(item)
        self.state.get("positions_ms", {}).pop(item["id"], None)
        self.save()

    def apply(self, command):
        action = command["action"]
        if action == "enable":
            self.state["enabled"] = command["enabled"]
            if self.enabled and not self.channels:
                self.pending_scan = True
            if not self.enabled:
                self.wanted = None
        elif action == "scan":
            self.pending_scan = True
        elif action == "select":
            self.state["visible"] = command["visible"]
            if self.wanted and self.wanted[0] == "watch" and self.wanted[1] not in self.visible:
                self.wanted = None
        elif action == "schedule":
            self.schedule(
                command["channel"],
                command["start"],
                command["end"],
                command["title"],
                uuid.UUID(command["id"]).hex,
            )
        elif action in ("cancel", "delete"):
            item = next(r for r in self.recordings if r["id"] == command["recording"])
            self.remove(item, action == "cancel")
        else:
            raise ValueError("Unknown TV command")
        self.state["scan"] = self.pending_scan
        self.save()

    def status(self):
        if self.task == "scan":
            percentage = read(self.root / "scan.progress", 0)
            return f"Scanning {percentage}%"
        if self.pending_scan:
            return "Scan queued"
        return self.state.get("result_scan", f"{len(self.channels)} channels")

    def report(self):
        selected = self.visible
        return dict(
            enabled=self.enabled,
            scan=self.status(),
            recordings=[
                {key: value for key, value in r.items() if key not in ("usb", "storage_error")}
                for r in self.recordings
            ],
            channels=[dict(id=c["id"], name=c["name"][:120], visible=c in selected) for c in self.channels],
            ack=self.state.get("ack"),
            result=self.state.get("result", ""),
        )

    def guide_report(self, channel):
        now = time.time()
        rows = []
        for start, end, title in sorted(self.guide.get(channel, {}).values()):
            if now < end <= start + 86400 and 0 < start < min(end, now + 7 * 86400):
                name = title.encode("utf-16-le")[:320].decode("utf-16-le", "ignore")
                rows.append([start, end, name])
                if len(rows) == 1024:
                    break
        return {"channel": channel, "programmes": rows}

    def needs_usb(self, now):
        if self.task or self.pending_scan or self.wanted:
            return True
        return any(
            item["state"] in ("scheduled", "recording")
            and item["start"] <= now + RECORDING_PADDING_SECONDS + RECORDING_WAKE_SECONDS
            for item in self.recordings
        )

    def usb_asleep(self):
        return self.usb_power is not None and self.usb_power.state != "on"

    def sync(self, config):
        if not self.messages.empty():
            message = self.messages.get()
            source, command, artwork, channel = message
            if source is config and command and command.get("action") == "delete" and self.usb_asleep():
                self.usb_power.require()
                self.messages.put(message)
                return
            if source is config:
                self.logos.update(artwork)
                if type(channel) is int and any(c["id"] == channel for c in self.channels):
                    self.guide_request = (source, channel)
                if artwork or self.guide_request:
                    self.next_sync = 0
            self.syncing = False
            if source is config and command is None and self.state.pop("ack", None):
                self.save()
            if (
                source is config
                and command
                and command.get("id")
                and command["id"] != self.state.get("ack")
            ):
                try:
                    self.apply(command)
                    result = "Applied"
                except (ValueError, StopIteration, OSError, KeyError) as error:
                    result = str(error)[:120] or "Unavailable"
                self.state.update(ack=command["id"], result=result)
                self.save()
        if self.syncing or not config or time.time() < self.next_sync:
            return
        self.next_sync = time.time() + 6
        self.syncing = True
        report = json.loads(json.dumps(self.report()))
        if self.guide_request:
            source, channel = self.guide_request
            self.guide_request = None
            if source is config:
                report["guide"] = self.guide_report(channel)

        requested = {
            str(c["id"]): c["name"]
            for c in report["channels"]
            if c["name"] not in self.logos and time.time() >= self.logo_failures.get(c["name"], 0)
        }
        batch = list(requested)[:10]
        if batch:
            report["wantLogos"] = [int(sid) for sid in batch]
            for sid in batch:
                self.logo_failures[requested[sid]] = time.time() + 600

        def exchange():
            artwork = {}
            channel = None
            try:
                response = json.loads(config.request("/api/device/television", report))
                command = response["command"]
                channel = response.get("wantGuide")
                logos = response.get("logos", {})
                if isinstance(logos, dict):
                    artwork = {
                        requested[sid]: logos[sid] for sid in batch if isinstance(logos.get(sid), str)
                    }
            except (OSError, ValueError, KeyError, RuntimeError):
                command = {}
            self.messages.put((config, command, artwork, channel))

        threading.Thread(target=exchange, daemon=True).start()

    def terminate(self, process, *, keep_display=False):
        if process:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            except ProcessLookupError:
                pass
            finally:
                if process is self.display_owner:
                    if process.stdin:
                        process.stdin.close()
                    self.restore_display(keep_display=keep_display)

    @property
    def volume(self):
        level = self.state.get("hdmi_volume", 100)
        return level if type(level) is int and 0 <= level <= 100 else 100

    def set_volume(self, percent, visible):
        changed = percent != self.volume
        if changed:
            self.state["hdmi_volume"] = percent
        self.volume_visible = visible
        if self.volume_file:
            self.write_volume()
        if changed:
            write_json(self.path, self.state)

    def write_volume(self):
        # A single byte holds the percentage and the overlay visibility bit.
        self.volume_file.seek(0)
        self.volume_file.write(bytes([self.volume | (128 if self.volume_visible else 0)]))

    def position_ms(self, identity):
        value = self.state.get("positions_ms", {}).get(identity, 0)
        return value if type(value) is int and 0 < value < 2**63 else 0

    def save_position(self):
        # The worker updates the shared file in memory. Persist only after it exits.
        self.volume_file.seek(9)
        last = self.volume_file.read(8)
        if len(last) != 8:
            return
        position = int.from_bytes(last, "little", signed=True)
        if position < 0 or position == self.position_ms(self.playing_id):
            return
        positions = self.state.setdefault("positions_ms", {})
        if position:
            positions[self.playing_id] = position
        else:
            positions.pop(self.playing_id, None)
        write_json(self.path, self.state)

    def restore_display(self, *, keep_display=False):
        from zmala_terminal.linux.tv_media import restore_output

        if self.volume_file:
            if self.playing_id:
                try:
                    self.save_position()
                except OSError as error:
                    print(f"TV position save failed: {error}", file=sys.stderr)
                self.playing_id = None
            self.volume_file.close()
            self.volume_file = None
        self.display_owner = None
        if not keep_display:
            restore_output(self.previous_output)
            self.previous_output = None

    def stop(self):
        self.terminate(self.viewer)
        self.viewer = None
        self.terminate(self.process)
        self.process = self.task = self.active = self.running = None

    def recording_button(self, button):
        player = self.display_owner
        command = {"left": b"<", "right": b">", "green": b"p"}.get(button)
        if command and player and player.stdin and player.poll() is None:
            try:
                player.stdin.write(command)
            except BrokenPipeError:
                pass  # The last frame can finish between polling and writing.

    def worker(self, action, data, output=None):
        args = [sys.executable, "-m", "zmala_terminal.linux.tv_media", action, json.dumps(data)]
        if output:
            args.append(str(output))
        if action not in ("watch", "play", "follow"):
            return subprocess.Popen(args, start_new_session=True)
        from zmala_terminal.linux.tv_media import prepare_output

        # Keep restoration in the controller. Playback workers can be killed on a call.
        if self.previous_output is None:
            self.previous_output = prepare_output()
        try:
            self.volume_file = tempfile.TemporaryFile(buffering=0)
            self.write_volume()
            if action == "play":
                self.playing_id = next(
                    (r["id"] for r in self.recordings if str(self.file(r)) == data), None
                )
                start = 0 if self.restart_id == self.playing_id else self.position_ms(self.playing_id)
                self.restart_id = None
                # After the volume byte: start ms, then last displayed ms (-1 until a frame is shown).
                self.volume_file.write(start.to_bytes(8, "little") + b"\xff" * 8)
            fd = self.volume_file.fileno()
            self.display_owner = subprocess.Popen(
                [*args, self.resume_label if action == "play" else "", str(fd)],
                start_new_session=True,
                stdin=subprocess.PIPE if action == "play" else None,
                bufsize=0,
                pass_fds=(fd,),
            )
        except OSError:
            self.restore_display()
            raise
        return self.display_owner

    def follow_capture(self, available):
        if not available or not self.enabled or not self.wanted:
            self.terminate(self.viewer)
            self.viewer = None
            return
        if self.viewer:
            if self.viewer.poll() is not None:
                self.terminate(self.viewer)
                self.viewer = self.wanted = None
                self.error = "Playback ended"
            return
        action, target = self.wanted
        if action == "watch" and target["id"] == self.active["channel"]:
            path = self.file(self.active)
            if path.exists() and path.stat().st_size:
                self.viewer = self.worker("follow", str(path))
        elif action == "play":
            if not recording_readable(target):
                self.wanted = None
                self.error = "USB unavailable"
                return
            self.viewer = self.worker(action, target)
        else:
            self.wanted = None

    def start(self, action, data, output=None):
        self.process = self.worker(action, data, output)
        self.task = action
        self.running = (action, data)

    def refresh(self):
        path = self.root / "guide.json"
        if path.exists() and path.stat().st_mtime != self.guide_stamp:
            stamp = path.stat().st_mtime
            events = read(path, None)
            if events is not None:
                self.guide = guide_with_simulcasts(self.channels, events)
                self.guide_stamp = stamp

    def finish_scan(self):
        found = read(self.root / "scan.json", [])
        if found and self.process.returncode == 0:
            self.channels = found
            self.guide_stamp = 0
            write_json(self.root / "channels.json", found)
            self.state["result_scan"] = f"{len(found)} channels"
            self.next_guide = 0
        else:
            self.state["result_scan"] = "No channels found"
        self.pending_scan = self.state["scan"] = False
        self.stop()
        self.save()

    def capture_end(self, item):
        end = item["end"]
        stop = end + RECORDING_PADDING_SECONDS
        for other in self.recordings:
            if other["state"] == "scheduled" and other["start"] >= end:
                # Share short gaps between the outgoing and incoming recordings.
                stop = min(stop, end + (other["start"] - end) / 2)
        return stop

    def process_due_recording(self, now):
        for item in self.recordings:
            if item["state"] not in ("scheduled", "recording") or item["start"] - RECORDING_PADDING_SECONDS > now:
                continue
            if item["state"] == "scheduled" and self.usb_enabled:
                item["usb"] = True
            path = self.file(item)
            problem = self.storage_error(item)
            if problem and now < item["end"] and item["state"] == "scheduled":
                self.fail_storage(item, problem)
                return True
            if now >= item["end"] or path.exists() or problem:
                item["state"] = recording_state(path)
            else:
                try:
                    station = self.station(item["channel"])
                except StopIteration:
                    item["state"] = "failed"
                else:
                    self.stop()
                    self.start("capture", station, path)
                    self.active = item
                    if self.wanted != ("watch", station):
                        self.wanted = None
                    item["state"] = "recording"
            self.save()
            return True
        return False

    def tick(self, config, available):
        now = time.time()
        self.sync(config)
        # Keep polling configuration while asleep. Background guide updates
        # can wait for the next wake without starting a tuner process.
        if self.usb_asleep() and not self.task:
            if self.needs_usb(now):
                self.usb_power.require()
            return
        self.refresh()
        done = self.process and self.process.poll() is not None
        if self.task == "scan" and done:
            self.finish_scan()
        if self.task == "capture":
            item = self.active
            if not done and now < self.capture_end(item):
                self.follow_capture(available)
                return
            self.stop()
            path = self.file(item)
            if item.get("usb") and not USB_MOUNT.is_mount():
                self.fail_storage(item, "USB unavailable")
                return
            item["state"] = recording_state(path)
            if done:
                self.error = "Recording interrupted"
            self.save()
        if self.process_due_recording(now):
            return
        target = self.wanted if available and self.enabled else None
        if self.task in ("watch", "play"):
            if done and self.running == target:
                self.wanted = target = None
                self.error = "Playback ended"
            if self.running == target:
                return
            if self.task == "watch" and target and target[0] == "watch":
                self.terminate(self.process, keep_display=True)
                self.start(*target)
                return
            self.stop()
        if self.task == "scan":
            return
        if self.task == "guide" and (done or target or self.pending_scan or not self.enabled):
            if not done:
                self.next_guide = now + 10
            self.stop()
        if self.pending_scan and not target:
            (self.root / "scan.progress").unlink(missing_ok=True)
            self.start("scan", None, self.root / "scan.json")
        elif target:
            if target[0] == "play" and not recording_readable(target[1]):
                self.wanted = None
                self.error = "USB unavailable"
                return
            self.start(*target)
        elif self.enabled and self.channels and now > self.next_guide and not self.task:
            self.next_guide = now + 1800
            station = next((c for c in self.channels if c["name"] == "ITV1"), self.channels[0])
            self.start("guide", station, self.root / "guide.json")
