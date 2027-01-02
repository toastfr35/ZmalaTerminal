"""Astrid's local French voice and buffered USB headset playback."""

from functools import lru_cache
import math
from pathlib import Path
import threading
import time

import numpy as np
from piper_tts import PiperVoice
from scipy.signal import resample_poly
import sounddevice as sd


from zmala_terminal.experimental.astrid.settings import (
    MIC_RATE as RATE,
    LIP_SAMPLES,
    LIP_FPS,
    DEVICE_TIMEOUT,
)
from .headset import audio_thread, endpoint

VOICE_MODEL = Path(__file__).resolve().parents[1] / 'data/kei-voice/fr_FR-siwis-medium.onnx'
# Only one worker may own the shared Piper voice and headset. The callback never waits.
_speaker_lock = threading.Lock()


@lru_cache(maxsize=1)
def _voice():
    return PiperVoice.load(str(VOICE_MODEL))


def _synthesize(text, valid):
    voice = _voice()
    if not valid():
        return None
    parts = []
    for sentence in voice.synthesize(text):
        if not valid():
            return None
        factor = math.gcd(RATE, sentence.sample_rate)
        parts.append(
            resample_poly(sentence.audio_float_array, RATE // factor, sentence.sample_rate // factor)
        )
        if not valid():
            return None
    if not parts or not any(part.size for part in parts):
        raise RuntimeError('Empty speech audio')
    samples = np.concatenate(parts).astype(np.float32, copy=False)
    np.clip(samples, -1, 1, out=samples)
    samples.setflags(write=False)
    return samples


class Speaker:
    def __init__(self):
        self._reference = None
        self._timeline = None

    @property
    def reference(self):
        """Most recent DAC start time and mono 48 kHz audio for echo comparison."""
        return self._reference

    def mouth(self):
        timeline = self._timeline
        if timeline is None:
            return 0
        start, levels = timeline
        index = math.floor((time.perf_counter() - start) * LIP_FPS)
        return int(levels[index]) if 0 <= index < len(levels) else 0

    def speak(self, text, valid, started):
        """Return False if superseded. Synthesis or device failures raise."""
        while valid():
            if not _speaker_lock.acquire(timeout=0.025):
                continue
            try:
                if not valid():
                    return False
                samples = _synthesize(text, valid)
                if samples is None or not valid():
                    return False
                return self._play(samples, valid, started)
            finally:
                self._timeline = None
                _speaker_lock.release()
        return False

    @audio_thread()
    def _play(self, samples, valid, started):
        chunks = np.pad(samples, (0, -len(samples) % LIP_SAMPLES)).reshape(-1, LIP_SAMPLES)
        rms = np.sqrt(np.mean(chunks**2, axis=1))
        levels = np.clip(np.rint((rms - 0.008) * 75), 0, 12)
        ready = False
        completed = False
        offset = 0

        def playback(out, frames, times, status):
            nonlocal offset
            out.fill(0)
            if not valid():
                raise sd.CallbackAbort()
            if not ready:
                return
            if offset == 0:
                start = time.perf_counter() + (times.outputBufferDacTime - times.currentTime)
                self._reference = start, samples
                self._timeline = start, levels
            count = min(frames, len(samples) - offset)
            out[:count] = samples[offset : offset + count, None]
            offset += count
            if offset == len(samples):
                raise sd.CallbackStop()

        with sd.OutputStream(
            device=endpoint('output', 'Windows WASAPI'),
            samplerate=RATE,
            channels=2,
            dtype='float32',
            latency='high',
            callback=playback,
        ) as stream:
            try:
                if not valid() or not started():
                    return False
                ready = True
                last_offset = 0
                progress = time.monotonic()
                while stream.active and valid():
                    if offset != last_offset:
                        last_offset = offset
                        progress = time.monotonic()
                    elif time.monotonic() - progress > DEVICE_TIMEOUT:
                        raise RuntimeError('Headset playback stalled')
                    time.sleep(0.015)
                if not valid():
                    return False
                if offset < len(samples):
                    raise RuntimeError('Incomplete headset playback')
                completed = True
                return True
            finally:
                if stream.active:
                    stream.abort()
                if not completed and self._timeline is not None:
                    start, _ = self._timeline
                    heard = max(0, round((time.perf_counter() - start) * RATE))
                    if heard < len(samples):
                        self._reference = start, samples[:heard]
