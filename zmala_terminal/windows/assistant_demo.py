"""Replay the synthetic caller and Astrid's recorded replies without opening a microphone."""

from zmala_terminal.experimental.astrid.replay import Replay
import json

import numpy as np
import sounddevice as sd

from .assistant_comparison import Playback, ASSETS


class Demonstration(Replay):
    def __init__(self):
        with np.load(ASSETS / 'demo.npz') as data:
            self.player = Playback(data['audio'])
            super().__init__(json.loads(str(data['cues'])), data['levels'], len(self.player.samples))

    def stop(self):
        self.player.pause()
        super().stop()

    def play(self):
        super().play()
        self.player.offset = self.offset
        try:
            self.player.play()
            self.silent = None
        except (RuntimeError, sd.PortAudioError, ValueError):
            pass

    def position(self):
        if self.player.stalled():
            self.offset = self.player.position()
            self.stop()
            super().play()
        return self.player.position() if self.player.stream is not None else super().position()
