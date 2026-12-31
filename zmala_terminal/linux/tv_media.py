"""Isolate tuning, transport capture and decoding from the call process."""

from collections import deque
import ctypes
import json
import mmap
import os
import queue
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

from zmala_terminal.common.json_storage import write_json
from zmala_terminal.common.television import RESERVE

PLAYBACK_TITLE = "Zmala TV playback"
FULL_HD = ("1920x1080", "50.00")


def playback_output(query):
    """Return the active HDMI mode only for a single display supporting 1080p50."""
    active = None
    supported = set()
    output = None
    for line in query.splitlines():
        if not line[:1].isspace():
            output = line.split()[0] if " connected " in line else None
            continue
        if not output:
            continue
        fields = line.split()
        for rate in fields[1:]:
            mode = fields[0], rate.rstrip("*+")
            if mode == FULL_HD:
                supported.add(output)
            if "*" in rate:
                if active is not None:
                    return None
                active = output, *mode
    if active and active[0] in supported and active[0].startswith("HDMI") and active[1:] != FULL_HD:
        return active
    return None


def set_mode(output, resolution, rate):
    subprocess.run(
        ["xrandr", "--output", output, "--mode", resolution, "--rate", rate],
        timeout=4,
        check=True,
        capture_output=True,
    )


def restore_output(previous):
    if previous:
        try:
            set_mode(*previous)
        except (OSError, subprocess.SubprocessError) as error:
            print(f"TV display restore failed: {error}", file=sys.stderr)


def prepare_output():
    try:
        query = subprocess.run(
            ["xrandr", "--current"], text=True, capture_output=True, timeout=2, check=True
        )
        previous = playback_output(query.stdout)
        if previous:
            try:
                set_mode(previous[0], *FULL_HD)
            except (OSError, subprocess.SubprocessError):
                restore_output(previous)
                raise
        return previous
    except (OSError, subprocess.SubprocessError) as error:
        print(f"TV using current display mode: {error}", file=sys.stderr)
        return None


# @llr LLR-TERM-CONFIG-019
def capture(station, destination):
    from zmala_terminal.linux.broadcast import transport

    with transport(station) as stream:
        with destination.open("xb") as output:
            while shutil.disk_usage(destination.parent).free > RESERVE:
                output.write(stream.read(65536))
    raise OSError("Storage reserve reached")


