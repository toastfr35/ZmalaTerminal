"""Isolate tuning, transport capture and decoding from the call process."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from zmala_terminal.common.json_storage import write_json
from zmala_terminal.linux.broadcast import guide, scan, transport

RESERVE = 512 * 1024 * 1024


# @llr LLR-TERM-CONFIG-019
def capture(station, destination):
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


def decode(source):
    import av
    import tkinter as tk
    from PIL import ImageTk

    root = tk.Tk()
    root.overrideredirect(True)
    width, height = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{width}x{height}+0+0")
    root.configure(bg="black")
    screen = tk.Label(root, bg="black", borderwidth=0)
    screen.pack(fill="both", expand=True)
    root.update()
    from zmala_terminal.linux.action_sounds import hdmi_playback_device

    audio = subprocess.Popen(
        [
            "aplay",
            "-q",
            "-D",
            hdmi_playback_device() or "default",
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
    resample = av.AudioResampler(format="s16", layout="stereo", rate=48000)
    first = None
    try:
        with av.open(
            source, format="mpegts", options={"probesize": "1000000", "analyzeduration": "2000000"}
        ) as media:
            for packet in media.demux(video=0, audio=0):
                try:
                    frames = packet.decode()
                except av.error.InvalidDataError:
                    continue
                for frame in frames:
                    if isinstance(frame, av.AudioFrame):
                        if audio.poll() is None:
                            for chunk in resample.resample(frame):
                                try:
                                    audio.stdin.write(bytes(chunk.planes[0])[: chunk.samples * 4])
                                except BrokenPipeError:
                                    break
                        continue
                    if frame.time is not None:
                        now = time.monotonic()
                        if first is None or abs(first + frame.time - now) > 2:
                            first = now - frame.time
                        delay = first + frame.time - now
                        if delay < -0.15:
                            continue
                        if delay > 0:
                            time.sleep(delay)
                    image = ImageTk.PhotoImage(frame.reformat(width, height, "rgb24").to_image())
                    screen.configure(image=image)
                    screen.image = image
                    root.update()
    finally:
        audio.terminate()
        audio.wait()
        root.destroy()


def live(station):
    with transport(station) as stream:
        with subprocess.Popen(
            [sys.executable, "-m", __spec__.name, "play", '"pipe:0"'], stdin=subprocess.PIPE
        ) as player:
            while player.poll() is None:
                player.stdin.write(stream.read(65536))


def main(action, value, output=None):
    data = json.loads(value)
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
        live(data)
    elif action == "follow":
        with Path(data).open("rb") as stream:
            decode(GrowingStream(stream))
    elif action == "play":
        decode(data)


if __name__ == "__main__":
    main(*sys.argv[1:])
