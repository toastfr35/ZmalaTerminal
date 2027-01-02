"""Offline checks for the live mode. No real microphone or network access."""

import asyncio
import base64
import json
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

from zmala_terminal.experimental.astrid.session import LiveConversation, start_event
from zmala_terminal.experimental.astrid.audio import LiveAudio, BLOCK


class LiveAudioTests(unittest.TestCase):
    def test_continuous_pcm_across_split_packets(self):
        x = (np.sin(np.arange(4800) * 0.1) * 10000).astype('<i2')
        combined, split = LiveAudio(interrupt_rms=0.01), LiveAudio(interrupt_rms=0.01)
        combined.enqueue(x.tobytes())
        for chunk in np.array_split(x, 7):
            split.enqueue(chunk.tobytes())
        self.assertEqual(len(split.output), 10)
        for frame, reference in zip(split.output, combined.output):
            np.testing.assert_array_equal(frame[0], reference[0])

    def test_gaze_anticipates_speech_without_consuming_or_playing_it(self):
        audio = LiveAudio(interrupt_rms=0.01)
        audio.enqueue(np.zeros(4800, '<i2').tobytes())
        self.assertFalse(audio.speech_queued())
        audio.enqueue(np.full(4800, 4000, '<i2').tobytes())
        queued = len(audio.output)
        self.assertTrue(audio.speech_queued())
        self.assertEqual(queued, len(audio.output))
        self.assertEqual(0, audio.mouth())
        audio.silence()
        self.assertFalse(audio.speech_queued())

    def test_stereo_and_lips_follow_device_clock(self):
        audio = LiveAudio(interrupt_rms=0.01)
        audio.enqueue(np.full(4800, 4000, '<i2').tobytes())
        out = np.zeros((BLOCK, 2), dtype=np.float32)
        with patch('zmala_terminal.experimental.astrid.audio.time.monotonic', return_value=5.0) as now:
            audio.pull_output(out, delay=0.05)
            np.testing.assert_array_equal(out[:, 0], out[:, 1])
            self.assertEqual(audio.mouth(), 0)
            now.return_value = 5.06
            self.assertGreater(audio.mouth(), 0)
            now.return_value = 5.25
            self.assertEqual(audio.mouth(), 0)

    def test_suppresses_soft_leakage_during_playback_only(self):
        audio = LiveAudio(interrupt_rms=0.01)
        audio.voice_until = 10.0
        quiet = np.full(BLOCK, 55, '<i2')
        strong = np.full(BLOCK, 850, '<i2')
        self.assertEqual(audio.upstream(9.0, quiet), bytes(BLOCK))
        self.assertNotEqual(audio.upstream(9.2, strong), bytes(BLOCK))
        audio = LiveAudio(interrupt_rms=0.01)
        self.assertNotEqual(audio.upstream(11.0, quiet), bytes(BLOCK))

    def test_stopped_audio_drops_both_directions(self):
        audio = LiveAudio(interrupt_rms=0.01)
        pcm = np.full(4800, 1200, dtype='<i2').tobytes()
        audio.enqueue(pcm)
        audio.silence()
        audio.enqueue(pcm)
        audio.push_input(np.ones(BLOCK))
        out = np.ones((BLOCK, 2))
        audio.pull_output(out)
        self.assertEqual(len(audio.output), 10)
        self.assertFalse(audio.input)
        self.assertFalse(out.any())
        self.assertEqual(audio.mouth(), 0)

    def test_audio_buffer_limits_are_observable(self):
        audio = LiveAudio(interrupt_rms=0.01)
        audio.enqueue(bytes(960 * (audio.output.maxlen + 4)))
        self.assertEqual(audio.output_drops, 4)
        out = np.ones((BLOCK, 2))
        for _ in range(audio.output.maxlen + 3):
            audio.pull_output(out)
        self.assertEqual(audio.underruns, 1)


class FakeSocket:
    def __init__(self):
        self.sent = []
        self.queue = asyncio.Queue()
        self.ready = asyncio.Event()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def __aiter__(self):
        return self

    async def __anext__(self):
        return await self.recv()

    async def recv(self):
        return json.dumps(await self.queue.get())

    async def send(self, raw):
        e = json.loads(raw)
        self.sent.append(e['type'])
        if e['type'] == 'session.start':
            await self.queue.put({'type': 'session.started', 'session': e['session']})
        elif e['type'] == 'session.input_audio.append':
            self.ready.set()
        elif e['type'] == 'session.close':
            await self.queue.put({'type': 'session.closed', 'usage': {'duration': 1}})


class LiveSessionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.open_audio = Mock()
        self.s = LiveConversation(LiveAudio(interrupt_rms=0.01), lambda: 'fake', self.open_audio)
        self.ws = FakeSocket()
        self.enterContext(patch('websockets.connect', return_value=self.ws))

    def test_config(self):
        cfg = start_event()['session']
        self.assertEqual(cfg['model'], 'gpt-live-1.2')
        self.assertEqual(cfg['delegation']['responses']['model'], 'gpt-6.1-terra')
        self.assertEqual(cfg['delegation']['responses']['tools'], [{'type': 'web_search'}])
        self.assertEqual(cfg['audio']['output']['voice'], 'marin')
        self.assertEqual(cfg['audio']['format']['rate'], 24000)

    async def test_exit_closes_session_and_prevents_further_uploads(self):
        self.s.audio.input.append((time.monotonic(), np.zeros(BLOCK, dtype='<i2')))
        job = asyncio.create_task(self.s.run())
        await asyncio.wait_for(self.ws.ready.wait(), 1.0)
        self.s.stop()
        await asyncio.wait_for(job, 1.0)
        self.assertEqual(
            self.ws.sent,
            [
                'session.start',
                'session.instructions.append',
                'session.input_audio.append',
                'session.close',
            ],
        )
        self.assertFalse(self.s.mic_active)
        self.assertIsNotNone(self.s.final_usage)

    async def test_idle_timeout(self):
        with patch('zmala_terminal.experimental.astrid.session.IDLE_LIMIT', 0):
            await asyncio.wait_for(self.s.run(), 1)
        self.assertEqual(self.ws.sent[-1], 'session.close')
        self.assertEqual(self.s.events.get_nowait()[1], 'exit')

    async def test_headset_failure_releases_paid_session(self):
        self.open_audio.side_effect = OSError('no headset')
        with self.assertRaises(OSError):
            await asyncio.wait_for(self.s.run(), 1.0)
        self.assertEqual(self.ws.sent, ['session.start', 'session.close'])

    def test_separate_transcripts_and_spoken_audio(self):
        for kind, fragment, start in [
            ('input', 'Bon', 100),
            ('output', 'Oui', 200),
            ('input', 'jour', 300),
        ]:
            self.s.handle(
                {
                    'type': f'session.{kind}_transcript.delta',
                    'delta': fragment,
                    'start_ms': start,
                    'end_ms': start + 100,
                }
            )
        self.s.handle(
            {'type': 'session.output_audio.delta', 'delta': base64.b64encode(bytes(4800)).decode()}
        )
        self.assertEqual(self.s.input.text, 'Bonjour')
        self.assertEqual(self.s.output.text, 'Oui')
        self.assertEqual(len(self.s.audio.output), 5)
        self.s.handle(
            {
                'type': 'session.input_transcript.delta',
                'delta': 'Merci',
                'start_ms': 3100,
                'end_ms': 3400,
            }
        )
        self.assertEqual(self.s.input.text, 'Merci')

    async def test_exit_during_startup_closes_session_without_opening_audio(self):
        sent = asyncio.Event()
        original = self.ws.send

        async def pending_start(raw):
            if json.loads(raw)['type'] == 'session.start':
                sent.set()
                return
            await original(raw)

        self.ws.send = pending_start
        job = asyncio.create_task(self.s.run())
        await asyncio.wait_for(sent.wait(), 1)
        self.s.stop()
        self.s.stop()
        await asyncio.wait_for(job, 0.5)
        self.open_audio.assert_not_called()
        self.assertEqual(self.ws.sent, ['session.close'])
        self.assertIsNotNone(self.s.final_usage)

    async def test_no_api_session_after_early_exit(self):
        self.s.stop()
        await self.s.run()
        self.assertFalse(self.ws.sent)

    async def test_exit_during_blocked_audio_send(self):
        pending = asyncio.Event()
        original = self.ws.send

        async def slow_network(raw):
            if json.loads(raw)['type'] == 'session.input_audio.append':
                pending.set()
                await asyncio.Event().wait()
            await original(raw)

        self.ws.send = slow_network
        self.s.audio.input.append((time.monotonic(), np.ones(BLOCK, dtype='<i2')))
        job = asyncio.create_task(self.s.run())
        await asyncio.wait_for(pending.wait(), 1)
        self.s.stop()
        await asyncio.wait_for(job, 0.5)
        self.assertFalse(self.s.ready)
        self.assertEqual(self.ws.sent[-1], 'session.close')

    async def test_stale_mic_frames_are_discarded(self):
        block = np.ones(BLOCK, dtype='<i2')
        self.s.audio.input.extend([(time.monotonic() - 1, block), (time.monotonic(), block)])
        job = asyncio.create_task(self.s.run())
        await asyncio.wait_for(self.ws.ready.wait(), 1)
        self.s.stop()
        await asyncio.wait_for(job, 0.5)
        self.assertEqual(self.s.audio.overruns, 1)
        self.assertEqual(self.ws.sent.count('session.input_audio.append'), 1)

    async def test_retry_available_while_usage_receipt_is_pending(self):
        closing = asyncio.Event()
        original = self.ws.send

        async def delayed_close(raw):
            if json.loads(raw)['type'] == 'session.close':
                closing.set()
                return
            await original(raw)

        self.ws.send = delayed_close
        self.open_audio.side_effect = OSError('device removed')
        job = asyncio.create_task(self.s.run())
        await asyncio.wait_for(closing.wait(), 1)
        self.assertFalse(self.s.mic_active)
        self.assertEqual(self.s.events.get_nowait()[1], 'Session interrompue')
        self.s.stop()
        await self.ws.queue.put({'type': 'session.closed', 'usage': {'duration': 2}})
        with self.assertRaises(OSError):
            await asyncio.wait_for(job, 0.5)
        self.assertEqual(self.s.final_usage, {'duration': 2})
        self.assertTrue(self.s.events.empty())

    async def test_startup_model_mismatch_does_not_open_audio(self):
        self.ws.queue.put_nowait({'type': 'session.started', 'session': {'model': 'unexpected'}})
        with self.assertRaisesRegex(RuntimeError, 'Unexpected'):
            await self.s.run()
        self.open_audio.assert_not_called()
        self.assertEqual(self.ws.sent, ['session.start', 'session.close'])

    def test_bad_key_advice_does_not_expose_local_paths(self):
        self.s._report_failure(FileNotFoundError('personal file path'))
        _, _, caption = self.s.events.get_nowait()
        self.assertIn('Clé OpenAI', caption)
        self.assertNotIn('personal', caption)


