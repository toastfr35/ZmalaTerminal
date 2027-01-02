"""Shared assistant settings and UI states, independent of audio and model runtimes."""

from enum import Enum

DEFAULT_MODEL = 'gpt-6.1-terra'
OPENAI_MODELS = {
    'gpt-6.1-terra': 'none',
    'gpt-5.4-mini': 'none',
    'gpt-6-luna': 'none',
    'gpt-6.2-sol': 'low',
    'gpt-6.3-astra': 'low',
}


MIC_RATE = 48000
FRAME_MS = 32
FRAME_SAMPLES = MIC_RATE * FRAME_MS // 1000
PAUSES_MS = (900, 1200, 1500, 1800, 2100, 2400)
DEFAULT_PAUSE = 1500


LIP_FPS = 50
LIP_SAMPLES = MIC_RATE // LIP_FPS
MIC_FRESH_SECONDS = 0.4
DEVICE_TIMEOUT = 2.0


class Phase(Enum):
    STARTING = 'Connexion au casque…'
    LISTENING = 'Je vous écoute'
    RECORDING = 'Parole détectée'
    TRANSCRIBING = 'Transcription…'
    THINKING = 'Astrid réfléchit'
    SYNTHESIZING = 'Préparation de la réponse…'
    SPEAKING = 'Astrid parle'
    REPLAYING = 'Lecture'
    FAILED = 'Microphone indisponible'
    CLOSED = 'Fermé'
