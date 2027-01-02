"""Offline playback leakage tests. No audio device or transcription service needed."""

import unittest
from unittest.mock import patch

import numpy as np

from zmala_terminal.windows import assistant_capture as capture


class PlaybackLeakageTests(unittest.TestCase):
    def setUp(self):
        # Force the voice classifier to report speech, even for very quiet input.
        # This isolates the reference check from models, microphones and drivers.
        vad = patch.object(capture, 'SpeechProbability')
        self.addCleanup(vad.stop)
        vad.start().return_value.score.return_value = 0.99
        self.detector = capture.SpeechDetector(pause_ms=32)
        rng = np.random.default_rng(7)
        self.output = rng.uniform(-0.5, 0.5, capture.MIC_RATE).astype(np.float32)
        self.voice = rng.uniform(-0.5, 0.5, 4 * capture.FRAME_SAMPLES)
        self.reference = (10.0, self.output)
        self.offset = 6057
        self.echo = self.output[self.offset : self.offset + len(self.voice)]

    def feed(self, samples, reference, delay=0.079):
        raw = (samples * 32768).astype('<i2')
        for index, block in enumerate(raw.reshape(-1, capture.FRAME_SAMPLES, 1)):
            end = self.offset + (index + 1) * capture.FRAME_SAMPLES
            now = self.reference[0] + end / capture.MIC_RATE + delay
            with patch.object(capture.time, 'perf_counter', return_value=now):
                self.detector.feed(block, reference)
        return raw.tobytes()

    def assert_captured(self, raw):
        self.detector.vad.score.return_value = 0
        silence = np.zeros((capture.FRAME_SAMPLES, 1), dtype='<i2')
        clip = self.detector.feed(silence)
        self.assertIsNotNone(clip)
        self.assertEqual(clip.pcm, raw + silence.tobytes())

    def test_no_reference_does_not_gate_speech(self):
        self.assert_captured(self.feed(self.echo, None))

    def test_quiet_unrelated_voice_is_preserved(self):
        self.assert_captured(self.feed(0.001 * self.voice, self.reference))

    def test_delayed_attenuated_echo_cannot_start_a_turn(self):
        self.feed(self.echo * 0.003, self.reference)
        self.assertFalse(self.detector.frames)
        self.assert_captured(self.feed(self.voice, self.reference))

    def test_speaking_over_kei_preserves_exact_mic_samples(self):
        self.assert_captured(self.feed(self.echo + self.voice * 0.4, self.reference))

    def test_stale_reference_is_ignored(self):
        self.assert_captured(self.feed(self.echo, self.reference, delay=2.0))

    def test_silent_output_cannot_hide_voice(self):
        self.assert_captured(self.feed(self.voice, (10.0, np.zeros_like(self.output))))


class HeadsetInterruptionTests(unittest.TestCase):
    def setUp(self):
        from zmala_terminal.windows.assistant_voice import LOGI_INTERRUPT_RMS

        self.enterContext(patch.object(capture, 'SpeechProbability'))
        self.detector = capture.SpeechDetector(pause_ms=32, interrupt_rms=LOGI_INTERRUPT_RMS)
        self.detector.vad.score.return_value = 0.99
        self.faint = np.full(capture.FRAME_SAMPLES, 55, dtype='<i2')
        self.loud = np.full(capture.FRAME_SAMPLES, 400, dtype='<i2')

    def test_acoustic_leakage_and_one_click_do_not_trigger(self):
        for block in [self.faint] * 12 + [self.loud] + [self.faint] * 16:
            self.detector.feed(block, playing=True)
            self.assertFalse(self.detector.frames)
        self.detector.vad.score.return_value = 0
        self.detector.feed(self.faint)
        self.assertFalse(self.detector.frames)
        self.assertEqual(self.detector.voiced, 0)

    def test_real_interruption_keeps_onset_and_does_not_reset(self):
        blocks = [self.faint, self.loud, self.faint, self.loud]
        for block in blocks:
            self.detector.feed(block, playing=True)
        self.assertTrue(self.detector.frames)
        self.detector.vad.score.return_value = 0
        clip = self.detector.feed(self.faint, playing=True)
        self.assertEqual(clip.pcm, np.concatenate(blocks + [self.faint]).tobytes())

    def test_quiet_speech_at_end_of_playback_keeps_first_syllable(self):
        for _ in range(8):
            self.detector.feed(self.faint, playing=True)
        self.assertFalse(self.detector.frames)
        for _ in range(3):
            self.detector.feed(self.faint)
        self.assertEqual(len(self.detector.frames), 11)

    def test_non_speech_never_interrupts_even_when_loud(self):
        self.detector.vad.score.return_value = 0
        for _ in range(20):
            self.detector.feed(self.loud, playing=True)
        self.assertFalse(self.detector.frames)