class GrowingStream:
    """Read TS packets near the live edge without signalling temporary EOF to PyAV."""

    def __init__(self, stream):
        self.stream = stream
        end = stream.seek(0, 2)
        stream.seek(max(0, (end - 512 * 1024) // 188 * 188))

    def read(self, size):
        deadline = time.monotonic() + 8
        while not (chunk := self.stream.read(size)):
            if not size or time.monotonic() >= deadline:
                return b""
            time.sleep(0.04)
        return chunk


class VideoDisplay:
    """Keep decoded planes at their original resolution until display."""

    def __init__(self, root):
        self.root = root
        self.gpu = None
        self.screen = None
        self.onscreen = False
        try:
            lib = ctypes.CDLL(str(Path(__file__).parent / "media/video/libzmala_tv.so"))
        except OSError:
            return
        lib.tv_open.argtypes = [ctypes.c_size_t]
        lib.tv_frame.argtypes = [ctypes.c_int] * 3 + [ctypes.c_void_p, ctypes.c_int] * 3
        if hasattr(lib, "tv_volume"):
            lib.tv_volume.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
            lib.tv_volume.restype = None
        if hasattr(lib, "tv_progress"):
            lib.tv_progress.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p]
            lib.tv_progress.restype = None
        lib.tv_close.restype = None
        if lib.tv_open(root.winfo_id()):
            self.gpu = lib
        else:
            lib.tv_close()

    def close(self):
        if self.gpu:
            self.gpu.tv_close()
            self.gpu = None

    def show(self, frame):
        if self.gpu:
            if frame.format.name != "yuv420p":
                frame = frame.reformat(format="yuv420p")
            planes = [value for plane in frame.planes for value in (plane.buffer_ptr, plane.line_size)]
            hd = frame.colorspace == 1 or (frame.colorspace == 2 and frame.height > 576)
            if self.gpu.tv_frame(frame.width, frame.height, hd, *planes):
                return
            self.close()
        import tkinter as tk
        from PIL import ImageTk

        if self.screen is None:
            self.screen = tk.Label(self.root, bg="black", borderwidth=0)
            self.screen.pack(fill="both", expand=True)
        width, height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        image = ImageTk.PhotoImage(frame.reformat(width, height, "rgb24").to_image())
        self.screen.configure(image=image)
        self.screen.image = image


class Deinterlacer:
    """Filter interlaced material at source size before the GPU scales it."""

    def __init__(self, deblock=False):
        self.deblock = deblock
        self.graph = None
        self.format = None

    def frames(self, frame):
        import av

        if not frame.interlaced_frame or frame.pts is None:
            self.graph = None
            return (frame,)
        signature = (frame.width, frame.height, frame.format.name, frame.time_base)
        if not self.graph or self.format != signature:
            graph = av.filter.Graph()
            source = graph.add_buffer(template=frame)
            mode = "send_field" if frame.height <= 576 else "send_frame"
            filter_node = graph.add("bwdif", f"mode={mode}:parity=auto")
            sink = graph.add("buffersink")
            source.link_to(filter_node)
            if self.deblock and frame.height <= 576 and frame.width <= 720:
                clean = graph.add(
                    "deblock", "filter=weak:block=8:planes=1:alpha=0.016:beta=0.02:gamma=0.02:delta=0.02"
                )
                filter_node.link_to(clean)
                clean.link_to(sink)
                print("TV SD MPEG-2 deblocking enabled", file=sys.stderr)
            else:
                filter_node.link_to(sink)
            graph.configure()
            self.graph = graph
            self.format = signature
        self.graph.push(frame)
        output = []
        while True:
            try:
                output.append(self.graph.pull())
            except av.error.BlockingIOError:
                return output


def render_time():
    """Linux DRM reports cumulative nanoseconds for each client and engine."""
    for entry in Path("/proc/self/fdinfo").glob("*"):
        try:
            lines = entry.read_text().splitlines()
        except OSError:
            continue
        for line in lines:
            if line.startswith("drm-engine-render:"):
                try:
                    return int(line.split()[1]) / 1e9
                except (IndexError, ValueError):
                    return None
    return None


class PlaybackStats:
    def __init__(self):
        self.previous = None
        self.shown = self.late = 0

    def present(self):
        now = time.monotonic()
        self.shown += 1
        if self.previous and now - self.previous[0] < 15:
            return
        cpu = time.process_time()
        gpu = render_time()
        if self.previous:
            start, old_cpu, old_gpu = self.previous
            elapsed = now - start
            load = "unavailable"
            if gpu is not None and old_gpu is not None and gpu >= old_gpu:
                load = f"{100 * (gpu - old_gpu) / elapsed:.1f}%"
            print(
                f"TV playback: {self.shown / elapsed:.2f} fps, {self.late} late drops, "
                f"player CPU {100 * (cpu - old_cpu) / elapsed:.1f}%, GPU render {load}",
                file=sys.stderr,
            )
        self.previous = (now, cpu, gpu)
        self.shown = self.late = 0


AUDIO_LEAD = 0.2
AUDIO_END = object()


def ordered_packets(packets):
    """Buffer compressed DVB packets, preserving decode order within each stream."""
    audio, video = deque(), deque()
    for packet in packets:
        (audio if packet.stream.type == "audio" else video).append(packet)
        # Bound the queue even if a stream disappears or loses its timestamps.
        while audio and video:
            a, v = audio[0], video[0]
            audio_first = a.pts is None or (
                v.dts is not None and float(a.pts * a.time_base) - AUDIO_LEAD <= float(v.dts * v.time_base)
            )
            yield (audio if audio_first else video).popleft()
        for pending in (audio, video):
            if len(pending) > 100:
                yield pending.popleft()
    yield from audio
    yield from video


def close_audio_input(audio):
    try:
        audio.stdin.close()
    except BrokenPipeError:
        pass


def volume_panel(percent):
    from PIL import Image, ImageDraw, ImageFont

    panel = Image.new("RGBA", (640, 84), "#111823")
    draw = ImageDraw.Draw(panel)
    draw.polygon([(24, 35), (33, 35), (44, 25), (44, 59), (33, 49), (24, 49)], fill="white")
    draw.rounded_rectangle((62, 31, 536, 53), radius=8, fill="#344251")
    if percent:
        draw.rounded_rectangle((62, 31, 62 + round(474 * percent / 100), 53), radius=8, fill="#6edbb4")
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 23)
    except OSError:
        font = ImageFont.load_default()
    draw.text((624, 42), f"{percent}%", anchor="rm", font=font, fill="white")
    return panel


