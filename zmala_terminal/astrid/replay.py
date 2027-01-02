"""The same timed dialogue drives audible replay and device-free silent replay."""

from bisect import bisect_right
import json
import time
from .settings import Phase, LIP_SAMPLES, MIC_RATE

LABELS = {
    Phase.LISTENING: 'En attente',
    Phase.RECORDING: 'Astrid écoute',
    Phase.THINKING: 'Astrid réfléchit',
    Phase.SPEAKING: 'Astrid parle',
}


class Replay:
    def __init__(self, cues, levels, samples):
        self.levels = levels
        self.samples = samples
        self.times = [cue[0] for cue in cues]
        self.cues = [(Phase[name], heard, reply) for _, name, heard, reply in cues]
        self.offset = 0
        self.started = False
        self.silent = None
        self.paused = False
        self.replay = False

    def stop(self):
        self.silent = None

    def play(self):
        if self.replay:
            self.offset = 0
            self.replay = False
        self.started = True
        self.paused = False
        self.silent = time.monotonic() - self.offset / MIC_RATE

    def input(self, button):
        if button != 'green':
            return
        if self.paused or self.replay:
            self.play()
        else:
            self.offset = self.position()
            self.stop()
            self.paused = True

    def position(self):
        if self.silent is None:
            return self.offset
        return min(self.samples, int((time.monotonic() - self.silent) * MIC_RATE))

    def update(self, scene, height):
        if not self.started:
            self.play()
        pos = self.position()
        now = pos / MIC_RATE
        if pos >= self.samples and not self.replay:
            self.stop()
            self.offset = self.samples
            self.replay = True
            self.paused = False
            self.finished = time.monotonic()
        next_cue = bisect_right(self.times, now)
        phase, heard, reply = self.cues[max(0, next_cue - 1)]
        pending = (
            phase is Phase.THINKING
            and next_cue < len(self.times)
            and self.cues[next_cue][0] is Phase.SPEAKING
            and self.times[next_cue] - now <= 0.36
        )
        jaw = int(self.levels[min(pos // LIP_SAMPLES, len(self.levels) - 1)])
        status = LABELS[phase]
        action = 'Pause'
        if self.paused:
            status, action = 'En pause', 'Reprendre'
        elif self.replay:
            status, action = 'Fin de la démonstration', 'Rejouer'
            now += time.monotonic() - self.finished
        elif self.silent is not None:
            status += '  ·  Sans son'
        scene.animate(now, phase, jaw, reply_pending=pending)
        scene.show_status(status)
        if action != getattr(self, 'action', None) or scene.demo_button != getattr(self, 'button', None):
            self.action = action
            self.button = scene.demo_button
            scene.canvas.itemconfigure(
                self.button, text='' if scene.automatic else '●  ' + action + scene.enter_hint
            )
        scene.show_caption(
            scene.heard_item, 'Camille · ' + heard if heard else '', height, 0.034, 'bold'
        )
        scene.show_caption(scene.caption_item, reply, height, 0.029, 'normal')


class SilentReplay(Replay):
    """No waveform, microphone, sound library or cloud credential is needed."""

    def __init__(self, path):
        data = json.loads(path.read_text(encoding='utf-8'))
        levels = bytes(data['levels'])
        if not levels or max(levels) > 12 or not data['cues']:
            raise ValueError('Invalid dialogue track')
        super().__init__(data['cues'], levels, len(levels) * LIP_SAMPLES)
