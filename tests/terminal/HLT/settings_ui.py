# @test T-HLT-012
# @requirements HLR-TERM-CONFIG-016, HLR-TERM-AUDIO-001
# @environment display
# @plan Render settings on the real Tk UI and drive selection/draft transitions; assert five visible setting cards and focused editors show remote controls and cancellation preserves configuration.
# At both sizes, render French short values with the installed Pango fonts and assert their final images retain the full text without ellipsis and stay inside their cards.
# Render the exit confirmation in every supported language at both sizes; verify bounded question/buttons, red returns to the same selection and green exits without modifying configuration.
# Verify packaged flags match every language draft and cancel restores the saved flag; verify numerical endpoints, two-card portrait/framing previews, five-card language/ringtone carousels and the persistent corner logo.
# Verify the Settings footer shows the terminal ID and running app version on a black background at both supported sizes.
# Verify the corner logo blends into the black background.
# Open Information and Maintenance at both sizes. Check all six values, the portrait placeholder and three action cards. Verify power confirmation, cancellation and the success result with a simulated host action.
# Open ringtone volume at 50%, navigate right/left to 55%/50% and cancel; the saved value stays unchanged.
# Render the ringtone editor and exercise its immediate preview request through substituted playback; verify left/right wrap selects the last/first visible choice without saving, and cancel and incoming-call interruption stop it without changing the selected ringtone.
# @pass All named assertion cases must pass; skips and visual/hardware checks are recorded separately.

"""Real Tk settings navigation/layout without SIP, camera or enrollment side effects."""
from pathlib import Path
import json
import sys
import time
from unittest.mock import patch, Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from zmala_terminal.common import main as main
from zmala_terminal.common.local_settings import FIELDS, SETTINGS_PAGES
from zmala_terminal.common.model import State
from zmala_terminal.common.localization import LANGUAGES, font_family
from zmala_terminal.common.settings_artwork import LANGUAGE_FLAGS, artwork_path
from tests.terminal.LLT.test_terminal import config

class Preview(main.Terminal):
    def restore_enrollment(self, bootstrap, unconfigured):
        self.setup_stage = None
    def bind_inputs(self):
        pass
    def start_services(self):
        pass
    def action(self, action):
        if action:
            self.actions.append(action)

app = Preview(profile='settings-ui-test')
app.actions = []
app.model.configure(config() | {'language': 'fr', 'auto_answer': False, 'auto_answer_seconds': 30,
                               'device_id': 'ZM-TEST-123456', 'ringtone_volume': 80})