class PlaybackVolume:
    """Read volume from the controller without touching the HDMI master mixer."""

    def __init__(self, root, fd, display=None):
        self.display = display
        self.root = root
        self.shared = mmap.mmap(fd, 0, access=mmap.ACCESS_WRITE) if fd is not None else None
        self.percent = 100
        self.last = None
        self.canvas = None

    def start_position(self):
        if self.shared is None or len(self.shared) < 17:
            return 0
        return int.from_bytes(self.shared[1:9], "little") / 1000

    def remember(self, seconds):
        if self.shared is not None and len(self.shared) >= 17:
            self.shared[9:17] = round(seconds * 1000).to_bytes(8, "little")

    def refresh(self, paused=False):
        if self.shared is None:
            return
        value = self.shared[0]
        if (value, paused) == self.last:
            return
        self.last = (value, paused)
        self.percent = value & 127
        gpu = self.display.gpu if self.display else None
        if gpu and hasattr(gpu, "tv_volume"):
            if value & 128:
                panel = volume_panel(self.percent)
                gpu.tv_volume(*panel.size, panel.tobytes(), paused)
            else:
                gpu.tv_volume(0, 0, None, paused)
            if paused:
                gpu.tv_present()
            return
        if value & 128:
            import tkinter as tk
            from zmala_terminal.common.volume_control import draw_volume

            if self.canvas is None:
                self.canvas = tk.Canvas(self.root, highlightthickness=0, takefocus=False)
            draw_volume(self.root, self.canvas, self.percent)
        elif self.canvas is not None:
            self.canvas.place_forget()

    def close(self):
        if self.shared is not None:
            self.shared.close()


def playback_pcm(data, percent):
    if percent == 100:
        return data
    if not percent:
        return bytes(len(data))
    import numpy as np
    from zmala_terminal.linux.sound_levels import gain_db

    samples = np.frombuffer(data, dtype="<i2")
    return (samples * (10 ** (gain_db(percent) / 20))).astype("<i2").tobytes()


def open_audio():
    from zmala_terminal.linux.action_sounds import hdmi_playback_device

    return subprocess.Popen(
        [
            "aplay",
            "-q",
            "-D",
            hdmi_playback_device() or "default",
            "--buffer-time=400000",
            "--period-time=20000",
            f"--start-delay={int(AUDIO_LEAD * 1000000)}",
            "-t",
            "raw",
            "-f",
            "S16_LE",
            "-r",
            "48000",
            "-c",
            "2",
        ],
        stdin=subprocess.PIPE,
    )


def finish_audio(audio, interrupt):
    if interrupt and audio.poll() is None:
        audio.kill()
    close_audio_input(audio)
    try:
        audio.wait(timeout=1)
    except subprocess.TimeoutExpired:
        audio.kill()
        audio.wait()


def decoded_frames(media, deinterlacer):
    import av

    for packet in ordered_packets(media.demux(video=0, audio=0)):
        try:
            for frame in packet.decode():
                if deinterlacer and packet.stream.type == "video":
                    yield from deinterlacer.frames(frame)
                else:
                    yield frame
        except av.error.InvalidDataError:
            continue
        if packet.stream.type == "audio" and not packet.size:
            yield AUDIO_END


def hd_h264(video):
    # The short live probe can identify H.264 before the first sequence header supplies the height.
    return video.name == "h264" and (video.height == 0 or video.height >= 720)


