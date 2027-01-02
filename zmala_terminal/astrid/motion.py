"""Small clock-driven gestures, independent of the audio worker and display."""

from math import cos, tau
from random import Random
from typing import NamedTuple
from .settings import Phase

STEPS = 9
HOLD_END = {'listen': 0.54, 'speak': 0.62, 'welcome': 0.87, 'think': float('inf'), 'nod': 0.16}


class Pose(NamedTuple):
    head: str
    jaw: int
    blink: int
    lift: int
    gaze: int = 0


class Motion:
    def __init__(self, seed=None):
        self.random = Random(seed)
        self.last = None
        self.next_blink = 0
        self.last_voice = self.speaking_until = self.welcome_until = -10
        self.greeted = False
        self.mode = self.path = ''
        self.amount = 0.0
        self.end = self.repeat = 0.0
        self.peak = 1.0
        self.gaze = 0.0
        self.direction = -1
        self.last_blink = -10.0
        self.refocus_until = -10.0
        self.next_shift = self.look_at = 0.0

    def _intent(self, now, phase, jaw, level):
        if jaw or phase is Phase.SPEAKING:
            self.speaking_until = now + 0.22
            self.last_voice = -10
            if not self.greeted:
                self.greeted = True
                self.welcome_until = now + 1.5
        if now < self.speaking_until:
            return 'welcome' if now < self.welcome_until else 'speak'
        if phase in (Phase.TRANSCRIBING, Phase.THINKING, Phase.SYNTHESIZING):
            return 'think'
        if phase in (Phase.LISTENING, Phase.RECORDING):
            if phase is Phase.RECORDING or level > 0.012:
                self.last_voice = now
            if now - self.last_voice < 0.4:
                return 'listen'
            if now - self.last_voice < 2:
                return 'think'
        return ''

    def _focus(self, now, elapsed, mode, reply_pending):
        if mode == 'listen':
            self.refocus_until = -10.0
        elif self.mode == 'think' and (reply_pending or mode in ('speak', 'welcome')):
            # Anticipate queued audio without delaying the first syllable.
            self.refocus_until = now + 0.58
        if now < self.refocus_until:
            mode = 'nod'
        if mode == 'think' and self.mode != 'think':
            if now - self.last_blink > 1.1:
                self.next_blink = now + 0.035
            self.look_at = now + 0.26
            self.direction *= -1
            self.next_shift = now + self.random.uniform(2.7, 4.1)
        target = 0
        if mode == 'think' and now >= self.look_at:
            if now >= self.next_shift:
                self.direction *= -1
                self.next_shift = now + self.random.uniform(3.1, 4.8)
            target = 4 * self.direction
        distance = 36 * elapsed
        self.gaze += max(-distance, min(distance, target - self.gaze))
        return mode

    def _head(self, now, elapsed, mode):
        if mode != self.mode:
            self.mode = mode
            delay = {'listen': 0.30, 'think': 0.37}.get(mode, 0)
            if self.mode == 'speak' and self.path == 'nod':
                delay = 0.75
            self.repeat = now + delay
            self.end = now
        if mode and not self.amount and now >= self.repeat:
            self.path = mode
            self.peak = self.random.uniform(0.67, 1) if mode in ('listen', 'speak') else 1.0
            if mode == 'nod':
                self.peak = 0.48
            self.end = now + HOLD_END[mode]
            self.repeat = now + self.random.uniform(2.05, 3.65)
        if now < self.end:
            self.amount = min(self.peak, self.amount + elapsed / (0.32 if mode == 'nod' else 0.42))
        else:
            # Always pass through the shared neutral pose on a change of direction.
            self.amount = max(0.0, self.amount - elapsed / (0.24 if mode != self.path else 0.52))
        step = round(STEPS * self.amount**2 * (3 - 2 * self.amount))
        path = 'welcome' if self.path == 'nod' else self.path
        return f'{path}{step}' if step else 'rest'

    def sample(self, now, phase, jaw, level=0.0, *, reply_pending=False):
        if self.last is None:
            self.last = now
            self.next_blink = now + self.random.uniform(1.8, 3.2)
        elapsed = min(0.08, max(0.0, now - self.last))
        self.last = now
        mode = self._intent(now, phase, jaw, level)
        mode = self._focus(now, elapsed, mode, reply_pending)
        since = now - self.next_blink
        blink = 0
        if since >= 0.18:
            self.next_blink = now + self.random.uniform(2.6, 5.3)
        elif since >= 0:
            self.last_blink = now
            blink = 2 if 0.06 <= since < 0.12 else 1
        head = self._head(now, elapsed, mode)
        gaze = round(self.gaze) if head == 'rest' or head.startswith('think') else 0
        return Pose(head, jaw, blink, round(1.5 * (1 - cos(tau * now / 4.8))), gaze)
