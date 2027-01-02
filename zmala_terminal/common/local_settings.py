"""Settings drafts and the deliberate red-button hold; no native I/O."""
from zmala_terminal.common.localization import LANGUAGES
from zmala_terminal.common.usb_policy import USB_POWER_MODES, USB_IDLE_DELAYS, TV_IDLE_SECONDS

SETTINGS_PAGES = ('tv_setup', 'maintenance', 'updates', 'information')
FIELDS = ('language', 'auto_answer', 'auto_framing', 'ringtone', 'ringtone_volume',
          'action_sound_volume', 'carousel_portraits', 'tv_idle_seconds', 'usb_power', 'usb_idle_seconds', *SETTINGS_PAGES)
MAINTENANCE_ACTIONS = ('shutdown', 'reboot', 'reset')
TV_IDLE_DELAYS = (30, 60, 120, 300, 600, 1200, 1800, 0)
ANSWER_DELAYS = (0, 10, 30, 60, 120, 300, 600)


# @llr LLR-TERM-CONFIG-018
class SettingsHold:
    HOLD_SECONDS = 7
    PROGRESS_AFTER_SECONDS = 2

    def __init__(self):
        self.clear()

    def clear(self):
        self.started = None
        self.progress = 0.0

    @property
    def capturing(self):
        return self.started is not None and self.progress >= self.PROGRESS_AFTER_SECONDS/self.HOLD_SECONDS

    def start(self, now):
        if self.started is None:
            self.started = now

    def update(self, now):
        if self.started is not None:
            self.progress = min(1.0, max(0.0, (now-self.started)/self.HOLD_SECONDS))
            return self.progress >= 1
        return False


class SettingsDraft:
    def __init__(self, server_active=None):
        from zmala_terminal.common.server_activation import ACTIVE
        if server_active is None:
            server_active = ACTIVE.is_file()
        maintenance = FIELDS.index('maintenance')
        self.fields_order = (FIELDS[:maintenance] + ('server_configuration',) + FIELDS[maintenance:]
                             if server_active else FIELDS)
        self.server_page = None
        self.row = 0
        self.editing = False
        self.confirm_exit = False
        self.busy = False
        self.error = False
        self.options = []
        self.index = 0
        self.expected = {}
        self.updates = None
        self.page = None
        self.information = None
        self.maintenance_index = 0
        self.maintenance_confirm = False
        self.maintenance_status = None

    @property
    def key(self):
        return self.fields_order[self.row]

    @staticmethod
    def value(config, key):
        if key == 'astrid_captions':
            return config.get(key) is True
        if key == 'astrid_enabled':
            return config.get('astrid_configured') is True and config.get(key, True) is True
        if key == 'ringtone_volume':
            return config.get(key, config.get('c20_speaker_volume', 50))
        if key == 'auto_answer':
            return config.get('auto_answer_seconds', 10) if config.get(key) else 0
        return config.get(key, {'language': 'en', 'auto_framing': False,
                               'action_sound_volume': 20, 'ringtone': 'nokia', 'carousel_portraits': 3,
                               'usb_idle_seconds': TV_IDLE_SECONDS, 'tv_idle_seconds': 1800, 'usb_power': 'always_on'}.get(key))

    # @llr LLR-TERM-CONFIG-021, LLR-TERM-AUDIO-009
    def open(self, config):
        if self.key in SETTINGS_PAGES:
            raise ValueError('Actions use their own pages')
        self.editing, self.error = True, False
        key, value = self.key, self.value(config, self.key)
        self.options = (list(LANGUAGES) if key == 'language'
                        else [item['id'] for item in config.get('ringtones', [{'id': 'nokia'}])] if key == 'ringtone'
                        else list(ANSWER_DELAYS) if key == 'auto_answer'
                        else list(TV_IDLE_DELAYS) if key == 'tv_idle_seconds'
                        else list(USB_IDLE_DELAYS) if key == 'usb_idle_seconds'
                        else list(USB_POWER_MODES) if key == 'usb_power'
                        else [False, True] if key in ('auto_framing','view_tv','astrid_enabled','astrid_captions')
                        else list(range(0, 101, 5)) if key in ('ringtone_volume', 'action_sound_volume') else [3, 5])
        self.index = self.options.index(value) if value in self.options else 0
        if key in ('ringtone_volume', 'action_sound_volume') and value not in self.options:
            self.index = min(range(len(self.options)), key=lambda i: abs(self.options[i]-value))
        if key == 'auto_answer' and value and value not in self.options:
            # Existing administrator values such as 5 or 90 seconds should
            # select the next supported delay, never silently select Never.
            self.index = next(i for i, option in enumerate(self.options) if option >= value)
        self.expected = self.fields(config, value)

    def fields(self, config, value):
        if self.key == 'auto_answer':
            return {'auto_answer': bool(value),
                    'auto_answer_seconds': value or config.get('auto_answer_seconds', 10)}
        return {self.key: value}

    # @llr LLR-TERM-CONFIG-019, LLR-TERM-AUDIO-009
    def move(self, direction):
        if self.editing:
            self.index = ((self.index+direction) % len(self.options) if self.key in ('ringtone', 'language', 'usb_power')
                          else max(0, min(len(self.options)-1, self.index+direction)))
        else:
            self.row = (self.row+direction) % len(self.fields_order)
        self.error = False

    def change(self, config):
        return self.fields(config, self.options[self.index])
