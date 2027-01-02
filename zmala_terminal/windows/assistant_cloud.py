"""French speech recognition and conversation over a session-scoped HTTPS connection."""

import asyncio
import datetime
import io
from pathlib import Path
import wave

import httpx

from zmala_terminal.experimental.astrid.settings import MIC_RATE, DEFAULT_MODEL, OPENAI_MODELS


def failure_message(error, provider):
    if isinstance(error, FileNotFoundError):
        return f'Clé {provider} introuvable.'
    if isinstance(error, httpx.HTTPStatusError):
        code = error.response.status_code
        if code in (401, 403):
            return f'Vérifiez la clé {provider}.'
        if code == 429:
            try:
                reason = error.response.json()['error']['code']
            except (KeyError, ValueError, TypeError):
                reason = None
            if reason in ('insufficient_quota', 'credit_balance_exhausted'):
                return f'Vérifiez vos crédits {provider}.'
            return f'{provider} est occupé. Réessayez dans un instant.'
        return f'{provider} indisponible ({code}).'
    if isinstance(error, (TimeoutError, httpx.TimeoutException)):
        return f'{provider} met trop de temps à répondre. Réessayez.'
    return f'{provider} indisponible. Vérifiez la connexion.'


class Cloud:
    def __init__(self, model=DEFAULT_MODEL):
        self.model = model
        if model in OPENAI_MODELS:
            self.provider = 'OpenAI'
            self.base_url = 'https://api.openai.com/v1/'
            self.key_file = 'openai-api-key.txt'
            self.transcription = {'model': 'gpt-transcribe', 'languages[]': 'fr'}
            self.chat_options = {
                'reasoning_effort': OPENAI_MODELS[model],
                'max_completion_tokens': 2048,
                'store': False,
            }
        elif model == 'mistral-5-flash':
            self.provider = 'Mistral'
            self.base_url = 'https://api.mistral.ai/v1/'
            self.key_file = 'mistral-api-key.txt'
            self.transcription = {'model': 'voxtral-small-transcribe-3-1', 'language': 'fr'}
            self.chat_options = {'reasoning_effort': 'low', 'max_tokens': 2048}
        else:
            raise ValueError('Unknown reply model')
        self.client = None

    async def close(self):
        if self.client is not None:
            await self.client.aclose()

    async def post(self, path, **fields):
        key = (Path.home() / self.key_file).read_text(encoding='utf-8-sig').strip()
        if not key:
            raise FileNotFoundError(f'Missing {self.provider} key')
        if self.client is None:
            self.client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(30, connect=5),
                limits=httpx.Limits(max_connections=2, keepalive_expiry=60),
            )
        async with asyncio.timeout(35):
            response = await self.client.post(path, headers={'Authorization': 'Bearer ' + key}, **fields)
            response.raise_for_status()
            return response.json()

    async def transcribe(self, pcm):
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as wav:
            wav.setparams((1, 2, MIC_RATE, 0, 'NONE', ''))
            wav.writeframes(pcm)
        data = await self.post(
            'audio/transcriptions',
            files={'file': ('voix.wav', buf.getvalue(), 'audio/wav')},
            data=self.transcription,
        )
        return data['text'].strip()

    async def answer(self, messages):
        prompt = (
            'Tu es Astrid, assistante de Zmala. Réponds en français, brièvement, '
            'sans didascalies ni emoji. Date locale ISO : ' + datetime.date.today().isoformat()
        )
        data = await self.post(
            'chat/completions',
            json={
                'model': self.model,
                'messages': [{'role': 'system', 'content': prompt}, *messages],
                **self.chat_options,
            },
        )
        content = data['choices'][0]['message']['content']
        if not isinstance(content, str):
            content = ' '.join(p['text'] for p in content or [] if p.get('type') == 'text')
        if not content.strip():
            raise ValueError('No spoken reply')
        return content.strip()
