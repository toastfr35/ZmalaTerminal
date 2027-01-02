"""Headless speech playback tests. No device, cloud request or voice model is used."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from zmala_terminal.windows import assistant_playback as audio


class FakeStream:
    def __init__(self, callback, **kwargs):
        self.callback = callback
        self.active = True
        self.aborted = False
        self.buffers = []

    def __enter__(self):
        self.pump()  # Device can start calling before the worker has accepted playback.
        return self

    def __exit__(self, *args):
        self.active = False

    def pump(self):
        out = np.empty((960, 2), dtype=np.float32)
        timing = SimpleNamespace(currentTime=0, outputBufferDacTime=0.01)
        try:
            self.callback(out, len(out), timing, None)
        except (audio.sd.CallbackStop, audio.sd.CallbackAbort):
            self.active = False
        self.buffers.append(out)

    def abort(self):
        self.aborted = True
        self.active = False


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        self.speaker = audio.Speaker()
        self.started = Mock(return_value=True)
        self.valid = True
        self.clock = 0.0
        self.frames = [
            SimpleNamespace(sample_rate=24000, audio_float_array=np.full(1200, 0.15, dtype=np.float32))
        ]
        audio._voice.cache_clear()
        self.addCleanup(audio._voice.cache_clear)
        self.load = self.enterContext(patch.object(audio.PiperVoice, 'load'))
        self.load.return_value.synthesize.return_value = self.frames
        self.enterContext(patch.object(audio, 'endpoint', return_value=1))
        self.output = self.enterContext(patch.object(audio.sd, 'OutputStream', side_effect=self.open))
        self.enterContext(
            patch.object(
                audio,
                'time',
                perf_counter=lambda: self.clock,
                monotonic=lambda: self.clock,
                sleep=lambda _: self.tick(),
            )
        )
        self.mouths = []

    def open(self, **kwargs):
        self.stream = FakeStream(**kwargs)
        return self.stream

    def tick(self):
        self.stream.pump()
        self.clock += 0.02
        self.mouths.append(self.speaker.mouth())

    def speak(self):
        return self.speaker.speak('Bonjour.', lambda: self.valid, self.started)

    def test_stereo_timing_and_reuse(self):
        self.assertTrue(self.speak())
        self.started.assert_called_once()
        self.assertFalse(self.stream.buffers[0].any())
        start, samples = self.speaker.reference
        self.assertEqual(start, 0.01)
        self.assertFalse(samples.flags.writeable)
        self.assertEqual(samples.shape, (2400,))
        rendered = np.concatenate(self.stream.buffers[1:])
        for channel in rendered.T:
            np.testing.assert_array_equal(channel[:2400], samples)
            self.assertFalse(channel[2400:].any())
        self.assertGreater(max(self.mouths), 0)
        self.assertEqual(self.speaker.mouth(), 0)
        self.speaker = audio.Speaker()
        self.assertTrue(self.speak())
        self.load.assert_called_once()

    def test_superseded_during_synthesis(self):
        def sentences():
            self.valid = False
            yield self.frames[0]
            self.fail('Synthesized another sentence after cancellation')

        self.load.return_value.synthesize.return_value = sentences()
        self.assertFalse(self.speak())
        self.output.assert_not_called()
        self.started.assert_not_called()

    def test_cancel_before_speech(self):
        self.started.return_value = False
        self.assertFalse(self.speak())
        self.assertTrue(self.stream.aborted)
        self.assertIsNone(self.speaker.reference)

    def test_interrupt_during_playback(self):
        def interrupt():
            self.stream.pump()
            self.clock += 0.02
            self.valid = False

        self.tick = interrupt
        self.assertFalse(self.speak())
        self.assertTrue(self.stream.aborted)
        self.assertEqual(len(self.speaker.reference[1]), 480)
        self.assertEqual(self.speaker.mouth(), 0)

    def test_stalled_device(self):
        self.tick = lambda: setattr(self, 'clock', self.clock + 3)
        with self.assertRaisesRegex(RuntimeError, 'stalled'):
            self.speak()
        self.assertTrue(self.stream.aborted)
        self.assertEqual(self.speaker.mouth(), 0)

    def test_truncated_playback(self):
        self.tick = lambda: setattr(self.stream, 'active', False)
        with self.assertRaisesRegex(RuntimeError, 'Incomplete'):
            self.speak()
        self.assertEqual(self.speaker.mouth(), 0)