def ordered_hd_frames(frames):
    """Schedule decoded pictures by presentation time, including the ALSA lead."""
    import av

    video, audio = deque(), deque()
    for frame in frames:
        if frame is AUDIO_END:
            continue  # finish_audio drains the HD output after the remaining queued frames.
        pending = audio if isinstance(frame, av.AudioFrame) else video
        pending.append(frame)
        while video and audio:
            v, a = video[0].time, audio[0].time
            yield (audio if a is None or (v is not None and a - AUDIO_LEAD <= v) else video).popleft()
        if len(pending) > (16 if pending is audio else 8):
            yield pending.popleft()
    yield from video
    yield from audio


def buffered_hd_frames(frames):
    """Overlap decoding with display waits. Stop the reader before a recording seek."""
    ready = queue.Queue(maxsize=12)
    stopped = threading.Event()
    end = object()

    def publish(frame):
        while not stopped.is_set():
            try:
                ready.put(frame, timeout=0.05)
                return True
            except queue.Full:
                continue
        return False

    def decode_ahead():
        try:
            for frame in ordered_hd_frames(frames):
                if not publish(frame):
                    return
        except Exception as error:
            publish(error)
        finally:
            publish(end)

    reader = threading.Thread(target=decode_ahead, name="tv-hd-decode", daemon=True)
    reader.start()
    try:
        while (frame := ready.get()) is not end:
            if isinstance(frame, Exception):
                raise frame
            yield frame
    finally:
        stopped.set()
        reader.join()


def play_segment(media, display, volume, controls, origin, target, started):
    """Run until EOF or a control change. Never reuse queued sound or filter history after a seek."""
    import av

    root = display.root
    deinterlacer = Deinterlacer(
        os.getenv("ZMALA_TV_DEBLOCK") == "1"
        and media.streams.video
        and media.streams.video[0].codec_context.name == "mpeg2video"
        and "deblock" in av.filter.filters_available
    )
    resample = av.AudioResampler(format="s16", layout="stereo", rate=48000)
    stats = PlaybackStats()
    first = None
    audio = None if controls and controls.paused else open_audio()
    finished = False
    frames = decoded_frames(media, deinterlacer if display.gpu else None)
    video = media.streams.video[0].codec_context
    hd = hd_h264(video)
    if hd:
        frames = buffered_hd_frames(frames)
    try:
        for frame in frames:
            if frame is AUDIO_END:
                if audio:
                    close_audio_input(audio)
                continue
            is_audio = isinstance(frame, av.AudioFrame)
            if target is not None and (frame.time is None or frame.time < target):
                continue
            if controls and controls.paused and is_audio:
                continue
            if frame.time is not None:
                timestamp = frame.time - (AUDIO_LEAD if is_audio else 0)
                now = time.monotonic()
                if first is None or abs(first + timestamp - now) > 2:
                    first = now - timestamp + (0.2 if hd else 0)
                delay = first + timestamp - now
                if not is_audio and delay < -0.15:
                    stats.late += 1
                    continue
                if delay > 0:
                    time.sleep(delay)
            volume.refresh()
            if is_audio:
                if audio.poll() is None:
                    for chunk in resample.resample(frame):
                        try:
                            pcm = bytes(chunk.planes[0])[: chunk.samples * 4]
                            audio.stdin.write(playback_pcm(pcm, volume.percent))
                        except BrokenPipeError:
                            break
                continue
            if controls:
                if frame.time is not None:
                    controls.position = max(0, frame.time - origin)
                controls.draw()
            if not display.onscreen:
                display.onscreen = True
                root.geometry("+0+0")
                root.update_idletasks()
            display.show(frame)
            if controls and frame.time is not None:
                volume.remember(controls.position)
            root.update()
            if stats.previous is None:
                print(f"TV first frame in {time.monotonic() - started:.3f}s", file=sys.stderr)
            stats.present()
            if controls and (controls.paused or controls.poll()):
                root.update()
                return True
        finished = True
        return False
    finally:
        frames.close()
        if audio:
            finish_audio(audio, not finished)


