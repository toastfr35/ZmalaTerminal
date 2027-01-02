"""Wi-Fi/server QR enrollment and reset. Generation IDs discard work from a prior enrollment."""
import logging
import math
import threading
import time
from zmala_terminal.common.model import State, TerminalModel
from zmala_terminal.common.provisioning import parse_wifi, parse_server
from zmala_terminal.common.wifi import connect_wifi, forget_wifi
from zmala_terminal.common.server_activation import STOP_HELPER, activate_server, activation_available, stop_local_server
from zmala_terminal.common.server_page import ServerPage, service_running
from zmala_terminal.common.setup_feedback import MESSAGES, WifiSetupError


class ProvisioningFlow:
    def stop_scanner(self):
        if self.scanner:
            self.scanner.close()
            self.scanner = None

    def iterate_scanner(self):
        if not self.scanner:
            return
        try:
            self.scanner.iterate(scanning=self.setup_stage != 'wifi_ready')
        except Exception:
            logging.exception('Camera QR worker failed; keeping the setup screen open')
            self.stop_scanner()
            self.setup_error_until = time.monotonic() + 5
            self.setup_feedback = 'camera_failed'
            self.render()

    def cleanup_pending(self):
        state = self.enrollment.value or {}
        return state.get('server_cleanup') or state.get('wifi_cleanup')

    def update_setup_display(self, now):
        if self.setup_stage == 'wifi' and self.cleanup_pending() and now > self.setup_error_until:
            self.start_wifi_cleanup()
            return
        if self.needs_c20() or self.needs_pairing():
            return
        if self.setup_stage == 'wifi_ready':
            if now >= self.setup_continue_at:
                self.setup_stage = 'server'
                self.setup_continue_at = None
                self.setup_confirmation_seconds = None
                self.last_qr = ('', 0)
                self.render()
            elif max(0, math.ceil(self.setup_continue_at - now)) != self.setup_confirmation_seconds:
                self.draw_wifi_confirmation()
        if self.setup_stage in ('wifi', 'server') and not self.scanner and not self.setup_busy and now > self.setup_error_until:
            self.start_scanner()

    # @llr LLR-TERM-SETUP-027
    def start_scanner(self):
        if self.closed or self.setup_stage not in ('wifi', 'server') or self.scanner or self.needs_c20() or self.needs_pairing():
            return
        if self.cleanup_pending():
            self.start_wifi_cleanup()
            return
        ready = getattr(self, 'usb_media_ready', None)
        # @llr LLR-TERM-POWER-016
        if ready and not ready():
            return
        self.render()
        self.root.update_idletasks()
        try:
            self.scanner = self.make_scanner()
        except Exception:
            self.setup_error_until = time.monotonic() + 5
            logging.exception('Camera QR scanner could not start')
            self.setup_feedback = 'camera_failed'
            self.render()

    # @llr LLR-TERM-SETUP-033, LLR-TERM-SETUP-034
    def factory_reset(self):
        """Invalidate workers first, then erase enrollment and start setup with a fresh model."""
        if self.model.state != State.HOME:
            return
        pairing = getattr(self, 'pairing_status', None)
        if pairing and getattr(pairing, 'reset', None):
            pairing.reset()
        self.generation += 1
        self.setup_cancelled.set()
        self.setup_cancelled = threading.Event()
        if self.maintenance:
            self.maintenance.stop()
            self.maintenance = None
        if self.configuration:
            self.configuration.deactivate(erase=True)
        if getattr(self, 'managed_astrid', False):
            from zmala_terminal.experimental.astrid.linux_view import sync_assistant
            sync_assistant(self, {})
        self.configuration = None
        if self.engine:
            self.engine.close()
            self.engine = None
        self.stop_scanner()
        wifi = (self.enrollment.value or {}).get('wifi', {})
        self.enrollment.reset(wifi, language=self.language, reset_server=STOP_HELPER.is_file())
        if getattr(self,'television',None):
            self.television.tv.reset()
            self.television.go('home')
        self.remote_test.reset()
        self.tv_setup_checked = False
        self.tv_check_restore = False
        self.tv_control.power_enabled = self.tv_control.source_enabled = False
        if self.tv_check:
            self.tv_check.close()
            self.tv_check = None
        (self.enrollment.path.parent / 'tv-check.json').unlink(missing_ok=True)
        (self.enrollment.path.parent / 'tv-profile.json').unlink(missing_ok=True)
        self.tv_profile_saved = 'samsung'
        self.tv_profile_page = None
        self.tv_control.select_driver('samsung')
        self.setup_feedback = False
        self.missed_calls_store.clear()
        self.model = TerminalModel()
        self.pending_config = None
        self.engine_retry_at = 0
        self.callbacks.reset()
        self.callback_alert = None
        self.current_settings = {}
        self.server_seen = 0
        self.last_registration = False
        self.settings_hold.clear()
        self.settings_open = False
        self.setup_stage = 'wifi'
        self.setup_continue_at = None
        self.setup_confirmation_seconds = None
        self.worker_busy = False
        self.setup_busy = False
        self.render()
        if self.cleanup_pending():
            self.start_wifi_cleanup()
        else:
            self.start_scanner()

    # @llr LLR-TERM-SETUP-035
    def start_wifi_cleanup(self):
        state = self.enrollment.value or {}
        wifi = state.get('wifi_cleanup')
        server = state.get('server_cleanup')
        if (wifi or server) and not self.setup_busy:
            self.setup_busy = True
            generation = self.generation
            def forget_worker():
                try:
                    if server:
                        stop_local_server(reset=True)
                    if wifi:
                        forget_wifi(wifi, self.profile)
                    self.messages.put(('setup', (generation, 'forgot', None)))
                except Exception:
                    logging.exception('Factory reset cleanup failed')
                    self.messages.put(('setup', (generation, 'error', None)))
            threading.Thread(target=forget_worker, daemon=True).start()

    # @llr LLR-TERM-SETUP-028
    def qr_found(self, value):
        if self.needs_pairing():
            return
        if self.setup_stage not in ('wifi', 'server') or self.setup_busy or self.cleanup_pending():
            return
        now = time.monotonic()
        if value == self.last_qr[0] and now - self.last_qr[1] < 3:
            return
        self.last_qr = value, now
        try:
            activating = self.setup_stage == 'server' and activation_available(value)
            decoded = None if activating else parse_wifi(value) if self.setup_stage == 'wifi' else parse_server(value)
        except (ValueError, TypeError, KeyError):
            self.setup_error_until = now + 2
            logging.warning('QR code is not valid for the current setup step')
            self.setup_feedback = 'invalid_wifi_qr' if self.setup_stage == 'wifi' else 'invalid_server_qr'
            self.render()
            return
        stage, generation, cancelled = self.setup_stage, self.generation, self.setup_cancelled
        if activating:
            self.begin_server_activation()
            return
        self.setup_busy = True
        self.setup_error_until = 0
        self.setup_feedback = 'connecting' if stage == 'wifi' else 'server_connecting'
        self.render()
        def setup_worker():
            try:
                if stage == 'wifi':
                    result = connect_wifi(decoded, self.profile, self.wifi_mode, cancelled)
                else:
                    candidate = self.make_configuration(decoded)
                    result = (candidate, candidate.fetch(persist=False))
                    if not cancelled.is_set():
                        stop_local_server()
                self.messages.put(('setup', (generation, stage, result)))
            except Exception as error:
                # Do not log QR contents, network passwords or device tokens.
                logging.warning('Terminal %s setup failed (%s)', stage, type(error).__name__)
                reason = error.reason if isinstance(error, WifiSetupError) else 'connection_failed'
                self.messages.put(('setup', (generation, 'error', 'server' if stage == 'server' else reason)))
        threading.Thread(target=setup_worker, daemon=True).start()

    def begin_server_activation(self):
        if self.setup_busy:
            return
        self.stop_scanner()
        self.setup_stage = 'activation'
        self.setup_busy = True
        self.settings_open = True
        draft = self.settings_draft
        draft.page = 'server_configuration'
        draft.server_page = ServerPage(self.enrollment.path.parent, first=True)
        generation = self.generation
        self.render()

        def worker():
            try:
                candidate = self.make_configuration(activate_server())
                result = candidate, candidate.fetch(persist=False)
                self.messages.put(('setup', (generation, 'activated', result)))
            except Exception:
                stage = 'disconnected' if service_running() else 'stopped'
                self.messages.put(('setup', (generation, 'activation_failed', stage)))
        threading.Thread(target=worker, daemon=True).start()

    def setup_result(self, generation, kind, result):
        """Commit enrollment only on the UI thread and only for the still-current setup generation."""
        if generation != self.generation or self.closed:
            return
        self.setup_busy = False
        self.setup_feedback = kind == 'error'
        if kind == 'forgot':
            self.enrollment.cleanup_done()
        elif kind == 'wifi':
            self.enrollment.set_wifi(result)
            # Keep the camera warm while the confirmation screen hides its preview.
            self.setup_stage = 'wifi_ready'
            # @llr LLR-TERM-SETUP-029
            self.setup_continue_at = time.monotonic() + 5
            self.setup_confirmation_seconds = None
            self.last_qr = ('', 0)
        elif kind == 'activation_failed':
            self.settings_draft.server_page.stage = result
            self.settings_draft.server_page.revision += 1
        elif kind in ('server', 'activated'):
            candidate, config = result
            candidate.persist(config)
            self.enrollment.set_server(candidate.bootstrap)
            self.stop_scanner()
            self.configuration = candidate
            self.setup_stage = None
            self.server_seen = time.monotonic()
            self.last_poll = 0
            self.apply_config(config)
            self.maintenance = self.make_maintenance(candidate)
            if kind == 'activated':
                from zmala_terminal.common.local_settings import SettingsDraft
                self.settings_draft = SettingsDraft(server_active=True)
                self.open_server_configuration(first=True)
        elif kind == 'error':
            self.setup_error_until = time.monotonic() + 3
            if result == 'server':
                self.setup_feedback = 'server_unavailable'
            elif self.setup_stage == 'wifi':
                self.setup_feedback = result if result in MESSAGES else 'connection_failed'
        self.render()
        if kind == 'forgot':
            self.start_scanner()
