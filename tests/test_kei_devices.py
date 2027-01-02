"""Exercise Astrid's PC audio boundaries without opening any physical devices."""

import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

import numpy as np
import sounddevice as sd

from zmala_terminal.windows.assistant_comparison import Playback
from zmala_terminal.experimental.astrid.settings import LIP_SAMPLES, MIC_RATE
from zmala_terminal.windows import headset
from zmala_terminal.windows.assistant_voice import Conversation


class ComparisonPlaybackTests(unittest.TestCase):
    def setUp(self):
        self.player = Playback(np.zeros(10 * LIP_SAMPLES, dtype=np.float32))
        self.stream = Mock()
        self.enterContext(patch('zmala_terminal.windows.assistant_comparison.endpoint', return_value=2))
        self.enterContext(patch.object(sd, 'OutputStream', return_value=self.stream))
        self.clock = self.enterContext(
            patch('zmala_terminal.windows.assistant_comparison.time.monotonic', return_value=1.0)
        )

    def test_back_from_end_immediately_changes_the_frame(self):
        self.player.offset = len(self.player.samples)
        self.player.step(-1)
        self.assertEqual(self.player.position(), 8 * LIP_SAMPLES)

    def test_device_time_cannot_advance_past_audio_submitted(self):
        self.player.play()
        times = SimpleNamespace(currentTime=1.0, outputBufferDacTime=1.05)
        self.player.render(
            np.empty((LIP_SAMPLES, 2)), LIP_SAMPLES, times, SimpleNamespace(output_underflow=False)
        )
        self.clock.return_value = 1.03
        self.assertEqual(self.player.position(), 0)
        self.clock.return_value = 1.06
        self.assertAlmostEqual(self.player.position(), MIC_RATE // 100, delta=1)
        self.clock.return_value = 4.0
        self.assertTrue(self.player.stalled())
        self.player.pause()
        self.assertEqual(self.player.position(), LIP_SAMPLES)
        self.stream.close.assert_called_once()

    def test_disconnected_device_is_released_even_if_abort_fails(self):
        self.stream.start.side_effect = sd.PortAudioError('device gone')
        self.stream.abort.side_effect = sd.PortAudioError('device gone')
        with self.assertRaises(sd.PortAudioError):
            self.player.play()
        self.stream.close.assert_called_once()
        self.assertIsNone(self.player.stream)
        self.assertIsNone(self.player.origin)


class HeadsetTests(unittest.TestCase):
    def test_stalled_microphone_is_released_for_retry(self):
        with patch('zmala_terminal.windows.assistant_voice.SpeechDetector'):
            session = Conversation()
        with (
            patch.object(sd, 'InputStream') as stream,
            patch('zmala_terminal.windows.assistant_voice.endpoint'),
            patch('zmala_terminal.windows.assistant_voice.DEVICE_TIMEOUT', 0),
        ):
            stream.return_value.__enter__.return_value.read_available = 0
            with self.assertRaisesRegex(OSError, 'stalled'):
                session.read_input()
            self.assertFalse(session.mic_active)
            stream.return_value.__exit__.assert_called_once()
        with headset.microphone_lease():
            pass

    def test_no_fallback_to_an_unrelated_input(self):
        devices = [
            dict(hostapi=0, name='Laptop array', max_input_channels=1),
            dict(hostapi=0, name='Logi USB Headset', max_input_channels=0),
        ]
        with (
            patch.object(sd, 'query_hostapis', return_value=[{'name': 'Windows WASAPI'}]),
            patch.object(sd, 'query_devices', return_value=devices),
        ):
            with self.assertRaises(RuntimeError):
                headset.endpoint('input')


class LiveAdapterTests(unittest.TestCase):
    def test_live_wasapi_callback_clock_and_stereo(self):
        from zmala_terminal.windows.assistant_live import LiveConversation
        from zmala_terminal.experimental.astrid.audio import BLOCK

        session = LiveConversation()
        audio = session.audio
        self.assertEqual(audio._interrupt_rms, headset.LOGI_INTERRUPT_RMS)
        data = np.full((BLOCK, 1), 4000, dtype=np.int16)
        audio.record(data, BLOCK, None, SimpleNamespace(input_overflow=False))
        self.assertEqual(len(audio.input), 1)
        audio.enqueue(np.tile(data, (5, 1)).tobytes())
        out = np.empty((BLOCK, 2), dtype=np.float32)
        clock = SimpleNamespace(currentTime=1, outputBufferDacTime=1.05)
        with patch('time.monotonic', return_value=2.0):
            audio.render(out, BLOCK, clock, SimpleNamespace(output_underflow=False))
            self.assertEqual(audio.mouth(), 0)
            np.testing.assert_array_equal(out[:, 0], out[:, 1])
            self.assertTrue(out.any())
        with patch('time.monotonic', return_value=2.06):
            self.assertGreater(audio.mouth(), 0)
        session.stop()
        audio.render(out, BLOCK, None, None)
        self.assertFalse(out.any())

    def test_missing_pc_key_never_starts_audio_or_network(self):
        import asyncio
        from zmala_terminal.windows.assistant_live import LiveConversation

        with patch('pathlib.Path.read_text', return_value='  '), patch('websockets.connect') as connect:
            with self.assertRaises(FileNotFoundError):
                asyncio.run(LiveConversation().run())
        connect.assert_not_called()
