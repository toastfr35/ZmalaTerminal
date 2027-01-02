"""Launch the opt-in Windows demo with python -m zmala_terminal.windows.radio_preview."""

import sys
from tempfile import TemporaryDirectory

import sounddevice as sd
from zmala_terminal.common.main import Terminal
from zmala_terminal.common.model import State
from zmala_terminal.common.provisioning import Enrollment
from zmala_terminal.common.ui.radio import RadioHub
from .radio import STATIONS


class DemoHub(RadioHub):
    def __init__(self, app):
        super().__init__(app)
        self.radio.output = sd.OutputStream
        self.tv.state["enabled"] = True
        self.tv.pending_scan = False
        self.tv.tick = lambda config, available: None
        self.presets = STATIONS

    def configured_stations(self):
        return STATIONS

    def configured(self):
        return True

    def send_power(self, action):
        # Simulate the standby page without sending HDMI commands from Windows.
        pass


class RadioTerminal(Terminal):
    def restore_enrollment(self, bootstrap, unconfigured):
        self.sandbox = TemporaryDirectory(prefix="zmala-radio-")
        self.enrollment = Enrollment(self.sandbox.name)
        self.setup_stage = None
        self.language = "fr"

    def draw_connectivity(self, registered):
        # The stand-alone preview has no Zmala server connection to report.
        super().draw_connectivity(registered)
        self.connectivity.delete("connection-label")
        self.connectivity.delete("network-status")

    def start_services(self):
        self.root.title("Zmala  ·  Radio")
        self.root.geometry("1200x700")
        self.television = DemoHub(self)
        self.television.card = self.television.index = 1
        self.root.bind_all("<Up>", lambda event: self.change_row())
        self.root.bind_all("<Down>", lambda event: self.change_row())
        self.root.bind_all("<space>", lambda event: self.pointer_button(True))
        self.root.bind_all(
            "<KeyRelease-space>", lambda event: self.pointer_button(False)
        )
        super().start_services()

    def change_row(self):
        if (
            self.television.page == "radio"
            and self.model.state == State.HOME
            and not self.settings_open
        ):
            self.television.index = (self.television.index + 6) % len(STATIONS)
            self.television.tick(force=True)

    def close(self):
        super().close()
        self.sandbox.cleanup()


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("Windows preview only")
    app = RadioTerminal(profile="native-kei")
    app.assistant.live = True
    app.run()