def decode(source, volume_fd=None, resume=None):
    started = time.monotonic()
    import av
    import numpy  # noqa: F401 - initialise before playback to avoid a stall on first adjustment
    import tkinter as tk

    root = tk.Tk()
    root.title(PLAYBACK_TITLE)
    root.overrideredirect(True)
    width, height = root.winfo_screenwidth(), root.winfo_screenheight()
    print(f"TV display: {width}x{height}", file=sys.stderr)
    # Prepare the GPU off-screen before audio starts, leaving the channel logo visible.
    root.geometry(f"{width}x{height}+{width}+0")
    root.configure(bg="black")
    root.update()
    display = VideoDisplay(root)
    volume = PlaybackVolume(root, volume_fd, display)
    try:
        with av.open(
            source,
            format="mpegts",
            options={
                "probesize": "1000000",
                "analyzeduration": "500000" if source == "pipe:0" else "2000000",
                "skip_estimate_duration_from_pts": "0" if resume else "1",
                "merge_pmt_versions": "1",
            },
        ) as media:
            video = media.streams.video[0].codec_context
            if hd_h264(video):
                # UK HD broadcasts can have a single slice per picture. Decode
                # adjacent pictures concurrently before filtering them in order.
                print(f"TV H.264 decode ahead (probed height {video.height})", file=sys.stderr)
                video.thread_type = "AUTO"
                video.thread_count = 3
            origin = (media.start_time or 0) / av.time_base
            controls = None
            target = None
            if resume:
                from zmala_terminal.linux.recording_controls import RecordingControls

                controls = RecordingControls(
                    root, (media.duration or 0) / av.time_base, resume, sys.stdin.fileno(), display
                )
                saved = volume.start_position()
                if saved and (not controls.duration or saved < controls.duration):
                    target = origin + saved
                    controls.until = time.monotonic() + 4
            while True:
                if target is not None:
                    # Decode from before the target to rebuild the MPEG reference frames.
                    media.seek(int(max(origin, target - 2) * av.time_base), backward=True)
                if not play_segment(media, display, volume, controls, origin, target, started):
                    if controls:
                        volume.remember(0)
                    break
                if controls.paused:
                    while not controls.poll():
                        volume.refresh(paused=True)
                        if volume.canvas is not None and volume.canvas.winfo_ismapped():
                            volume.canvas.place_configure(rely=0.53)
                        root.update()
                        time.sleep(0.03)
                target = origin + controls.position
                started = time.monotonic()
    finally:
        volume.close()
        display.close()
        root.destroy()


def live(station, volume_fd=None):
    from zmala_terminal.linux.broadcast import transport

    started = time.monotonic()
    args = [sys.executable, "-m", __spec__.name, "play", '"pipe:0"']
    if volume_fd is not None:
        args.extend(["", str(volume_fd)])
    # Initialise the player in parallel with DVB lock and programme map lookup.
    with subprocess.Popen(
        args, stdin=subprocess.PIPE, pass_fds=() if volume_fd is None else (volume_fd,)
    ) as player:
        with transport(station) as stream:
            print(f"TV tuned in {time.monotonic() - started:.3f}s", file=sys.stderr)
            while player.poll() is None:
                player.stdin.write(stream.read(65536))


def main(action, value, output=None, volume_fd=None):
    from zmala_terminal.linux.broadcast import guide, scan

    data = json.loads(value)
    if volume_fd is not None:
        volume_fd = int(volume_fd)
    if action == "scan":

        def progress(done):
            write_json(Path(output).with_suffix(".progress"), round(100 * done / 56))

        write_json(output, scan(progress))
    elif action == "guide":
        try:
            existing = json.loads(Path(output).read_text(encoding="utf8"))
        except (OSError, ValueError):
            existing = []
        shows = {
            (sid, start): (sid, start, end, title)
            for sid, start, end, title in existing
            if end > time.time()
        }
        deadline = time.monotonic() + 5
        for event in guide(data, 110):
            shows[event[:2]] = event
            if time.monotonic() > deadline:
                write_json(output, sorted(shows.values()))
                deadline = time.monotonic() + 15
        write_json(output, sorted(shows.values()))
    elif action == "capture":
        capture(data, Path(output))
    elif action == "watch":
        live(data, volume_fd)
    elif action == "follow":
        with Path(data).open("rb") as stream:
            decode(GrowingStream(stream), volume_fd)
    elif action == "play":
        decode(data, volume_fd, output or None)


if __name__ == "__main__":
    main(*sys.argv[1:])
