"""Local, repeatable three-way lip-sync comparison for the native terminal."""

from contextlib import suppress
from pathlib import Path
import time

import numpy as np
from PIL import Image, ImageTk, ImageDraw
import sounddevice as sd

from zmala_terminal.experimental.astrid.settings import MIC_RATE as RATE, LIP_SAMPLES, DEVICE_TIMEOUT
from .headset import endpoint

BLINK = range(82, 88)
TILE_ORIGIN = (192, 400)
ASSETS = Path(__file__).resolve().parents[3] / 'astrid'
METHODS = ('Volume', 'lipsync-2d', 'Pyoko')
COLORS = ('#a5bbdd', '#63e4cb', '#c4adff')


class Playback:
    """Only the output DAC clock advances the display. Pause retains the visible pose."""

    def __init__(self, samples):
        self.samples = samples
        self.stream = None
        self.offset = 0
        self.origin = None
        self.sent = 0
        self.last_callback = 0.0
        self.underruns = 0

    def render(self, out, frames, timing, status):
        self.last_callback = time.monotonic()
        if status.output_underflow:
            self.underruns += 1
        if self.origin is None:
            self.origin = self.last_callback + max(0, timing.outputBufferDacTime - timing.currentTime)
        block = self.samples[self.sent : self.sent + frames]
        out.fill(0)
        out[: len(block)] = block[:, None]
        self.sent += len(block)
        if self.sent == len(self.samples):
            raise sd.CallbackStop

    def position(self):
        elapsed = max(0, time.monotonic() - self.origin) if self.origin is not None else 0
        return (
            min(self.sent, self.offset + int(elapsed * RATE)) if self.stream is not None else self.offset
        )

    def play(self):
        if self.offset == len(self.samples):
            self.offset = 0
        self.sent = self.offset
        self.last_callback = time.monotonic()
        self.stream = sd.OutputStream(
            device=endpoint('output', 'Windows WASAPI'),
            channels=2,
            samplerate=RATE,
            dtype='float32',
            blocksize=LIP_SAMPLES,
            latency='high',
            callback=self.render,
        )
        try:
            self.stream.start()
        except Exception:
            self.pause()
            raise

    def stalled(self) -> bool:
        return self.stream is not None and time.monotonic() - self.last_callback > DEVICE_TIMEOUT

    def pause(self) -> None:
        self.offset = self.position()
        stream, self.stream = self.stream, None
        if stream is not None:
            with suppress(sd.PortAudioError):
                stream.abort()
            with suppress(sd.PortAudioError):
                stream.close()
        self.origin = None

    def step(self, direction: int) -> None:
        self.pause()
        last = (len(self.samples) - 1) // LIP_SAMPLES
        current = min(last, self.offset // LIP_SAMPLES)
        self.offset = min(len(self.samples), max(0, (current + direction) * LIP_SAMPLES))


class Comparison:
    def __init__(self):
        with np.load(ASSETS / 'comparison.npz') as data:
            self.player = Playback(data['audio'])
            self.poses = data['poses']
        with np.load(ASSETS / 'atlas.npz') as atlas:
            self.bases = [Image.fromarray(a) for a in atlas['bases']]
            self.tiles = {tuple(k): Image.fromarray(a) for k, a in zip(atlas['keys'], atlas['patches'])}
        self.error = ''

    def stop(self):
        self.player.pause()

    def input(self, button):
        self.error = ''
        if button in ('left', 'right'):
            self.player.step(1 if button == 'right' else -1)
        if button == 'green':
            if self.player.stream is not None:
                self.player.pause()
            else:
                try:
                    self.player.play()
                except (RuntimeError, sd.PortAudioError):
                    self.stop()
                    self.error = 'Branchez le casque USB Logi, puis réessayez.'

    def layout(self, scene, w, h):
        self.canvas = c = scene.canvas
        scale = min(w / 1200, h / 780)

        def text(x, y, txt, size, colour='#f5f7ff', bold=True):
            return c.create_text(
                round(x),
                round(y * h),
                text=txt,
                fill=colour,
                font=(scene.app.font_family, -round(size * scale), 'bold' if bold else 'normal'),
            )

        text(w / 2, 0.133, 'Astrid', 38)
        text(w / 2, 0.194, 'Synchronisation des lèvres    ·    Voix IA Brise', 21, '#bbcee7', False)
        self.size = int(330 * scale)
        self.detail_size = int(237 * scale)
        self._prepare_images()
        self.items = []
        for i, (name, color) in enumerate(zip(METHODS, COLORS)):
            x = w * (0.19 + 0.31 * i)
            text(x, 0.255, name, 26, color)
            left = round(x) - self.size // 2
            top = round(0.502 * h) - self.size // 2
            face = c.create_image(left, top, anchor='nw')
            jaw = c.create_image(left + self.box[0], top + self.box[1], anchor='nw')
            mouth = c.create_image(x, 0.786 * h)
            self.items.append((face, jaw, mouth))
        self.track = (w * 0.087, h * 0.88, w * 0.837)
        x, y, x2 = self.track
        c.create_line(x, y, x2, y, width=5, fill='#344862', capstyle='round')
        self.progress = c.create_line(x, y, x, y, width=5, fill='#73e8cb', capstyle='round')
        self.marker = c.create_oval(0, 0, 0, 0, fill='#93ffe5', outline='')
        self.elapsed = text(w * 0.889, 0.88, '', 20, '#dce9fa')
        self.action = text(w * 0.19, 0.945, '', 22, '#64e6ae')
        self.hint = text(w * 0.5, 0.945, '', 20, '#d3e1f7')
        text(w * 0.81, 0.945, 'Échap   ·   Retour', 21, '#ff949b')
        self.last = None

    def _prepare_images(self) -> None:
        # Keep two portraits, with a cutout for the animated jaw. Align the tile
        # to the same sampling grid as the portrait, including at fractional scales.
        ratio = self.size / self.bases[0].width
        self.box = tuple(round(v * ratio) for v in (201, 406, 519, 576))
        left, top, right, bottom = self.box
        self.portraits = []
        for base in self.bases:
            portrait = base.resize((self.size, self.size), Image.Resampling.BILINEAR)
            portrait.paste((0, 0, 0, 0), self.box)
            self.portraits.append(ImageTk.PhotoImage(portrait))

        region = tuple(v / ratio - origin for v, origin in zip(self.box, TILE_ORIGIN * 2))
        detail_size = (self.detail_size, round(self.detail_size * 64 / 160))
        mask = Image.new('L', detail_size)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, mask.width - 1, mask.height - 1), radius=12, fill=255
        )
        self.cache = {}
        for key, tile in self.tiles.items():
            jaw = tile.resize((right - left, bottom - top), Image.Resampling.BILINEAR, box=region)
            detail = tile.crop((88, 53, 248, 117)).resize(detail_size, Image.Resampling.BILINEAR)
            detail.putalpha(mask)
            self.cache[key] = (ImageTk.PhotoImage(jaw), ImageTk.PhotoImage(detail))

    def update(self):
        p = self.player
        if p.stalled():
            p.pause()
            self.error = 'Lecture interrompue. Vérifiez le casque.'
        pos = p.position()
        done = pos == len(p.samples)
        if done and p.stream is not None:
            p.pause()
        playing = p.stream is not None
        index = min(pos // LIP_SAMPLES, self.poses.shape[1] - 1)
        key = (index, playing, self.error, done)
        if self.last == key:
            return
        previous = self.last
        self.last = key
        c = self.canvas
        blink = index in BLINK
        for (face, jaw, detail), pose in zip(self.items, self.poses[:, index]):
            if previous is None or (previous[0] in BLINK) != blink:
                c.itemconfigure(face, image=self.portraits[blink])
            tile, zoom = self.cache[tuple(pose)]
            c.itemconfigure(jaw, image=tile)
            c.itemconfigure(detail, image=zoom)
        x, y, x2 = self.track
        x1 = x + (x2 - x) * pos / len(p.samples)
        c.coords(self.progress, x, y, x1, y)
        c.coords(self.marker, x1 - 6, y - 6, x1 + 6, y + 6)
        c.itemconfigure(self.elapsed, text=f'{pos / RATE:.2f} s'.replace('.', ','))
        action = 'Pause' if playing else 'Rejouer' if done else 'Reprendre' if pos else 'Écouter'
        c.itemconfigure(self.action, text='Entrée   ·   ' + action)
        c.itemconfigure(
            self.hint,
            text=self.error or '‹   Image par image   ›',
            fill='#ff949b' if self.error else '#d3e1f7',
        )
