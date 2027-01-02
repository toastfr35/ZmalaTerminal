"""Check French audio and chat requests against a local in-memory transport."""

import asyncio
from email.parser import BytesParser
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import wave

import httpx

from zmala_terminal.windows.assistant_cloud import Cloud, failure_message


class CloudTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(Path, 'read_text', return_value='test-key'))
        self.api = Cloud()
        self.addAsyncCleanup(self.api.close)

    def transport(self, handler):
        self.api.client = httpx.AsyncClient(
            base_url='https://test.invalid/', transport=httpx.MockTransport(handler)
        )

    async def test_raw_french_transcription(self):
        pcm = bytes(range(256)) * 14

        def receive(request):
            self.assertEqual(request.url.path, '/audio/transcriptions')
            content_type = request.headers['content-type'].encode()
            body = BytesParser().parsebytes(
                b'Content-Type: ' + content_type + b'\r\n\r\n' + request.content
            )
            fields = {
                part.get_param('name', header='content-disposition'): part.get_payload(decode=True)
                for part in body.get_payload()
            }
            self.assertEqual(fields['languages[]'], b'fr')
            self.assertNotIn('language', fields)
            self.assertEqual(fields['model'], b'gpt-transcribe')
            with wave.open(io.BytesIO(fields['file'])) as wav:
                self.assertEqual(
                    (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 48000)
                )
                self.assertEqual(wav.readframes(wav.getnframes()), pcm)
            return httpx.Response(200, json={'text': ' Bonjour ! '})

        self.transport(receive)
        self.assertEqual(await self.api.transcribe(pcm), 'Bonjour !')

    async def test_chat_uses_only_spoken_text(self):
        def receive(request):
            body = json.loads(request.content)
            self.assertEqual(body['model'], 'gpt-6.1-terra')
            self.assertIs(body['store'], False)
            self.assertEqual(body['reasoning_effort'], 'none')
            self.assertNotIn('max_tokens', body)
            messages = body['messages']
            self.assertEqual(messages[-1], {'role': 'user', 'content': 'Bonjour'})
            content = [{'type': 'other', 'text': 'ignore'}, {'type': 'text', 'text': 'Salut !'}]
            return httpx.Response(200, json={'choices': [{'message': {'content': content}}]})

        self.transport(receive)
        self.assertEqual(await self.api.answer([{'role': 'user', 'content': 'Bonjour'}]), 'Salut !')

    async def test_cancel_during_upload_keeps_client_usable(self):
        started = asyncio.Event()
        interrupted = asyncio.Event()

        async def receive(request):
            if started.is_set():
                return httpx.Response(200, json={'text': 'suite'})
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                interrupted.set()

        self.transport(receive)
        job = asyncio.create_task(self.api.transcribe(b'first'))
        await asyncio.wait_for(started.wait(), 2)
        job.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await job
        self.assertTrue(interrupted.is_set())
        self.assertEqual(await self.api.transcribe(b'next'), 'suite')

    async def test_auth_error_hides_response_details(self):
        self.transport(lambda _: httpx.Response(401, text='private details'))
        with self.assertRaises(httpx.HTTPStatusError) as exc:
            await self.api.transcribe(b'')
        self.assertEqual(failure_message(exc.exception, self.api.provider), 'Vérifiez la clé OpenAI.')

    async def test_credit_error_is_distinct_from_rate_limiting(self):
        self.transport(
            lambda _: httpx.Response(429, json={'error': {'code': 'credit_balance_exhausted'}})
        )
        with self.assertRaises(httpx.HTTPStatusError) as exc:
            await self.api.transcribe(b'')
        self.assertEqual(
            failure_message(exc.exception, self.api.provider), 'Vérifiez vos crédits OpenAI.'
        )

    async def test_provider_and_key_stay_paired(self):
        self.assertEqual(self.api.base_url, 'https://api.openai.com/v1/')
        self.assertEqual(self.api.key_file, 'openai-api-key.txt')
        legacy = Cloud('mistral-5-flash')
        self.assertEqual(legacy.base_url, 'https://api.mistral.ai/v1/')
        self.assertEqual(legacy.key_file, 'mistral-api-key.txt')
        self.assertEqual(
            legacy.transcription, {'model': 'voxtral-small-transcribe-3-1', 'language': 'fr'}
        )
        self.assertEqual(legacy.chat_options, {'reasoning_effort': 'low', 'max_tokens': 2048})
        with self.assertRaises(ValueError):
            Cloud('typo')