class LiveResearchTests(unittest.TestCase):
    def setUp(self):
        self.session = LiveConversation(LiveAudio(interrupt_rms=0.01), lambda: 'fake', Mock())
        self.search = self.session.research
        self.send('created', response={'model': 'gpt-6.1-terra'})

    def send(self, kind, delegation='A', **fields):
        self.session.handle(
            {
                'type': 'response.event',
                'delegation_id': delegation,
                'event': {'type': 'response.' + kind, **fields},
            }
        )

    def test_ordinary_delegation_has_no_search_ui(self):
        self.assertTrue(self.session.backend_busy)
        self.assertFalse(self.search.searching)
        self.send('completed')
        self.assertFalse(self.search.note)
        self.assertFalse(self.search.sources)

    def test_annotated_search_with_two_tools(self):
        self.send('web_search_call.in_progress')
        self.assertTrue(self.search.searching)
        self.send('web_search_call.completed')
        self.send('output_item.added', item={'type': 'web_search_call'})
        a = {'type': 'url_citation', 'url': 'https://www.example.org/open'}
        b = {'type': 'url_citation', 'url': 'https://other.example/hours'}
        self.send('output_text.annotation.added', annotation=a)
        self.send('output_item.done', item={'type': 'message', 'content': [{'annotations': [a, b]}]})
        self.send('completed', response={'output': []})
        self.assertFalse(self.search.searching)
        self.assertEqual([s.domain for s in self.search.sources], ['example.org', 'other.example'])
        self.assertEqual(self.search.sources[0].url, a['url'])
        self.session.handle(
            {
                'type': 'session.input_transcript.delta',
                'start_ms': 1234,
                'end_ms': 1400,
                'delta': 'Merci',
            }
        )
        self.assertFalse(self.search.sources)

    def test_previous_search_cannot_finish_new_answer(self):
        self.send('web_search_call.searching')
        self.send('created', 'B', response={})
        self.send(
            'output_text.annotation.added',
            annotation={'type': 'url_citation', 'url': 'https://old.example'},
        )
        self.send('cancelled')
        self.assertTrue(self.search.busy)
        self.assertFalse(self.search.searching)
        self.assertFalse(self.search.sources)

    def test_interrupted_and_failed_searches(self):
        for termination in ('failed', 'cancelled', 'incomplete'):
            with self.subTest(termination=termination):
                self.send('created', response={})
                self.send('web_search_call.searching')
                self.send(
                    'output_text.annotation.added',
                    annotation={'type': 'url_citation', 'url': 'https://old.example'},
                )
                self.send(termination)
                self.assertFalse(self.search.searching)
                self.assertFalse(self.search.sources)
                self.assertEqual(bool(self.search.note), termination != 'cancelled')

    def test_search_without_usable_citations(self):
        self.send('web_search_call.in_progress')
        for url in (
            'file:///tmp/foo',
            'javascript:alert(1)',
            'https://host.example@evil.example',
            'https://[bad',
            'http://',
            'https://a.example/\n',
        ):
            self.send('output_text.annotation.added', annotation={'type': 'url_citation', 'url': url})
        self.send('completed')
        self.assertFalse(self.search.sources)
        self.assertIn('aucun lien', self.search.note)

    def test_interrupted_delegation_cannot_restart_after_the_next_one(self):
        self.session.handle({'type': 'session.delegation.created', 'delegation': {'id': 'B'}})
        self.send('created', 'A', response={'model': 'late'})
        self.send('web_search_call.searching', 'A')
        self.assertFalse(self.session.research_view.searching)
        self.assertEqual(self.search.delegation, 'B')
        self.send('web_search_call.searching', 'B')
        before = self.session.research_view
        self.session.handle({'type': 'session.delegation.cancelled', 'delegation_id': 'B'})
        self.assertTrue(before.searching)
        self.assertFalse(self.session.research_view.searching)
        self.assertFalse(self.session.backend_busy)

    def test_completed_message_after_failed_tool_is_not_a_successful_search(self):
        self.send('output_item.done', item={'type': 'web_search_call', 'status': 'failed'})
        self.send('completed')
        self.assertIn('impossible', self.session.research_view.note)
        self.assertFalse(self.session.research_view.sources)
