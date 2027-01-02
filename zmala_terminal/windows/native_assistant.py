"""Windows Presenter+, headset and diagnostic bindings for the shared native view."""

from contextlib import suppress
import time
import hid
from zmala_terminal.experimental.astrid.view import AssistantView
from .audio_check import AudioCheck


class NativeAssistant(AssistantView):
    def __init__(self, app):
        super().__init__(app)
        self.enter_hint = '   ·   Entrée'
        self.device = None
        self.held_buttons = set()
        self.retry = 0

    def create_session(self):
        if self.demo:
            from .assistant_demo import Demonstration

            return Demonstration()
        if self.comparison:
            from .assistant_comparison import Comparison

            return Comparison()
        if self.live:
            from .assistant_live import LiveConversation

            return LiveConversation(language=self.app.language)
        from .assistant_voice import Conversation

        return Conversation(self.diagnostic, self.pause_ms, self.recognition, self.reply_model)

    def diagnostic_view(self, w, h):
        return AudioCheck(self, w, h)

    def poll_remote(self):
        try:
            self.controller()
        except OSError:
            self.disconnect_remote()

    def close(self):
        super().close()
        self.disconnect_remote()

    def disconnect_remote(self):
        # A missed release must not leave a held key or trigger a short red action.
        if 'red' in self.held_buttons:
            self.app.cancel_settings_hold()
        self.app.keys_down.difference_update(self.held_buttons)
        self.held_buttons.clear()
        if self.device:
            with suppress(OSError):
                self.device.close()
            self.device = None
        self.app.presenter_input.connected = False
        self.retry = time.monotonic() + 2

    def controller(self):
        now = time.monotonic()
        if not self.device and now >= self.retry:
            self.retry = now + 2
            for d in hid.enumerate(0x045E, 0x0851):
                if (d['usage_page'], d['usage']) == (0xFF00, 0xFF37):
                    self.device = hid.device()
                    self.device.open_path(d['path'])
                    self.device.set_nonblocking(1)
                    break
            self.app.presenter_input.connected = self.device is not None
        if self.device:
            for _ in range(16):
                packet = self.device.read(8)
                if not packet:
                    break
                if len(packet) == 8 and packet[0] == 4 and packet[1] in (0x3E, 0x3F):
                    button = 'green' if packet[1] == 0x3F else 'red'
                    if packet[2] == 1:
                        self.held_buttons.add(button)
                        self.app.keypress(button)
                    elif packet[2] == 0:
                        self.held_buttons.discard(button)
                        self.app.keyrelease(button)
