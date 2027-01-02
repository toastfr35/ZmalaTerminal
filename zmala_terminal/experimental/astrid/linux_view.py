"""Opt-in Linux adapter. The ordinary terminal owns the remote and USB policy."""

from importlib import import_module
import json
import logging
from threading import Thread
import time
from urllib.parse import urlsplit

from zmala_terminal.experimental.astrid.replay import SilentReplay
from zmala_terminal.experimental.astrid.view import AssistantView


def preload_audio() -> None:
    """Import the live audio stack without constructing a session or opening ALSA."""
    started = time.monotonic()
    try:
        import_module('.session', __package__)
        import_module('.linux_audio', __package__)
    except Exception as exc:
        logging.warning('Astrid audio preload failed (%s), will retry on call', type(exc).__name__)
        return
    logging.info('Astrid audio libraries ready in %.2f s', time.monotonic() - started)


def read_settings(configuration, memory=None):
    """Fetch only for a live session, outside the configuration cache."""
    server = urlsplit(configuration.bootstrap['server_url'])
    if (configuration.cancelled or server.scheme != 'https' or not server.hostname
            or server.username is not None or server.query or server.fragment):
        raise PermissionError('Astrid requires an enrolled HTTPS server')
    reply = json.loads(configuration.request('/api/device/astrid'))
    key = reply.get('key') if isinstance(reply, dict) else None
    if configuration.cancelled or not isinstance(key, str) or not key.startswith('sk-'):
        raise PermissionError('Astrid is unavailable')
    profile = reply.get('profile') or {}
    if memory is not None:
        profile['notes'] = memory.load(reply.get('memory'))
    return key, profile


def read_key(configuration):
    return read_settings(configuration)[0]


def sync_assistant(app, config):
    enabled = config.get('astrid_configured') is True and config.get('astrid_enabled', True) is True
    if enabled == (app.assistant is not None):
        return
    if enabled:
        app.assistant = LinuxAssistant(app, 'live')
    else:
        app.assistant.close()
        app.assistant.canvas.destroy()
        app.assistant = None
    app.carousel_motion = None


class LinuxAssistant(AssistantView):
    def __init__(self, app, mode):
        if mode not in ('silent', 'live'):
            raise ValueError('Choose silent or live')
        super().__init__(app)
        self.live = mode == 'live'
        self.demo = not self.live
        if self.live:
            if app.configuration.cache.with_name('astrid-usage.json').is_file():
                from .usage import submit
                Thread(target=submit, args=(app.configuration,), name='astrid-usage', daemon=True).start()
            Thread(target=preload_audio, name='astrid-preload', daemon=True).start()

    def create_session(self):
        if self.demo:
            return SilentReplay(self.folder / 'demo.json')
        from zmala_terminal.experimental.astrid.session import LiveConversation
        from .linux_audio import NuroumAudio

        from .memory import Memory

        memory = Memory(self.app.configuration)
        audio = NuroumAudio(self.app.usb_power)
        session = LiveConversation(
            audio, lambda: read_settings(self.app.configuration, memory), audio.open,
            language=self.app.language,
        )
        session.memory = memory
        session.usage_config = self.app.configuration
        if self.app.television and self.app.television.tv.enabled:
            from .tv_tools import TVTools
            session.tv_tools = TVTools(self.app.television.tv, lambda: self.app.television.presets)
        return session
