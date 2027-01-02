"""Wire the portable conversation to this PC's headset and key file."""

from pathlib import Path

from zmala_terminal.experimental.astrid.session import (
    LiveConversation as Session,
    URL as URL,
    start_event as start_event,
)
from .headset import audio_thread
from .live_audio import LiveAudio


def read_key() -> str:
    return (Path.home() / 'openai-api-key.txt').read_text(encoding='utf-8-sig')


class LiveConversation(Session):
    def __init__(self, language='fr'):
        audio = LiveAudio()
        super().__init__(audio, read_key, audio.open, language=language)

    @audio_thread()
    def capture(self):
        super().capture()
