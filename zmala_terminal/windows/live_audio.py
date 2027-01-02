"""WASAPI stream adapter for the Logi USB headset."""

import sounddevice as sd

from zmala_terminal.experimental.astrid.audio import BLOCK, LiveAudio as Audio
from zmala_terminal.experimental.astrid.settings import MIC_RATE
from .headset import endpoint, LOGI_INTERRUPT_RMS, microphone_lease


class LiveAudio(Audio):
    def __init__(self):
        super().__init__(interrupt_rms=LOGI_INTERRUPT_RMS)

    def open(self, stack):
        stack.enter_context(microphone_lease())
        stack.enter_context(
            sd.OutputStream(
                device=endpoint('output', 'Windows WASAPI'),
                samplerate=MIC_RATE,
                channels=2,
                blocksize=BLOCK,
                latency='high',
                dtype='float32',
                callback=self.render,
            )
        )
        stack.enter_context(
            sd.InputStream(
                device=endpoint('input'),
                samplerate=MIC_RATE,
                channels=1,
                blocksize=BLOCK,
                dtype='int16',
                extra_settings=sd.WasapiSettings(exclusive=True),
                callback=self.record,
            )
        )

    def record(self, data, frames, times, status):
        self.push_input(data[:, 0], overflow=bool(status and status.input_overflow))

    def render(self, out, frames, times, status):
        delay = times.outputBufferDacTime - times.currentTime if times else 0.0
        self.pull_output(out, delay=delay, underflow=bool(status and status.output_underflow))
