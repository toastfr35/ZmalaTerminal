"""Local microphone diagnostics inside the terminal's native assistant canvas."""

import math
import time

from zmala_terminal.experimental.astrid.settings import FRAME_MS

WHITE = '#f3f6ff'
DIM = '#a9bcd5'
MINT = '#68e6c8'
GOLD = '#ffdc87'


def seconds(value):
    return f'{value:.2f} s'.replace('.', ',')


class AudioCheck:
    def __init__(self, scene, width, height):
        self.canvas = canvas = scene.canvas
        self.last_chart = None
        self.updated = 0
        x = width / 2

        def label(y, size, color=WHITE, text=''):
            return canvas.create_text(
                x,
                height * y,
                text=text,
                fill=color,
                font=(scene.app.font_family, -round(height * size), 'bold'),
            )

        label(
            0.15,
            0.024,
            MINT,
            f'FRANÇAIS   ·   TRANSCRIPTION {scene.session.cloud.provider.upper()}'
            if scene.recognition
            else 'TEST DU MICRO   ·   LOCAL UNIQUEMENT',
        )
        label(0.205, 0.028, WHITE, 'Logi USB Headset     ·     48 kHz     ·     Sans filtre')
        self.state = label(0.305, 0.048)
        self.info = label(0.375, 0.025, DIM)
        self.left, self.right = width * 0.095, width * 0.905
        self.center = height * 0.47
        self.scale = height * 0.048
        canvas.create_rectangle(
            self.left - 10,
            height * 0.41,
            self.right + 10,
            height * 0.53,
            fill='#0b1526',
            outline='#39506c',
        )
        self.bars = [canvas.create_rectangle(0, 0, 0, 0, outline='') for _ in range(110)]
        self.cursor = canvas.create_line(0, 0, 0, 0, fill=GOLD, width=3)
        self.legend = label(0.565, 0.021, DIM)
        self.text = label(0.653, 0.032, WHITE)
        self.canvas.itemconfigure(self.text, width=width * 0.89, justify='center')
        self.height = height
        self.stats = label(0.755, 0.023, DIM)
        self.delay = label(0.83, 0.031, GOLD)
        self.green = label(0.915, 0.029, MINT)
        canvas.create_text(
            width - 40,
            height * 0.915,
            anchor='e',
            text='●  Retour',
            fill='#ff999f',
            font=(scene.app.font_family, -round(height * 0.028), 'bold'),
        )

    def draw_chart(self, levels, flags, position):
        step = (self.right - self.left) / len(self.bars)
        count = len(levels)
        for i, bar in enumerate(self.bars):
            start = i * count // len(self.bars)
            end = max(start + 1, (i + 1) * count // len(self.bars))
            peak = max(levels[start:end], default=0)
            amplitude = max(1, self.scale * min(1, math.sqrt(peak * 7)))
            x = self.left + step * i
            self.canvas.coords(bar, x, self.center - amplitude, x + step * 0.72, self.center + amplitude)
            self.canvas.itemconfigure(bar, fill=MINT if any(flags[start:end]) else '#536b86')
        x = self.left + (self.right - self.left) * position
        self.canvas.coords(self.cursor, x, self.center - self.scale, x, self.center + self.scale)
        self.canvas.itemconfigure(self.cursor, state='normal' if position else 'hidden')

    def update(self, scene, session, fresh):
        now = time.monotonic()
        if now - self.updated < 0.06:
            return
        self.updated = now
        detector = session.detector
        frames = detector.frames.copy()
        clip = session.last_clip
        playing = session.playing.is_set()
        delay = detector.pause_ms / 1000
        pause = detector.quiet * FRAME_MS / 1000
        if not fresh:
            title = 'Microphone indisponible' if session.capture_error else 'Connexion au casque…'
            detail = scene.caption or 'En attente du signal'
        elif playing:
            title, detail = f'Lecture · {session.playback_api}', 'Détection suspendue pendant la lecture'
        elif frames:
            title = 'Pause…' if pause > 0.18 else 'Parole détectée'
            detail = 'Durée  ' + seconds(len(frames) * FRAME_MS / 1000)
            if pause > 0.18:
                detail += '     ·     Silence  ' + seconds(pause) + ' / ' + seconds(delay)
        elif scene.caption:
            title, detail = 'Je vous écoute', scene.caption
        else:
            title, detail = 'Je vous écoute', 'Parlez normalement. La lecture démarre après votre pause.'
        if frames:
            levels = tuple(f[1] for f in frames)
            flags = tuple(f[2] for f in frames)
        elif clip:
            levels, flags = clip.levels, clip.speech
        else:
            levels, flags = (), ()
        chart = (len(frames), id(clip), session.play_position if playing else 0)
        if chart != self.last_chart:
            self.draw_chart(levels, flags, chart[2])
            self.last_chart = chart
        legend = 'Vert · parole détectée      Gris · autres sons et silences'
        if clip and not frames:
            legend = (
                ('Limite atteinte' if clip.limited else 'Dernière prise')
                + '   ·   '
                + seconds(clip.seconds)
            )
            legend += '     ·     ' + session.playback_api
        level = (
            f'{20 * math.log10(session.input_level):.0f} dBFS' if session.input_level > 0.00001 else '—'
        )
        stats = f'Micro  {level}      ·      Coupures micro  {session.overruns}     ·     Lecture  {session.underruns}'
        alternate = 'MME' if session.playback_api == 'Windows WASAPI' else 'WASAPI'
        button = (
            f'●  Réécouter en {alternate}'
            if clip and not playing and not frames
            else 'Lecture automatique'
        )
        if session.recognition:
            if clip and not playing and not frames:
                button = '●  Réécouter'
            if frames:
                message = 'Enregistrement en cours…'
            elif clip:
                message = scene.transcript or 'Transcription en cours…'
            else:
                message = 'Votre phrase apparaîtra ici.'
            scene.show_caption(self.text, message, self.height, 0.032, 'bold')
        for item, text in (
            (self.state, title),
            (self.info, detail),
            (self.stats, stats),
            (self.legend, legend),
            (self.green, button),
            (self.delay, '‹     Pause avant lecture     ' + seconds(delay) + '     ›'),
        ):
            self.canvas.itemconfigure(item, text=text)
