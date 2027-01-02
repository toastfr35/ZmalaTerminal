"""Bridge 48 kHz device periods and 24 kHz Live PCM on a 20 ms lip-sync clock."""

from collections import deque
import time

import numpy as np
from scipy.signal import butter, sosfilt

from .settings import MIC_RATE, LIP_SAMPLES

RATE = 24000
BLOCK = LIP_SAMPLES
START_BUFFER_BLOCKS = 6
IDLE_SILENCE_BLOCKS = 40  # Preserve at least 800 ms of natural pauses.
IDLE_BUFFER_BLOCKS = 12  # Keep 240 ms when catching up after network stalls.
assert MIC_RATE == RATE * 2


class LiveAudio:
    """Only the two audio callbacks touch devices. Queues are bounded in both directions."""

    def __init__(self, *, interrupt_rms: float):
        self._interrupt_rms = interrupt_rms
        self._capture = np.empty(BLOCK, dtype=np.int16)
        self._filled = 0
        self._playing = None
        self._offset = 0
        self.input = deque(maxlen=20)
        self.output = deque(maxlen=25)
        self.mouth_levels = deque(maxlen=40)
        self.last_input = self.last_output = self.voice_until = 0.0
        self.mic_level = 0.0
        self.overruns = 0
        self.output_drops = 0
        self.underruns = 0
        self.skipped_silence = 0
        self._silent_blocks = 0
        self._silent = False
        self._filter = butter(8, 10200, fs=MIC_RATE, output='sos')
        self._down = np.zeros((len(self._filter), 2))
        self._up = np.zeros_like(self._down)
        self._partial = np.empty(0, dtype=np.float32)
        self._buffering = True
        self._near_voice_until = 0.0

    def silence(self) -> None:
        # Shut the callback gates before waiting for the network or device shutdown.
        self._silent = True

    def push_input(self, mono: np.ndarray, *, overflow: bool = False) -> None:
        """Copy borrowed mono int16 samples. Never join audio across a device gap."""
        if self._silent or not len(mono):
            return
        self.last_input = time.monotonic()
        if overflow:
            self.overruns += 1
            self._filled = 0
        while len(mono):
            size = min(BLOCK - self._filled, len(mono))
            self._capture[self._filled : self._filled + size] = mono[:size]
            self._filled += size
            mono = mono[size:]
            if self._filled == BLOCK:
                if len(self.input) == self.input.maxlen:
                    self.overruns += 1
                self.input.append((self.last_input - len(mono) / MIC_RATE, self._capture))
                self._capture = np.empty(BLOCK, dtype=np.int16)
                self._filled = 0

    def upstream(self, when, block):
        samples = block.astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(samples**2)))
        self.mic_level = max(rms, self.mic_level * 0.85)
        # Only suppress low-level headset leakage while remote speech is audible.
        # Keep the clock continuous and pass simultaneous near speech immediately.
        if rms >= self._interrupt_rms:
            self._near_voice_until = when + 0.25
        if self._near_voice_until < when < self.voice_until + 0.22:
            samples.fill(0)
        filtered, self._down = sosfilt(self._filter, samples, zi=self._down)
        return np.clip(filtered[::2] * 32768, -32768, 32767).astype('<i2').tobytes()

    def enqueue(self, pcm):
        if self._silent or not pcm:
            return
        mono = np.frombuffer(pcm, dtype='<i2')
        # Preserve filter state across packets to avoid clicks at packet boundaries.
        expanded = np.zeros(len(mono) * 2, dtype=np.float32)
        expanded[::2] = mono.astype(np.float32) / 16384.0
        filtered, self._up = sosfilt(self._filter, expanded, zi=self._up)
        samples = np.concatenate((self._partial, filtered.astype(np.float32)))
        np.clip(samples, -1, 1, out=samples)
        end = len(samples) - len(samples) % BLOCK
        for block in samples[:end].reshape(-1, BLOCK):
            rms = float(np.sqrt(np.mean(block**2)))
            if len(self.output) == self.output.maxlen:
                self.output_drops += 1
            self.output.append((block, min(12, max(0, round((rms - 0.004) * 90))), rms))
        self._partial = samples[end:].copy()

    def pull_output(self, out: np.ndarray, *, delay: float = 0.0, underflow: bool = False) -> None:
        """Fill a (frames, channels) float32 buffer, timing poses to speaker playback."""
        now = time.monotonic()
        self.last_output = now
        out.fill(0)
        if self._silent:
            return
        if underflow:
            self.underruns += 1
        written = 0
        while written < len(out):
            if self._playing is None:
                dac = now + max(0.0, delay) + written / MIC_RATE
                if not self._start_block(dac):
                    return
            size = min(len(out) - written, BLOCK - self._offset)
            out[written : written + size] = self._playing[self._offset : self._offset + size, None]
            written += size
            self._offset += size
            if self._offset == BLOCK:
                self._playing = None

    def _start_block(self, dac: float) -> bool:
        if not self.output:
            if not self._buffering:
                self.underruns += 1
            self._buffering = True
            return False
        if self._buffering and len(self.output) < START_BUFFER_BLOCKS:
            return False
        self._buffering = False
        # Live streams silence continuously. A burst after a network stall can
        # otherwise leave all later replies permanently behind the audio clock.
        samples, level, rms = self.output.popleft()
        if self._silent_blocks >= IDLE_SILENCE_BLOCKS:
            while rms == 0 and len(self.output) >= IDLE_BUFFER_BLOCKS:
                self.skipped_silence += 1
                samples, level, rms = self.output.popleft()
        self._silent_blocks = self._silent_blocks + 1 if rms == 0 else 0
        self._playing = samples
        self._offset = 0
        self.mouth_levels.append((dac, level))
        if rms > 0.003:
            self.voice_until = dac + 0.10
        return True

    def speech_queued(self):
        """Look ahead only through buffered sound, without consuming any audio."""
        return not self._silent and any(rms > 0.003 for _, _, rms in self.output.copy())

    def mouth(self):
        if self._silent:
            return 0
        now = time.monotonic()
        for stamp, level in reversed(self.mouth_levels.copy()):
            if stamp <= now:
                return level if now - stamp < 0.08 else 0
        return 0
