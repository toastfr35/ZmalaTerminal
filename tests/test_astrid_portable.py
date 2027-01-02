"""Exercise the live session without a desktop, credentials or audio drivers."""

import asyncio
import base64
import json
import unittest
from unittest.mock import patch

import numpy as np

from zmala_terminal.experimental.astrid.audio import LiveAudio, BLOCK
from zmala_terminal.experimental.astrid.session import LiveConversation
from tests.test_kei_live import FakeSocket


class AudioPeriods(unittest.TestCase):
    def setUp(self):
        self.audio = LiveAudio(interrupt_rms=0.01)

    def test_capture_reblocks_and_owns_driver_memory(self):
        original = np.arange(3 * BLOCK, dtype=np.int16)
        for chunk in np.split(original.copy(), [256, 768, 1025]):
            self.audio.push_input(chunk)
            chunk.fill(0)
        self.assertEqual(len(self.audio.input), 3)
        combined = np.concatenate([samples for _, samples in self.audio.input])
        np.testing.assert_array_equal(combined, original)
        self.assertTrue(all(len(block) == BLOCK for _, block in self.audio.input))

    def test_overflow_discards_incomplete_period(self):
        self.audio.push_input(np.ones(123, dtype=np.int16))
        self.audio.push_input(np.zeros(BLOCK, dtype=np.int16), overflow=True)
        self.assertFalse(self.audio.input.popleft()[1].any())
        self.assertEqual(self.audio.overruns, 1)

    def test_mono_output_keeps_every_sample_and_lip_timestamp(self):
        self.audio.enqueue(np.full(4 * BLOCK, 4000, '<i2').tobytes())
        expected = np.concatenate([block for block, _, _ in self.audio.output])
        out = np.empty((len(expected), 1), dtype=np.float32)
        for start in range(0, len(out), 512):
            with patch('time.monotonic', return_value=10 + start / 48000):
                self.audio.pull_output(out[start : start + 512], delay=0.05)
        np.testing.assert_array_equal(out[:, 0], expected)
        stamps = [when for when, _ in self.audio.mouth_levels]
        np.testing.assert_allclose(stamps, 10.05 + np.arange(8) / 50)
        self.assertEqual(self.audio.underruns, 0)

    def test_idle_backlog_skips_only_silence_and_keeps_jitter_reserve(self):
        # Simulate live audio catching up after a gap while the caller speaks.
        out = np.empty((BLOCK, 2), np.float32)
        silence = bytes(BLOCK)
        self.audio.enqueue(silence * 6)
        for _ in range(60):
            self.audio.pull_output(out)
            self.audio.enqueue(silence)
        self.audio.enqueue(silence * 10)
        self.audio.pull_output(out)
        self.assertGreaterEqual(len(self.audio.output), 5)
        self.assertLessEqual(len(self.audio.output), 11)
        self.assertGreater(self.audio.skipped_silence, 0)
        self.assertEqual(self.audio.output_drops, 0)
        self.assertEqual(self.audio.underruns, 0)

    def test_idle_catchup_never_discards_soft_onset_or_lip_pose(self):
        out = np.empty((BLOCK, 1), np.float32)
        self.audio.enqueue(bytes(6 * BLOCK))
        for _ in range(60):
            self.audio.pull_output(out)
            self.audio.enqueue(bytes(BLOCK))
        self.audio.enqueue(np.full(BLOCK // 2, 12, '<i2').tobytes())
        self.audio.enqueue(np.full(12 * BLOCK // 2, 2800, '<i2').tobytes())
        expected = np.concatenate([b for b, _, _ in self.audio.output][-13:])
        got = []
        while self.audio.output:
            self.audio.pull_output(out)
            got.append(out[:, 0].copy())
        np.testing.assert_array_equal(np.concatenate(got)[-len(expected) :], expected)
        self.assertEqual(self.audio.mouth_levels[-1][1], 7)

    def test_catchup_survives_a_220ms_delivery_gap_at_speech_onset(self):
        out = np.empty((BLOCK, 2), np.float32)
        self.audio.enqueue(bytes(6 * BLOCK))
        for _ in range(60):
            self.audio.pull_output(out)
            self.audio.enqueue(bytes(BLOCK))
        self.audio.enqueue(np.full(9 * BLOCK // 2, 2800, '<i2').tobytes())
        for _ in range(11):
            self.audio.pull_output(out)
        self.assertEqual(self.audio.underruns, 0)
        self.assertTrue(out.any())

    def test_short_pause_between_words_survives_a_burst(self):
        self.audio.enqueue(np.full(BLOCK // 2, 8000, '<i2').tobytes())
        self.audio.enqueue(bytes(12 * BLOCK))
        self.audio.enqueue(np.full(BLOCK // 2, 8000, '<i2').tobytes())
        out = np.empty((14 * BLOCK, 1), np.float32)
        expected = np.concatenate([b for b, _, _ in self.audio.output])
        self.audio.pull_output(out)
        np.testing.assert_array_equal(out[:, 0], expected)
        self.assertEqual(self.audio.underruns, 0)

    def test_silence_mid_period_stops_microphone_speaker_and_lips(self):
        self.audio.enqueue(np.full(4 * BLOCK, 4000, '<i2').tobytes())
        out = np.empty((256, 2), dtype=np.float32)
        self.audio.pull_output(out)
        self.assertTrue(out.any())
        self.audio.silence()
        self.audio.push_input(np.ones(BLOCK, dtype=np.int16))
        self.audio.pull_output(out)
        self.assertFalse(out.any())
        self.assertFalse(self.audio.input)
        self.assertEqual(self.audio.mouth(), 0)


class PortableSession(unittest.IsolatedAsyncioTestCase):
    async def test_device_release_precedes_network_shutdown(self):
        order = []
        audio = LiveAudio(interrupt_rms=0.01)

        def open_audio(stack):
            stack.callback(order.append, 'released')
            audio.push_input(np.full(BLOCK, 450, dtype=np.int16))

        session = LiveConversation(audio, lambda: 'offline', open_audio)
        socket = FakeSocket()
        send = socket.send
        packets = []

        async def observe(raw):
            event = json.loads(raw)
            if event['type'] == 'session.input_audio.append':
                packets.append(base64.b64decode(event['audio']))
            if event['type'] == 'session.close':
                order.append('closing')
            await send(raw)

        socket.send = observe
        with patch('websockets.connect', return_value=socket):
            task = asyncio.create_task(session.run())
            await asyncio.wait_for(socket.ready.wait(), 3)
            self.assertTrue(session.mic_active)
            session.stop()
            await asyncio.wait_for(task, 3)
        self.assertEqual(order, ['released', 'closing'])
        self.assertEqual([len(p) for p in packets], [960])
        self.assertTrue(any(packets[0]))
        self.assertFalse(session.mic_active)