app.server_seen = time.monotonic()
try:
    app.keys_down.add('red')
    with patch('zmala_terminal.common.settings_control.time.monotonic', return_value=100):
        app.press('red')
    app.tick_settings_access(101.99)
    assert not app.settings_hold.capturing
    app.tick_settings_access(102)
    app.root.update()
    assert app.settings_canvas.find_withtag('settings-progress')
    app.tick_settings_access(107)
    app.keyrelease('red')
    assert app.settings_open and not app.actions, app.actions
    for size in ('900x620', '1280x720'):
        print(f'Settings layout: {size}, {len(LANGUAGES)} languages', flush=True)
        app.root.geometry(size)
        app.root.update()
        app.language = 'fr'
        app.font_family = font_family('fr', app.available_fonts)
        rendered = {}
        original_photo = app.text_renderer.photo
        def record_photo(text, *args, **kwargs):
            photo = original_photo(text, *args, **kwargs)
            if photo is not None:
                rendered[str(photo)] = text
            return photo
        with patch.object(app.text_renderer, 'photo', side_effect=record_photo):
            app.settings_signature = None
            app.render(); app.root.update()
            c = app.settings_canvas
            footer, = c.find_withtag('settings-serial')
            version = json.loads((Path(__file__).resolve().parents[3]/'VERSION.json').read_text())['version']
            assert rendered[c.itemcget(footer, 'image')] == f'ID : ZM-TEST-123456  ·  v{version}'
            assert c.cget('bg') == '#000000'
            assert c.tk.call(str(app.corner_logo), 'get', 0, 0) == (0, 0, 0)
            assert c.bbox('settings-hint')[3] < c.bbox(footer)[1] < c.bbox(footer)[3] <= c.winfo_height()
            for key in ('language', 'ringtone_volume', 'ringtone', 'carousel_portraits'):
                app.settings_draft.row = FIELDS.index(key)
                app.settings_signature = None
                app.render(); app.root.update()
                item = next(i for i in app.settings_canvas.find_withtag('settings-value')
                            if key in app.settings_canvas.gettags(i))
                image = app.settings_canvas.itemcget(item, 'image')
                expected = app.settings_value(key, app.settings_draft.value(app.model.config, key))
                assert rendered[image] == expected, (size, key, rendered[image], expected)
                row = app.settings_canvas.bbox('settings-card-'+key)
                value = app.settings_canvas.bbox(item)
                assert value[1] >= row[1] and value[3] <= row[3], (size, key, row, value)
        for language in LANGUAGES:
            app.language = language
            app.font_family = font_family(language, app.available_fonts)
            for row,key in enumerate(FIELDS):
                app.settings_draft.row = row
                for editing in ((False,) if key in SETTINGS_PAGES else (False,True)):
                    if editing:
                        app.settings_draft.open(app.model.config)
                    else:
                        app.settings_draft.editing = False
                    app.render(); app.root.update()
                    c = app.settings_canvas
                    bounds = c.bbox('all')
                    assert c.winfo_ismapped()
                    assert bounds[0] >= 0 and bounds[2] <= c.winfo_width(), (language,key,bounds)
                    assert bounds[1] >= 0 and bounds[3] <= c.winfo_height(), (language,key,bounds)
                    assert len(c.find_withtag('settings-hint')) == 3
                    assert len(c.find_withtag('zmala-logo')) == 1
                    assert c.bbox('zmala-logo')[2] < c.bbox('settings-title')[0]
                    if editing:
                        assert c.find_withtag('settings-editor')
                        if key == 'usb_idle_seconds':
                            assert len(c.find_withtag('settings-timer-option')) == 7  # Six choices and focus outline.
                            assert c.find_withtag('settings-draft-value')
                        assert not c.find_withtag('settings-card')
                    else:
                        assert len(c.find_withtag('settings-card')) == 6
                        assert c.find_withtag('settings-icon')
                        assert c.find_withtag('settings-card-'+key)
            app.settings_draft.editing = False
            app.settings_draft.confirm_exit = True
            app.render(); app.root.update()
            c = app.settings_canvas
            for tag in ('settings-exit-question', 'settings-exit-yes', 'settings-exit-no'):
                bounds = c.bbox(tag)
                assert bounds and bounds[0] >= 0 and bounds[2] <= c.winfo_width(), (language, size, tag, bounds)
                assert bounds[1] >= 0 and bounds[3] <= c.winfo_height(), (language, size, tag, bounds)
            app.settings_draft.confirm_exit = False
        app.settings_draft.row = FIELDS.index('information')
        app.language = 'en'
        with (patch.object(app, 'read_host_information', return_value=('Raspberry Pi OS', '192.0.2.42')),
              patch.object(app.text_renderer, 'photo', side_effect=record_photo)):
            app.press('green')
            app.handle_worker_message(*app.messages.get(timeout=2))
            for tag in ('device_id', 'os_version', 'software_version', 'ip_address', 'account_id', 'account_name'):
                item, = c.find_withtag('information-label-'+tag)
                assert rendered[c.itemcget(item, 'image')] == app.settings_text(tag), (size, tag)
        app.root.update()
        assert len(c.find_withtag('information-value')) == 6
        assert c.find_withtag('information-no-portrait')
        assert c.bbox('information-value')[3] <= c.bbox('information-panel')[3]
        app.press('red')
        assert app.settings_draft.row == FIELDS.index('information')
        app.press('left'); app.press('left'); app.press('green')
        assert all(c.find_withtag('maintenance-'+key) for key in ('shutdown', 'reboot', 'reset'))
        with patch.object(app, 'perform_host_power', return_value='simulated') as power:
            app.press('green')
            assert c.find_withtag('maintenance-confirmation')
            app.press('red')
            power.assert_not_called()
            app.press('right'); app.press('green'); app.press('green')
            app.handle_worker_message(*app.messages.get(timeout=2))
            power.assert_called_once_with('reboot')
            assert c.find_withtag('maintenance-result')
            app.press('red'); app.press('red')
        assert app.settings_draft.row == FIELDS.index('maintenance')
        # Flags follow the candidate language, without changing the saved flag
        # or UI language until acknowledgement. Exercise the actual draft input.
        app.settings_draft.row = FIELDS.index('language')
        saved_language = app.model.config['language']
        app.press('green')
        assert set(LANGUAGE_FLAGS) == set(LANGUAGES)
        assert len(app.settings_canvas.find_withtag('settings-choice')) == 6
        for _ in LANGUAGES:
            candidate = app.settings_draft.options[app.settings_draft.index]
            assert artwork_path('language', candidate).is_file()
            assert app.settings_canvas.find_withtag('settings-flag-'+candidate)
            assert app.model.config['language'] == saved_language
            app.press('right'); app.root.update()
        app.press('red'); app.root.update()
        assert app.settings_canvas.find_withtag('settings-flag-'+saved_language)
        for key in ('ringtone_volume','action_sound_volume','auto_answer','tv_idle_seconds'):
            app.settings_draft.row = FIELDS.index(key); app.press('green')
            for direction, expected in (('left',0), ('right',len(app.settings_draft.options)-1)):
                for _ in range(len(app.settings_draft.options)+1):
                    app.press(direction)
                assert app.settings_draft.index == expected
                assert app.settings_canvas.find_withtag('settings-bar')
                assert len(app.settings_canvas.find_withtag('settings-bar-thumb')) == 1
                panel = app.settings_canvas.bbox('settings-editor')
                for item in app.settings_canvas.find_withtag('settings-bar-endpoint'):
                    bounds = app.settings_canvas.bbox(item)
                    assert panel[0] <= bounds[0] and bounds[2] <= panel[2]
            app.press('red')
        app.settings_draft.row = FIELDS.index('auto_framing'); app.press('green')
        for index in (0,1):
            assert app.settings_canvas.find_withtag('settings-choice-'+str(index))
        assert not app.settings_canvas.find_withtag('settings-bar')
        assert len(app.settings_canvas.find_withtag('settings-choice-preview')) == 2
        app.press('red')
        app.settings_draft.row = FIELDS.index('carousel_portraits'); app.press('green')
        assert len(app.settings_canvas.find_withtag('settings-choice-preview')) == 2
        assert not app.settings_canvas.find_withtag('settings-bar')
        app.press('red')
    app.settings_draft.editing = False
    app.model.config['ringtone_volume'] = 50
    app.settings_draft.row = FIELDS.index('ringtone_volume')
    app.press('green'); app.press('right'); app.root.update()
    assert app.settings_draft.change(app.model.config)['ringtone_volume'] == 55
    app.press('left'); app.root.update()
    assert app.settings_draft.change(app.model.config)['ringtone_volume'] == 50
    app.press('red')
    assert app.model.config['ringtone_volume'] == 50
    app.settings_draft.row = FIELDS.index('ringtone')
    app.model.config['ringtones'] = [
        {'id': 'nokia', 'name': 'Nokia', 'url': '/api/ringtones/nokia.wav'},
        {'id': 'a'*64, 'name': 'Last tone', 'url': '/api/ringtones/'+('a'*64)+'.wav'}]
    app.usb_power = Mock(enabled=True, ringtone_preview_status='playing')
    app.engine = None
    app.press('green')
    assert app.settings_canvas.find_withtag('settings-choice-0')
    assert app.settings_canvas.find_withtag('settings-choice-1')
    assert len(app.settings_canvas.find_withtag('settings-choice')) == 3  # Two unique cards plus selected outline.
    app.tick_ringtone(1000); app.root.update()
    app.usb_power.preview_tone.assert_called_once()
    assert app.settings_canvas.find_withtag('ringtone-preview')
    app.press('left'); app.root.update()
    assert app.settings_draft.index == 1
    assert app.settings_value('ringtone', app.settings_draft.options[1]) == 'Last tone'
    assert app.model.config.get('ringtone', 'nokia') == 'nokia'
    app.press('right'); app.root.update()
    assert app.settings_draft.index == 0
    saved_ringtone = app.model.config.get('ringtone', 'nokia')
    app.press('red'); app.tick_ringtone(1001)
    assert app.ringtone_preview_token is None and app.model.config.get('ringtone', 'nokia') == saved_ringtone
    app.press('green'); app.tick_ringtone(1002)
    app.model.state = State.RINGING; app.tick_ringtone(1003)
    assert app.ringtone_preview_token is None
    app.model.state = State.HOME; app.settings_draft.editing = False; app.settings_open = True
    app.settings_draft.row = FIELDS.index('maintenance')
    app.press('green')
    app.press('left')
    app.press('green')
    assert app.settings_canvas.find_withtag('maintenance-confirmation') and app.settings_open
    assert len(app.settings_canvas.find_withtag('settings-hint')) == 2
    app.press('red')
    assert app.setup_stage is None and app.settings_open and app.settings_draft.page == 'maintenance'
    app.press('red')
    app.language = 'fr'
    app.settings_draft.row = 1
    app.settings_draft.open(app.model.config)
    before = dict(app.model.config)
    app.press('right'); app.press('red')
    assert app.model.config == before and not app.settings_draft.editing
    app.press('red'); app.root.update()
    assert app.settings_open and app.settings_draft.confirm_exit
    selected_row = app.settings_draft.row
    app.press('red')
    assert app.settings_open and not app.settings_draft.confirm_exit and app.settings_draft.row == selected_row
    app.press('red'); app.press('green')
    assert not app.settings_open and app.model.state == State.HOME and app.model.config == before
    if len(sys.argv) > 1:
        from PIL import ImageGrab
        app.settings_open = True
        app.settings_draft.row = FIELDS.index('tv_idle_seconds')
        app.settings_draft.open(app.model.config)
        app.render(); app.root.update()
        app.draw_tv_idle(.6); app.root.update()
        assert app.tv_idle_bar.winfo_height() == 3
        assert app.tv_idle_bar.winfo_y() == app.root.winfo_height()-3
        assert app.tv_idle_bar.winfo_width() == round(app.root.winfo_width()*.6)
        ImageGrab.grab(bbox=(app.root.winfo_rootx(), app.root.winfo_rooty(),
                            app.root.winfo_rootx()+app.root.winfo_width(),
                            app.root.winfo_rooty()+app.root.winfo_height())).save(sys.argv[1])
    print('Settings: 16 languages, flags, five visible cards, choice carousels, two-choice boxes, numerical bars and corner logo at 900x620 and 1280x720; preview/cancel/call interruption, exit confirmation, red hold and reset navigation passed.')
finally:
    app.tv_control.close()
    app.text_renderer.close()
    app.root.destroy()
