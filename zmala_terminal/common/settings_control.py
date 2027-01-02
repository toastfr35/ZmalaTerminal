"""Local settings navigation and authenticated, acknowledged server updates."""
import threading
import time
from zmala_terminal.common.local_settings import MAINTENANCE_ACTIONS, SettingsDraft
from zmala_terminal.common.model import State
from zmala_terminal.common.system_settings import host_information, request_host_power


class SettingsControl:
    # @llr LLR-TERM-AUDIO-009
    def tick_ringtone(self, now):
        from zmala_terminal.common.ringtones import DEFAULT_SOUND, RingtoneCache
        configuration = getattr(self, 'configuration', None)
        cache = getattr(configuration, 'ringtones', None)
        cache = cache if isinstance(cache, RingtoneCache) else None
        power = self.usb_power
        config = self.model.config or {}
        draft = self.settings_draft
        percent = config.get('ringtone_volume', config.get('c20_speaker_volume', 50))
        if self.settings_open and draft.editing and draft.key == 'ringtone_volume':
            percent = draft.options[draft.index]
        selected = config.get('ringtone', 'nokia')
        file = cache.path(selected) if cache else DEFAULT_SOUND
        power.set_ringtone(file or DEFAULT_SOUND, percent)
        if self.engine and not power.enabled and self.model.state == State.HOME:
            # Development/host policy without USB switching keeps SDK ringing.
            import sys
            applied = '' if sys.platform == 'linux' else str(file or DEFAULT_SOUND)
            key = (id(self.engine), applied)
            if key != getattr(self, 'sdk_ringtone_file', None):
                self.engine.core_set_ring(self.engine.core, applied.encode() if applied else None)
                self.sdk_ringtone_file = key
        editing = (self.settings_open and draft.editing and draft.key in ('ringtone', 'ringtone_volume') and
                   not draft.busy and self.model.state == State.HOME and not self.setup_stage)
        feedback = getattr(self, 'action_sounds', None)
        if feedback:
            level = (draft.options[draft.index] if self.settings_open and draft.editing
                     and draft.key == 'action_sound_volume' else config.get('action_sound_volume',20))
            view = getattr(self, 'television', None)
            tv_playing = view and (view.tv.wanted or getattr(view, 'page', None) == 'listen')
            feedback.set_enabled(bool(level and not tv_playing and self.engine and not editing and not self.setup_stage
                and self.model.state in (State.HOME, State.CONFIRMING, State.CONFIRM_CALLBACK)
                and not (self.engine and self.engine.call)
                and not power.ringing and not power.ringtone_preview_status and not power.playback_active))
        token = (self.generation, draft.options[draft.index] if draft.key == 'ringtone' else selected, percent) if editing else None
        if token != getattr(self, 'ringtone_preview_token', None):
            power.stop_preview()
            self.ringtone_preview_token = token
            self.ringtone_preview_due = now
            self.ringtone_preview_started = False
        state = ''
        if token:
            identity = token[1]
            if cache:
                cache.ensure(identity)
            preview = cache.path(identity) if cache else DEFAULT_SOUND if identity == 'nokia' else None
            if preview is None:
                state = 'error' if cache and cache.failed(identity) else 'waiting'
            elif now >= self.ringtone_preview_due:
                if not self.ringtone_preview_started:
                    power.preview_tone(preview)
                    self.ringtone_preview_started = True
                state = power.ringtone_preview_status
        if state != getattr(self, 'ringtone_preview_state', ''):
            self.ringtone_preview_state = state
            self.render()

    def tick_settings_access(self, now):
        hold = self.settings_hold
        if hold.started is None:
            return
        if self.setup_stage or self.model.state != State.HOME or not self.model.config:
            self.cancel_settings_hold()
        elif hold.update(now):
            hold.clear()
            self.settings_open = True
            self.settings_draft = self.new_settings_draft()
            self.carousel_motion = None
            self.callback_alert = None
            self.render()
        elif hold.capturing:
            self.carousel_motion = None
            self.render()

    def new_settings_draft(self):
        draft = SettingsDraft()
        if getattr(self, 'managed_astrid', False) and 'astrid_configured' in (self.model.config or {}):
            if 'astrid_captions' in self.model.config:
                draft.fields_order = ('astrid_captions',) + draft.fields_order
            draft.fields_order = ('astrid_enabled',) + draft.fields_order
        if getattr(self, 'television', None):
            draft.fields_order = ('view_tv','scan_tv') + draft.fields_order
        return draft

    def cancel_settings_hold(self):
        visible = self.settings_hold.capturing
        self.settings_hold.clear()
        if visible:
            self.render()

    def keyrelease(self, button):
        self.keys_down.discard(button)
        hold = self.settings_hold
        if button == 'red' and hold.started is not None:
            short = time.monotonic()-hold.started < 2
            self.cancel_settings_hold()
            if short and not self.settings_open and not self.setup_stage and self.model.state == State.HOME:
                self._press_action('red')

    # @llr LLR-TERM-NAV-004
    def queue_keyrelease(self, button, event_time=None):
        # X11 keyboard auto-repeat emits a release/press pair. Defer release
        # until idle so its matching repeat can cancel it and preserve the hold.
        if button not in self.key_release_jobs:
            self.key_release_jobs[button] = (self.root.after_idle(lambda: self.finish_keyrelease(button)), event_time)

    def finish_keyrelease(self, button):
        self.key_release_jobs.pop(button, None)
        self.keyrelease(button)

    def input_focus_lost(self):
        self.keys_down.clear()
        self.cancel_settings_hold()
        # Focus changes can swallow a release. Close the page and invalidate any
        # delayed visibility result so it cannot resume volume on its own.
        self.pointer_serial = getattr(self, 'pointer_serial', 0) + 1
        volume = getattr(self, 'volume_control', None)
        if volume:
            volume.pointer(False)
            volume.dismiss()

    def press(self, button):
        """Logical actions also serve timeouts/revocations; modal UI must not swallow them."""
        if self.setup_stage == 'tv' and self.tv_setup_button(button):
            return
        self.last_button = time.monotonic()
        if button != 'red':
            self.cancel_settings_hold()
        if self.settings_open:
            self.settings_button(button)
        elif (button == 'red' and button in self.keys_down and not self.setup_stage
              and self.model.config and self.model.state == State.HOME):
            # Defer only an idle physical red press. In-call red still acts
            # immediately, and timer/programmatic cancellations never hold.
            self.settings_hold.start(self.last_button)
        else:
            self._press_action(button)

    # @llr LLR-TERM-SETUP-032, LLR-TERM-CONFIG-019
    def settings_button(self, button):
        draft = self.settings_draft
        if draft.updates:
            if button == 'red':
                draft.updates = None
            elif button == 'green':
                draft.updates.apply()
            self.render()
            return
        if draft.page == 'server_configuration':
            self.server_configuration_button(button)
            self.render()
            return
        if draft.busy:
            return  # An accepted operation may already be in progress.
        if draft.page:
            self.system_settings_button(draft, button)
            self.render()
            return
        if draft.confirm_exit:
            if button == 'green':
                draft.confirm_exit = False
                self.settings_open = False
                self.settings_hold.clear()
            elif button == 'red':
                draft.confirm_exit = False
        elif button in ('left', 'right'):
            draft.move(-1 if button == 'left' else 1)
        elif button == 'red':
            if draft.editing:
                draft.editing, draft.error = False, False
            else:
                draft.confirm_exit = True
        elif button == 'green':
            if draft.key == 'astrid_enabled' and not self.model.config.get('astrid_configured'):
                draft.editing = False
            elif draft.key in ('view_tv','scan_tv'):
                tv = self.television.tv
                if draft.key == 'scan_tv':
                    tv.apply({'action':'scan'})
                elif draft.editing:
                    tv.apply({'action':'enable','enabled':draft.options[draft.index]})
                    draft.editing = False
                else:
                    draft.open({'view_tv':tv.enabled})
            elif draft.key == 'tv_setup':
                draft.error = not self.begin_tv_setup(self.model.config)
            elif draft.key == 'updates':
                from zmala_terminal.common.update_menu import UpdateMenu
                draft.updates = UpdateMenu()
            elif draft.key == 'server_configuration':
                self.open_server_configuration()
            elif draft.key == 'information':
                draft.page = 'information'
                draft.information = None
                self.start_system_settings_work(draft, 'information', self.read_host_information)
            elif draft.key == 'maintenance':
                draft.page = 'maintenance'
                draft.maintenance_index = 0
                draft.maintenance_status = None
            elif draft.editing:
                self.save_local_setting()
            else:
                draft.open(self.model.config)
        self.render()

    # @llr LLR-TERM-CONFIG-019, LLR-TERM-SETUP-032
    def system_settings_button(self, draft, button):
        if draft.page == 'information':
            if button == 'red':
                draft.page = None
            return
        if draft.maintenance_status:
            if button == 'red':
                draft.maintenance_status = None
            return
        if draft.maintenance_confirm:
            if button == 'red':
                draft.maintenance_confirm = False
            elif button == 'green' and self.model.state == State.HOME:
                action = MAINTENANCE_ACTIONS[draft.maintenance_index]
                draft.maintenance_confirm = False
                if action == 'reset':
                    self.factory_reset()
                else:
                    draft.busy = True
                    self.start_system_settings_work(draft, 'power', lambda: self.perform_host_power(action))
            return
        if button in ('left', 'right'):
            direction = -1 if button == 'left' else 1
            draft.maintenance_index = (draft.maintenance_index + direction) % len(MAINTENANCE_ACTIONS)
        elif button == 'red':
            draft.page = None
        elif button == 'green':
            draft.maintenance_confirm = True

    def start_system_settings_work(self, draft, kind, action):
        generation = self.generation

        def worker():
            result = action()
            self.messages.put(('system-settings', (generation, draft, kind, result)))

        threading.Thread(target=worker, daemon=True).start()

    def open_server_configuration(self, first=False):
        from zmala_terminal.common.server_page import ServerPage
        draft = self.settings_draft
        self.settings_open = True
        draft.page = 'server_configuration'
        draft.server_page = ServerPage(self.enrollment.path.parent, first)
        draft.server_page.stage = 'loading'
        draft.server_page.read(self.configuration)

    def server_configuration_button(self, button):
        page = self.settings_draft.server_page
        if button == 'red':
            if page.confirm_call:
                page.confirm_call = False
                page.revision += 1
            elif self.setup_stage != 'activation':
                self.settings_draft.page = None
                self.settings_open = not page.first
            return
        if button in ('left', 'right'):
            page.select(1 if button == 'right' else -1)
        elif button == 'green' and page.actions:
            action = page.actions[page.index]
            if action in ('Try again', 'Retry connection'):
                self.begin_server_activation()
            elif action == 'Test with a phone':
                page.read(self.configuration, start=True)
            elif action == 'Continue to contacts':
                self.settings_draft.page = None
                self.settings_open = False
            elif page.confirm_call:
                page.remember('call', int(time.time()*1000))
                page.confirm_call = False
                page.index = 0
                page.revision += 1
            else:
                page.confirm_call = True
                page.index = 0
                page.revision += 1

    def read_host_information(self):
        return host_information()

    def perform_host_power(self, action):
        return request_host_power(action)

    def system_settings_result(self, generation, draft, kind, result):
        if generation != self.generation or self.closed or draft is not self.settings_draft:
            return
        if kind == 'information':
            draft.information = result
        else:
            draft.busy = False
            draft.maintenance_status = result
        if self.settings_open:
            self.render()

    def tick_settings_updates(self):
        draft = self.settings_draft
        if (getattr(draft, 'page', None) == 'server_configuration' and self.settings_open
                and not self.setup_busy and draft.server_page.poll(self.configuration)):
            self.render()
        client = getattr(self, 'update_client', None)
        if client and client.locked and (client.current or {}).get('phase') in ('updating', 'checking', 'rollback'):
            self.pending_update_menu = None
            return
        menu = self.settings_draft.updates or getattr(self, 'pending_update_menu', None)
        changed = bool(menu and menu.poll())
        pending_result = (menu and menu is getattr(self, 'pending_update_menu', None)
                          and menu.state in ('error', 'waiting'))
        if pending_result and (self.model.state != State.HOME or self.setup_stage or self.engine and self.engine.call):
            return  # Keep the call/setup visible; show the result when idle again.
        if changed or pending_result:
            if menu.state == 'queued':
                self.pending_update_menu = menu
                self.settings_draft.updates = None
                self.settings_open = False
                self.settings_hold.clear()
            elif menu.state in ('error', 'waiting') and menu is getattr(self, 'pending_update_menu', None):
                if menu.state == 'waiting':
                    menu.blockers = list(getattr(client, 'blockers', ()))
                self.pending_update_menu = None
                self.settings_draft.updates = menu
                self.settings_open = True
            self.render()

    def save_local_setting(self):
        draft = self.settings_draft
        changes = draft.change(self.model.config)
        if changes == draft.expected:
            draft.editing = False
            return
        if not self.configuration:
            draft.error = True
            return
        draft.busy, draft.error = True, False
        self.submit_settings_write(changes, dict(draft.expected), 'local-settings', draft)

    def submit_settings_write(self, changes, expected, message, owner):
        configuration, generation = self.configuration, self.generation

        def worker():
            config, success = None, False
            try:
                config = configuration.update_settings(changes, expected)
                success = True
            except Exception:
                # A timeout is ambiguous. Reconcile before offering a retry.
                try:
                    config = configuration.fetch()
                    success = all(config.get(key) == value for key, value in changes.items())
                except Exception:
                    pass
            self.messages.put((message, (generation, owner, success, config)))
        threading.Thread(target=worker, daemon=True).start()

    # @llr LLR-TERM-CONFIG-022
    def local_settings_result(self, generation, draft, success, config):
        if generation != self.generation or self.closed:
            return
        if config:
            self.apply_poll_config(config)
        draft.busy = False
        draft.error = not success
        if success:
            draft.editing = False
        elif config:
            # Older valid configurations can omit optional settings. Rebase
            # against the same defaults used when the editor was opened.
            draft.expected = draft.fields(config, draft.value(config, draft.key))
        self.render()
