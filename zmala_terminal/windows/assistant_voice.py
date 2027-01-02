"""One hands-free session. Tk owns the screen, the audio thread owns the detector.

The session loop runs at most one current cloud turn. Speech onset invalidates
the old turn immediately, including playback, before the next phrase is ready.
"""

import asyncio
import logging
import queue
import threading
import time

import numpy as np
import sounddevice as sd

from .assistant_capture import SpeechDetector
from zmala_terminal.experimental.astrid.settings import (
    DEFAULT_PAUSE,
    FRAME_SAMPLES,
    MIC_RATE,
    MIC_FRESH_SECONDS,
    Phase,
    DEFAULT_MODEL,
    DEVICE_TIMEOUT,
)
from .assistant_cloud import Cloud, failure_message
from .assistant_playback import Speaker
from .headset import LOGI_INTERRUPT_RMS, endpoint, audio_thread, microphone_lease

MAX_QUESTION_BYTES = 120 * MIC_RATE * 2


class Conversation:
    def __init__(self, diagnostic=False, pause_ms=DEFAULT_PAUSE, recognition=False, model=DEFAULT_MODEL):
        self.recognition = diagnostic and recognition
        self.diagnostic = diagnostic
        self.detector = SpeechDetector(pause_ms, interrupt_rms=LOGI_INTERRUPT_RMS)
        self.cloud = Cloud(model)
        self.speaker = Speaker()
        self.events = queue.Queue()
        self.closed = threading.Event()
        self.capture_error = False
        self.last_frame = 0
        self.input_level = 0.0
        self.overruns = 0
        self.phase = Phase.STARTING
        self.greeting = 'disabled' if diagnostic else 'pending'
        self.turn = 0
        self.unanswered = b''
        self.history = []
        self._lock = threading.RLock()
        self._loop = None
        self._task = None
        self._echo_until = 0

        self.last_clip = None
        self.replay = threading.Event()
        self.playing = threading.Event()
        self.play_position = 0
        self.underruns = 0
        self.playback_api = 'Windows WASAPI'

    @property
    def mic_active(self):
        return (
            not self.closed.is_set()
            and not self.capture_error
            and self.last_frame > 0
            and time.monotonic() - self.last_frame < MIC_FRESH_SECONDS
        )

    def valid(self, turn):
        return not self.closed.is_set() and turn == self.turn

    def event(self, turn, label, caption=''):
        if self.valid(turn):
            self.events.put((turn, label, caption))

    def transition(self, turn, phase, caption=''):
        with self._lock:
            if not self.valid(turn) or self.capture_error:
                return False
            if self.phase is Phase.SPEAKING:
                self._echo_until = time.monotonic() + 0.3
            self.phase = phase
            self.event(turn, phase.value, caption)
            return True

    def stop(self, failed=False):
        with self._lock:
            if self.closed.is_set():
                return
            self.turn += 1
            self.unanswered = b''
            self.history = []
            self.last_clip = None
            if failed:
                self.capture_error = True
                self.phase = Phase.FAILED
                self.event(self.turn, self.phase.value, 'Bouton vert pour réessayer.')
            else:
                self.closed.set()
                self.phase = Phase.CLOSED
            if self._loop:
                self._loop.call_soon_threadsafe(self._cancel)

    def _cancel(self):
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _launch(self, turn, pcm):
        if self.valid(turn) and not self.capture_error:
            self._cancel()
            self._task = self._group.create_task(self.reply(turn, pcm))

    def begin_phrase(self):
        with self._lock:
            if self.closed.is_set() or self.capture_error:
                return
            if self.greeting == 'pending':
                self.greeting = 'interrupted'
            self.turn += 1
            self._loop.call_soon_threadsafe(self._cancel)
            self.event(self.turn, 'transcript', '')
            self.transition(self.turn, Phase.RECORDING)

    def submit_phrase(self, pcm):
        with self._lock:
            if self.closed.is_set() or self.capture_error:
                return
            # Speech before playback is a continuation of the same request.
            if len(self.unanswered) + len(pcm) > MAX_QUESTION_BYTES:
                self.unanswered = b''
                self.transition(
                    self.turn, Phase.LISTENING, 'Phrase trop longue. Veuillez la raccourcir.'
                )
                return
            self.unanswered += pcm
            self.transition(self.turn, Phase.TRANSCRIBING)
            self._loop.call_soon_threadsafe(self._launch, self.turn, self.unanswered)

    def mouth(self):
        return self.speaker.mouth() if self.phase is Phase.SPEAKING else 0

    async def speak(self, turn, text):
        def started():
            with self._lock:
                if not self.transition(turn, Phase.SPEAKING, text):
                    return False
                self.unanswered = b''
                return True

        return await asyncio.to_thread(self.speaker.speak, text, lambda: self.valid(turn), started)

    async def reply(self, turn, pcm):
        if not self.valid(turn) or self.capture_error:
            return
        if self.diagnostic:
            if self.recognition:
                await self.recognize_clip(turn, pcm)
            return

        history = None
        try:
            if pcm is None:
                answer = 'Bonjour, je vous écoute.'
            else:
                text = await self.cloud.transcribe(pcm)
                if not self.valid(turn):
                    return
                if not text:
                    self.event(turn, 'transcript', 'Aucune parole reconnue')
                    self.finish(turn)
                    return
                command = text.casefold().replace("'", '’').strip(' .!?')
                if command in ('au revoir', 'quitter', 'quitter l’assistant'):
                    self.event(turn, 'exit')
                    return
                self.event(turn, 'transcript', text)
                if not self.transition(turn, Phase.THINKING):
                    return
                history = self.history[-12:] + [{'role': 'user', 'content': text}]
                answer = await self.cloud.answer(history)

            if not self.transition(turn, Phase.SYNTHESIZING):
                return
            if await self.speak(turn, answer):
                if history is not None:
                    history.append({'role': 'assistant', 'content': answer})
                self.finish(turn, history=history)
        except Exception as exc:
            logging.warning('Conversation failed (%s)', type(exc).__name__)
            if self.phase in (Phase.SYNTHESIZING, Phase.SPEAKING):
                message = 'Lecture impossible. Vérifiez la sortie du casque.'
            else:
                message = failure_message(exc, self.cloud.provider)
            self.finish(turn, error=message)

    def finish(self, turn, history=None, error=''):
        with self._lock:
            if not self.valid(turn):
                return
            if turn == 0:
                self.greeting = 'failed' if error else 'completed'
            if history is not None:
                self.history = history
            self.unanswered = b''
            self.transition(turn, Phase.LISTENING, error)

    async def recognize_clip(self, turn, pcm):
        try:
            text = await self.cloud.transcribe(pcm) or 'Aucune parole reconnue.'
        except Exception as exc:
            text = failure_message(exc, self.cloud.provider)
        self.event(turn, 'transcript', text)

    @audio_thread()
    def play_clip(self, turn, clip):
        error = ''
        try:
            samples = np.repeat(np.frombuffer(clip.pcm, dtype='<i2')[:, None], 2, axis=1)
            with sd.OutputStream(
                device=endpoint('output', self.playback_api),
                channels=2,
                samplerate=MIC_RATE,
                dtype='int16',
                latency='high',
            ) as output:
                for start in range(0, len(samples), FRAME_SAMPLES):
                    if not self.valid(turn):
                        output.abort()
                        return
                    chunk = samples[start : start + FRAME_SAMPLES]
                    if output.write(chunk):
                        self.underruns += 1
                    self.play_position = (start + len(chunk)) / len(samples)
            self.closed.wait(0.18)
        except Exception as exc:
            logging.warning('Replay failed (%s)', type(exc).__name__)
            error = 'Lecture impossible. Vérifiez la sortie du casque.'
        finally:
            self.transition(turn, Phase.LISTENING, error)
            self.playing.clear()

    def start_replay(self):
        with self._lock:
            if not self.last_clip or self.closed.is_set() or self.capture_error:
                return
            alternate = (
                not self.recognition and self.replay.is_set() and self.playback_api == 'Windows WASAPI'
            )
            self.playback_api = 'MME' if alternate else 'Windows WASAPI'
            self.underruns = 0
            self.replay.clear()
            self.detector.reset()
            self.play_position = 0
            self.playing.set()
            self.transition(self.turn, Phase.REPLAYING)
            threading.Thread(
                target=self.play_clip, args=(self.turn, self.last_clip), daemon=True
            ).start()

    def process_frame(self, block, overflow):
        detector = self.detector
        if overflow:
            self.overruns += 1
            detector.reset()
            self.input_level = 0
            if self.diagnostic and not self.playing.is_set():
                self.transition(self.turn, Phase.LISTENING, 'Coupure du micro. Veuillez répéter.')
            elif self.phase is Phase.RECORDING:
                self.finish(self.turn, error='Coupure du micro. Veuillez répéter.')
            return
        if not self.last_frame:
            if self.diagnostic:
                self.transition(self.turn, Phase.LISTENING)
            else:
                self._loop.call_soon_threadsafe(self._launch, 0, None)
        self.last_frame = time.monotonic()
        if self.diagnostic:
            if self.playing.is_set():
                self.input_level = 0
                return
            if self.replay.is_set() and self.last_clip and not detector.frames:
                self.start_replay()
                return

        capturing = bool(detector.frames)
        echo = self.phase is Phase.SPEAKING or time.monotonic() < self._echo_until
        clip = detector.feed(block, self.speaker.reference if echo else None, playing=echo)
        self.input_level = detector.level
        if not capturing and detector.frames:
            self.replay.clear()
            self.begin_phrase()
        if clip is None or self.closed.is_set():
            return
        if self.diagnostic:
            self.last_clip = clip
            if self.recognition:
                self._loop.call_soon_threadsafe(self._launch, self.turn, clip.pcm)
            self.start_replay()
        else:
            self.submit_phrase(clip.pcm)

    @audio_thread()
    def read_input(self):
        try:
            with microphone_lease():
                if self.closed.is_set():
                    return
                with sd.InputStream(
                    device=endpoint('input'),
                    samplerate=MIC_RATE,
                    channels=1,
                    dtype='int16',
                    extra_settings=sd.WasapiSettings(exclusive=True),
                ) as stream:
                    deadline = time.monotonic() + DEVICE_TIMEOUT
                    while not self.closed.is_set():
                        if stream.read_available < FRAME_SAMPLES:
                            if not stream.active or time.monotonic() >= deadline:
                                raise OSError('Microphone stalled')
                            self.closed.wait(0.005)
                            continue
                        block, overflow = stream.read(FRAME_SAMPLES)
                        deadline = time.monotonic() + DEVICE_TIMEOUT
                        if self.closed.is_set():
                            break
                        if not stream.active:
                            raise RuntimeError('Microphone stopped')
                        self.process_frame(block, overflow)
        finally:
            self.last_frame = 0

    async def run(self):
        self._loop = asyncio.get_running_loop()
        try:
            async with asyncio.TaskGroup() as self._group:
                try:
                    await asyncio.to_thread(self.read_input)
                except Exception as exc:
                    logging.warning('Assistant capture failed (%s)', type(exc).__name__)
                    self.stop(failed=True)
                finally:
                    self._cancel()
        finally:
            with self._lock:
                self._loop = None
            await self.cloud.close()

    def capture(self):
        asyncio.run(self.run())
