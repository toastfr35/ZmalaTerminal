"""Frame-based endpoint detection shared by conversation and local audio checks."""

from collections import deque
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
import time

import numpy as np
import onnxruntime as ort
from scipy.signal import butter, correlate, sosfilt

from zmala_terminal.experimental.astrid.settings import (
    MIC_RATE,
    DEFAULT_PAUSE,
    FRAME_MS,
    FRAME_SAMPLES as FRAME_SAMPLES,
)


def matches_playback(samples, reference):
    """Test whether a near-exact copy of Astrid's voice dominates this mic frame."""
    started, output = reference
    size = len(samples)
    expected = round((time.perf_counter() - started) * MIC_RATE) - size
    # Allow for capture buffering, acoustic delay and uncertain Windows DAC timestamps.
    start = max(0, expected - round(0.35 * MIC_RATE))
    end = min(len(output), expected + size + round(0.10 * MIC_RATE))
    if end - start < size:
        return False

    # Normalized correlation is independent of output volume. At 0.98 the
    # matching samples must explain over 96% of the captured signal power.
    mic = samples.astype(np.float64)
    power = mic @ mic
    if not power:
        return False
    segment = output[start:end].astype(np.float64)
    dots = correlate(segment, mic, mode='valid')
    total = np.concatenate(([0.0], np.cumsum(segment * segment)))
    powers = total[size:] - total[:-size]
    return bool(np.any((powers > 0) & (dots * dots >= 0.98**2 * power * powers)))


@dataclass(frozen=True)
class Clip:
    pcm: bytes
    levels: tuple
    speech: tuple
    limited: bool

    @property
    def seconds(self):
        return len(self.pcm) / (2 * MIC_RATE)


class SpeechProbability:
    """Run Silero v6 on a separate 16 kHz copy. Audio sent to playback stays raw."""

    def __init__(self):
        model = Path(find_spec('faster_whisper').origin).parent / 'assets/silero_vad_v6.onnx'
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self.model = ort.InferenceSession(str(model), options, providers=['CPUExecutionProvider'])
        self.filter = butter(8, 6500, fs=MIC_RATE, output='sos')
        self.reset()

    def reset(self):
        self.history = np.zeros((len(self.filter), 2))
        self.context = np.zeros((1, 576), dtype=np.float32)
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros_like(self.h)

    def score(self, samples):
        filtered, self.history = sosfilt(self.filter, samples, zi=self.history)
        self.context[0, 64:] = filtered[::3]
        scores, self.h, self.c = self.model.run(None, {'input': self.context, 'h': self.h, 'c': self.c})
        self.context[0, :64] = self.context[0, -64:]
        return float(scores[0])


class SpeechDetector:
    """Keep 640 ms of raw mic history, including the onset frames."""

    def __init__(self, pause_ms=DEFAULT_PAUSE, *, interrupt_rms=0.0):
        self.interrupt_rms = interrupt_rms
        self.pause_ms = pause_ms
        self.vad = SpeechProbability()
        self.reset()

    def reset(self):
        self.vad.reset()
        self.prefix = deque(maxlen=20)
        self.interrupt_levels = deque(maxlen=8)
        self.guarded = False
        self.frames = []
        self.voiced = self.quiet = 0
        self.level = 0.0

    def feed(self, block, reference=None, *, playing=False):
        # A quiet, distorted echo can keep Silero active after output stops.
        # Do not carry that state into ordinary listening or reset a real interruption.
        guard = playing and not self.frames
        if self.guarded and not guard and not self.frames:
            # Preserve the onset of a reply beginning in the 300 ms playback tail.
            onset = list(self.prefix)[-9:]
            self.reset()
            self.prefix.extend(onset)
        self.guarded = guard
        pcm = block.tobytes()
        samples = block.reshape(-1).astype(np.float32) / 32768
        rms = float(np.sqrt(np.mean(samples**2)))
        self.level = max(rms, self.level * 0.83)
        if reference is not None and matches_playback(samples, reference):
            # Keep the VAD clock running without training it on Astrid's own voice.
            self.vad.score(np.zeros_like(samples))
            speech = False
            if not self.frames:
                self.prefix.clear()
                self.interrupt_levels.clear()
                self.voiced = 0
                return None
        else:
            speech = self.vad.score(samples) >= (0.35 if self.frames else 0.65)
        frame = (pcm, rms, speech)
        if not self.frames:
            self.prefix.append(frame)
            self.voiced = self.voiced + 1 if speech else 0
            if guard:
                # Require more than a single transient in a 256 ms window.
                # Keep the unfiltered onset so a quiet initial syllable survives.
                self.interrupt_levels.append(rms >= self.interrupt_rms)
                if sum(self.interrupt_levels) < 2:
                    return None
            if self.voiced >= 3:
                self.frames = list(self.prefix)
                self.prefix.clear()
            return None

        self.frames.append(frame)
        self.quiet = 0 if speech else self.quiet + 1
        # Bound memory even if a continuous noise source keeps triggering the VAD.
        limited = len(self.frames) * FRAME_MS >= 60000
        if not limited and self.quiet * FRAME_MS < self.pause_ms:
            return None
        audio, levels, flags = zip(*self.frames)
        self.reset()
        return Clip(b''.join(audio), levels, flags, limited)
