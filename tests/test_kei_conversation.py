"""Offline regression tests for hands-free conversation and local replay."""

import asyncio
import threading
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np

from zmala_terminal.windows import assistant_voice as voice
from zmala_terminal.windows.assistant_capture import Clip


class ConversationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        with patch.object(voice, 'SpeechDetector'):
            self.session = voice.Conversation()
        s = self.session
        s.cloud.transcribe = AsyncMock(return_value='Bonjour')
        s.cloud.answer = AsyncMock(return_value='Bonjour !')
        s.speaker.speak = MagicMock(side_effect=lambda text, valid, started: started())
        self.ready = asyncio.Event()

        def reader():
            s._loop.call_soon_threadsafe(self.ready.set)
            s.closed.wait(5)

        s.read_input = reader
        self.running = asyncio.create_task(s.run())
        await asyncio.wait_for(self.ready.wait(), 1)

    async def asyncTearDown(self):
        self.session.stop()
        await asyncio.wait_for(self.running, 2)

    async def wait_until(self, predicate):
        async with asyncio.timeout(2):
            while not predicate():
                await asyncio.sleep(0.001)

    def phrase(self, data):
        self.session.begin_phrase()
        self.session.submit_phrase(data)

    async def test_latest_turn_does_not_wait_for_two_stale_requests(self):
        s = self.session
        cancelled = []

        async def transcribe(data):
            if data == b'ABC':
                return 'question complète'
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.append(data)
                raise

        s.cloud.transcribe.side_effect = transcribe
        for count, data in enumerate((b'A', b'B', b'C'), 1):
            self.phrase(data)
            await self.wait_until(lambda: s.cloud.transcribe.await_count == count)
        await self.wait_until(lambda: s.phase is voice.Phase.LISTENING)
        self.assertEqual(cancelled, [b'A', b'AB'])
        self.assertEqual(s.history[0]['content'], 'question complète')
        self.assertEqual(s.unanswered, b'')
        s.speaker.speak.assert_called_once()

    async def test_continuation_while_thinking_retains_first_phrase(self):
        s = self.session

        async def answer(history):
            if history[-1]['content'] == 'Je voudrais':
                await asyncio.Event().wait()
            return 'D’accord.'

        s.cloud.transcribe.side_effect = ['Je voudrais', 'Je voudrais un thé']
        s.cloud.answer.side_effect = answer
        self.phrase(b'first')
        await self.wait_until(lambda: s.phase is voice.Phase.THINKING)
        self.phrase(b'more')
        await self.wait_until(lambda: s.phase is voice.Phase.LISTENING)
        s.cloud.transcribe.assert_awaited_with(b'firstmore')
        self.assertEqual(s.history[0]['content'], 'Je voudrais un thé')

    async def test_interruption_after_output_starts_is_new_request(self):
        s = self.session
        interrupted = threading.Event()

        def playback(text, valid, started):
            if not started():
                return False
            if s.turn == 1:
                for _ in range(200):
                    if not valid():
                        interrupted.set()
                        return False
                    threading.Event().wait(0.005)
            return True

        s.speaker.speak.side_effect = playback
        self.phrase(b'one')
        await self.wait_until(lambda: s.phase is voice.Phase.SPEAKING)
        self.phrase(b'two')
        await self.wait_until(lambda: s.phase is voice.Phase.LISTENING and interrupted.is_set())
        s.cloud.transcribe.assert_awaited_with(b'two')
        self.assertEqual(len(s.history), 2)

    async def test_exit_when_response_already_in_flight(self):
        s = self.session

        async def late(messages):
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                return 'obsolete'

        s.cloud.answer.side_effect = late
        self.phrase(b'question')
        await self.wait_until(lambda: s.phase is voice.Phase.THINKING)
        s.stop()
        await self.running
        self.assertEqual(s.phase, voice.Phase.CLOSED)
        s.speaker.speak.assert_not_called()
        self.assertEqual(s.unanswered, b'')

    async def test_failed_playback_does_not_change_history(self):
        s = self.session
        s.speaker.speak.side_effect = OSError('device unavailable')
        with self.assertLogs(level='WARNING'):
            self.phrase(b'one')
            await self.wait_until(lambda: s.phase is voice.Phase.LISTENING)
        self.assertFalse(s.history)
        self.assertFalse(s.unanswered)

    async def test_greeting_can_be_interrupted_without_false_ready(self):
        s = self.session
        s._launch(0, None)
        s.begin_phrase()
        self.assertEqual(s.greeting, 'interrupted')
        self.assertFalse(s.mic_active)
        await asyncio.sleep(0.01)
        s.speaker.speak.assert_not_called()

    async def test_disconnect_invalidates_transcription(self):
        s = self.session
        s.cloud.transcribe.side_effect = lambda _: 'abandoned'
        self.phrase(b'question')
        s.stop(failed=True)
        await asyncio.sleep(0.01)
        self.assertFalse(s.mic_active)
        self.assertEqual(s.phase, voice.Phase.FAILED)
        s.cloud.transcribe.assert_not_called()
        s.speaker.speak.assert_not_called()

    async def test_local_diagnostics_never_upload(self):
        s = self.session
        s.diagnostic = True
        await s.reply(s.turn, b'audio')
        s.cloud.transcribe.assert_not_called()
        s.cloud.answer.assert_not_called()

    async def test_diagnostic_replay_does_not_resubmit(self):
        s = self.session
        s.diagnostic = s.recognition = True
        raw = np.arange(voice.FRAME_SAMPLES, dtype='<i2')
        s.last_clip = Clip(raw.tobytes(), (), (), False)
        await s.reply(s.turn, s.last_clip.pcm)
        with patch.object(voice, 'endpoint'), patch.object(voice.sd, 'OutputStream') as out:
            out.return_value.__enter__.return_value.write.return_value = False
            s.replay.set()
            s.start_replay()
            await self.wait_until(lambda: not s.playing.is_set())
            data = out.return_value.__enter__.return_value.write.call_args.args[0]
            for channel in data.T:
                np.testing.assert_array_equal(channel, raw)
        self.assertEqual(s.phase, voice.Phase.LISTENING)
        s.cloud.transcribe.assert_awaited_once_with(s.last_clip.pcm)
        s.cloud.answer.assert_not_called()
