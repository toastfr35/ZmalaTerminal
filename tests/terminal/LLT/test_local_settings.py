# @test T-LLT-019
# @requirements LLR-TERM-SETUP-032, LLR-TERM-CONFIG-018, LLR-TERM-CONFIG-019, LLR-TERM-CONFIG-021, LLR-TERM-CONFIG-022, LLR-TERM-CONFIG-023, LLR-TERM-UI-023
# @environment portable
# @plan Drive timed red holds, setting drafts, incoming calls and delayed server acknowledgements with fake controllers; verify on-demand seven-day programme reports and HDMI mode selection and restoration, DVB packet ordering and TV playback metrics, watching a recording in progress, channel selection restoration and visible channel stepping, recording jumps and bounds, local saved positions across restarts, resume and start over, completion and deletion, pause, resume, red exit and timed progress, tuning artwork and current title at programme boundaries, USB capture paths and unavailable or full media, bounded now/next titles, localized recordings footer and red return, TV startup, scan-busy dismissal, TV controls, conflict dialogs and adjacent bookings, recovery after calls and visibility, assert access timing, cancel/accept behavior, allowed values including every 5-percent volume step, clamped endpoints and nearest-step display for an existing saved value, revision ownership and deferred media changes.
# @pass All named assertion cases must pass; skips and visual/hardware checks are recorded separately.

from zmala_terminal.common.callbacks import CallbackController
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from zmala_terminal.common.local_settings import FIELDS, SettingsHold, SettingsDraft, ANSWER_DELAYS
from zmala_terminal.common.localization import LANGUAGES
from zmala_terminal.common.configuration import Configuration, validate
from zmala_terminal.common.model import TerminalModel, State
from zmala_terminal.common.management import ManagementLoop
from tests.terminal.LLT.test_terminal import config


class LocalSettingsTests(unittest.TestCase):
    def test_hold_indicator_after_two_seconds_opens_after_seven(self):
        hold = SettingsHold(); hold.start(100)
        self.assertFalse(hold.update(101.99)); self.assertFalse(hold.capturing)
        self.assertFalse(hold.update(102)); self.assertTrue(hold.capturing)
        self.assertAlmostEqual(hold.progress, 2/7)
        hold.start(105)  # Repeated down events must not restart the clock.
        self.assertFalse(hold.update(106.99))
        self.assertTrue(hold.update(107))
        hold.clear()
        self.assertFalse(hold.update(120)); self.assertFalse(hold.capturing)

    def controller(self):
        from zmala_terminal.common.settings_control import SettingsControl
        app = SettingsControl()
        app.settings_hold, app.settings_open = SettingsHold(), False
        app.setup_stage, app.keys_down, app.key_release_jobs = None, set(), {}
        app.model = TerminalModel(); app.model.configure(config())
        app.render, app.root, app._press_action = Mock(), Mock(), Mock()
        return app

    def test_early_release_focus_loss_and_other_input_cancel_hold(self):
        for duration in (.5, 2, 6.99):
            app = self.controller(); app.keys_down.add('red')
            with patch('zmala_terminal.common.settings_control.time.monotonic', return_value=100):app.press('red')
            app.tick_settings_access(100+duration)
            with patch('zmala_terminal.common.settings_control.time.monotonic', return_value=100+duration):app.keyrelease('red')
            app.tick_settings_access(120)
            self.assertFalse(app.settings_open)
            self.assertEqual(app._press_action.call_count, 1 if duration < 2 else 0)
        for cancel in ('focus', 'button'):
            app = self.controller(); app.keys_down.add('red')
            app.press('red'); app.settings_hold.started = 100
            app.tick_settings_access(103)
            app.input_focus_lost() if cancel == 'focus' else app.press('left')
            app.tick_settings_access(120)
            self.assertFalse(app.settings_open)

    def test_call_buttons_and_programmatic_red_never_start_hold(self):
        app = self.controller()
        app.press('red')
        self.assertIsNone(app.settings_hold.started)
        app.keys_down.add('red')
        for state in (State.RINGING, State.CALLING, State.IN_CALL):
            app.model.state = state; app.press('red')
            self.assertIsNone(app.settings_hold.started)
        self.assertEqual(app._press_action.call_count, 4)

    def test_focus_loss_closes_volume_page_and_invalidates_pending_pointer(self):
        app = self.controller()
        app.keys_down.add('pointer')
        app.pointer_serial = 4
        app.volume_control = Mock()
        app.input_focus_lost()
        self.assertEqual(app.keys_down, set())
        self.assertEqual(app.pointer_serial, 5)
        app.volume_control.pointer.assert_called_once_with(False)
        app.volume_control.dismiss.assert_called_once()

    def test_drafts_do_not_mutate_config_and_combine_auto_answer(self):
        c = config() | {'auto_answer': False, 'auto_answer_seconds': 10}
        original = json.dumps(c)
        draft = SettingsDraft(); draft.row = 1; draft.open(c)
        self.assertEqual(draft.options, list(ANSWER_DELAYS))
        draft.index = 6
        self.assertEqual(draft.change(c), {'auto_answer': True, 'auto_answer_seconds': 600})
        self.assertEqual(json.dumps(c), original)
        draft.index = 0
        self.assertEqual(draft.change(c), {'auto_answer': False, 'auto_answer_seconds': 10})
        draft.row = FIELDS.index('ringtone_volume'); draft.open(c); draft.index = 20; draft.move(1)
        self.assertEqual(draft.options[draft.index], 100)

    def test_speaker_volume_choices_use_five_percent_steps_and_preserve_saved_value(self):
        config_value = config() | {'ringtone_volume': 53}
        draft = SettingsDraft(); draft.row = FIELDS.index('ringtone_volume'); draft.open(config_value)
        self.assertEqual(draft.options, list(range(0, 101, 5)))
        self.assertEqual(draft.change(config_value), {'ringtone_volume': 55})
        self.assertEqual(draft.expected, {'ringtone_volume': 53})
        self.assertEqual(config_value['ringtone_volume'], 53)
        draft.move(-1); self.assertEqual(draft.options[draft.index], 50)
        draft.move(1); self.assertEqual(draft.options[draft.index], 55)
        for value, direction in ((0, -1), (100, 1)):
            draft.open(config_value | {'ringtone_volume': value}); draft.move(direction)
            self.assertEqual(draft.options[draft.index], value)

    def test_legacy_answer_delay_selects_next_supported_delay_not_never(self):
        for old, selected in ((5, 10), (20, 30), (90, 120)):
            draft = SettingsDraft(); draft.row = 1
            draft.open(config() | {'auto_answer': True, 'auto_answer_seconds': old})
            self.assertEqual(draft.options[draft.index], selected)
            self.assertEqual(draft.expected['auto_answer_seconds'], old)

    def test_long_countdown_does_not_answer_early_and_red_cancels(self):
        for seconds in ANSWER_DELAYS[1:]:
            c = config() | {'auto_answer': True, 'auto_answer_seconds': seconds}
            validate(c, 'test')
            m = TerminalModel(); m.configure(c)
            with patch('zmala_terminal.common.model.time.monotonic', return_value=100):
                m.incoming('alice', 'family.test')
            self.assertIsNone(m.tick(100+seconds-.01))
            self.assertEqual(m.tick(100+seconds), 'answer')
            m.ended(); m.incoming('alice', 'family.test'); m.button('red')
            self.assertIsNone(m.tick(100000))
            self.assertEqual(m.state, State.STOPPING)

    def test_acknowledged_write_persists_and_old_poll_cannot_roll_back(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)/'config.json'
            cfg = Configuration({'device_id': 'test'}, cache)
            reply = config() | {'configuration_version': 5, 'language': 'fr'}
            cfg.request = Mock(return_value=json.dumps(reply).encode())
            self.assertEqual(cfg.update_settings({'language': 'fr'}, {'language': 'en'}), reply)
            self.assertEqual(cfg.cached()['language'], 'fr')
            loop = ManagementLoop(); loop.callbacks = CallbackController(); loop.model = TerminalModel(); loop.model.configure(reply)
            loop.apply_config = Mock()
            loop.apply_poll_config(config() | {'configuration_version': 4, 'language': 'en'})
            loop.apply_config.assert_not_called()
            self.assertEqual(loop.model.config['language'], 'fr')

    def test_native_incoming_timeout_tracks_long_answer_delay(self):
        from zmala_terminal.common.engine import Engine
        e = Mock()
        for enabled, seconds, expected in ((False, 600, 60), (True, 10, 60), (True, 120, 150), (True, 600, 630)):
            e.config = {'auto_answer': enabled, 'auto_answer_seconds': seconds}
            Engine.apply_call_timeout(e)
            e.core_set_inc_timeout.assert_called_with(e.core, expected)

    def test_second_green_is_immediate_and_completed_hold_release_keeps_settings(self):
        app = self.controller()
        actions = []
        app._press_action = lambda button: actions.append(app.model.button(button, True))
        app.press('green'); app.press('green')
        self.assertEqual(actions, [None, 'dial'])
        app.model.ended(); app.keys_down.add('red')
        with patch('zmala_terminal.common.settings_control.time.monotonic', return_value=100):app.press('red')
        app.tick_settings_access(107)
        self.assertTrue(app.settings_open)
        app.keyrelease('red')
        self.assertTrue(app.settings_open)
        self.assertEqual(actions, [None, 'dial'])

    def test_reset_requires_opening_settings_entry_then_separate_confirmation(self):
        app = self.controller()
        app.settings_open = True; app.settings_draft = SettingsDraft(); app.settings_draft.row = FIELDS.index('maintenance')
        app.factory_reset = Mock()
        app.press('green')
        self.assertEqual(app.settings_draft.page, 'maintenance')
        app.press('left')
        app.press('green')
        self.assertTrue(app.settings_draft.maintenance_confirm)
        app.factory_reset.assert_not_called()
        app.press('red')
        self.assertIsNone(app.setup_stage); self.assertTrue(app.settings_open)
        self.assertEqual(app.settings_draft.page, 'maintenance')
        self.assertFalse(app.settings_draft.maintenance_confirm)
        app.factory_reset.assert_not_called()
        app.press('green')
        app.press('green')
        app.factory_reset.assert_called_once()

    def test_only_accepted_incoming_call_interrupts_settings(self):
        from zmala_terminal.common.call_control import CallControl
        app = CallControl(); app.callbacks = CallbackController()
        app.settings_open, app.settings_hold = True, SettingsHold()
        app.setup_stage = None
        app.model = TerminalModel(); app.model.configure(config())
        app.engine, app.reset_gesture, app.root = Mock(), Mock(), Mock()
        app.render = Mock()
        app.call_event(123, 1, 'stranger', 'family.test')
        self.assertTrue(app.settings_open)
        app.call_event(124, 1, 'alice', 'family.test')
        self.assertFalse(app.settings_open)
        self.assertEqual(app.model.state, State.RINGING)

    def test_settings_messages_cover_every_selected_language(self):
        messages = json.loads((Path(__file__).resolve().parents[3]/'zmala_terminal/common/shared/settings-messages.json').read_text(encoding='utf-8'))
        self.assertEqual(set(messages), set(LANGUAGES))
        for values in messages.values():
            self.assertEqual(len(values), 44)
            self.assertTrue(all(isinstance(v, str) and v.strip() for v in values))

    def test_native_language_alphabet_order_and_both_wrap_boundaries(self):
        expected=['de','en','es','fr','pl','pt','el','ru','ur','ar','hi','bn','th','ko','ja','zh-Hans']
        self.assertEqual(list(LANGUAGES),expected)
        draft=SettingsDraft();draft.row=FIELDS.index('language');draft.open(config())
        self.assertEqual(draft.options,expected)
        draft.index=0;draft.move(-1);self.assertEqual(draft.options[draft.index],'zh-Hans')
        draft.move(1);self.assertEqual(draft.options[draft.index],'de')
        self.assertEqual(LANGUAGES['ar']['native'],'العربية الفصحى')
        self.assertEqual(LANGUAGES['zh-Hans']['native'],'普通话')


class TelevisionTests(unittest.TestCase):
    def test_recording_requires_readable_nonempty_capture(self):
        from zmala_terminal.common.television import recording_state
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "recording.ts"
            self.assertEqual(recording_state(path), "failed")
            path.touch()
            self.assertEqual(recording_state(path), "failed")
            path.write_bytes(b"capture")
            self.assertEqual(recording_state(path), "recorded")

    def test_channel_selection_returns_after_home_guide_and_live_changes(self):
        from zmala_terminal.common.ui.television import TelevisionView, State
        view = TelevisionView.__new__(TelevisionView)
        view.app = Mock()
        view.app.model.state = State.HOME
        stations = [dict(id=i,name=str(i)) for i in range(1,13)]
        view.tv = Mock(enabled=True, visible=stations, active=None, task=None)
        view.tick = Mock()
        view.channel = view.card = 0
        view.go('channels')
        view.press('left')
        view.press('red')
        view.press('green')
        self.assertEqual(view.index,11)
        view.go('guide')
        view.back()
        self.assertEqual(view.index,11)
        view.go('live')
        view.tv.wanted = ('watch', stations[-1])
        view.press('right')
        view.press('red')
        view.tv.visible = stations[::-1]
        view.press('green')
        self.assertEqual((view.index,view.channel),(11,1))
        view.tv.visible = stations[1:]
        view.go('channels')
        self.assertEqual((view.index,view.channel),(0,2))
        view.tv.visible = []
        view.go('channels')
        self.assertEqual(view.index,0)


    def test_unmounted_usb_recording_recovers_on_access(self):
        from zmala_terminal.common import television
        with tempfile.TemporaryDirectory() as directory:
            drive = Path(directory)
            recording = drive / "example.ts"
            recording.touch()
            with patch.object(television, "USB_MOUNT", drive), patch.object(
                Path, "is_mount", side_effect=[False, True, True]
            ), patch.object(television.subprocess, "run") as mount:
                self.assertTrue(television.recording_readable(recording))
                self.assertTrue(television.recording_readable(recording))
                mount.assert_called_once()
                self.assertEqual(mount.call_args.args[0][-2:], ["start", "mnt-zmalausb.mount"])

    def test_usb_recording_never_falls_back_to_internal_storage(self):
        from zmala_terminal.common import television
        for mounted, free, failure in [(False, 10**9, 'USB unavailable'),
                                       (True, television.RESERVE, 'USB full'),
                                       (True, 10**9, None)]:
            with self.subTest(mounted=mounted, free=free), tempfile.TemporaryDirectory() as tmp:
                drive = Path(tmp)/'drive'
                folder = drive/'Zmala'/'Recordings'
                folder.mkdir(parents=True)
                with patch.object(television,'USB_MOUNT',drive), patch.object(Path,'is_mount',return_value=mounted), \
                     patch.object(television.shutil,'disk_usage',return_value=Mock(free=free)) as disk, \
                     patch.dict(television.os.environ, {'ZMALA_TV_USB':'1'}), patch('time.time',return_value=100):
                    tv = television.Television(Path(tmp)/'internal')
                    tv.channels = [dict(id=1,name='One')]
                    tv.schedule(1,90,200,'News')
                    tv.start = Mock()
                    tv.tick(None,True)
                    item = tv.recordings[0]
                    path = tv.file(item)
                    self.assertEqual(path.parent,folder)
                    self.assertEqual(tv.file({'id':'old'}).parent,tv.root)
                    self.assertNotIn('usb',tv.report()['recordings'][0])
                    self.assertFalse((tv.root/path.name).exists())
                    if failure:
                        tv.start.assert_not_called()
                        self.assertEqual(item['state'],'failed')
                        self.assertEqual(tv.storage_notice['storage_error'],failure)
                    else:
                        disk.assert_called_once_with(folder)
                        tv.start.assert_called_once_with('capture',tv.channels[0],path)
                        path.write_bytes(b'video')
                        restored = television.Television(tv.root)
                        self.assertEqual(restored.file(restored.recordings[0]),path)
                        restored.remove(restored.recordings[0],True)
                        self.assertFalse(path.exists())


    def test_now_next_width_uses_measured_ellipsis(self):
        from zmala_terminal.common.ui.television import TelevisionView
        view = TelevisionView.__new__(TelevisionView)
        view.scale, view.canvas = 1, Mock()
        current = {}
        view.canvas.create_text.side_effect = lambda x,y,**args: current.update(args)
        view.canvas.itemconfigure.side_effect = lambda item,**args: current.update(args)
        view.canvas.bbox.side_effect = lambda item: (0,0,sum(9 if c=='W' else 3 for c in current['text']),20)
        view.fit(0,0,'WWWWiiiiiiii',23,truncate=True)
        self.assertEqual(current['text'], 'WW…')
        view.fit(0,0,'A\nB',23,truncate=True)
        self.assertEqual(current['text'], 'A B')


    def test_overlap_dialog_preserves_booking_and_rechecks_before_confirm(self):
        from zmala_terminal.common.television import Television
        from zmala_terminal.common.ui.television import TelevisionView
        with tempfile.TemporaryDirectory() as directory, patch('time.time', return_value=10):
            view = TelevisionView.__new__(TelevisionView)
            tv = view.tv = Television(Path(directory))
            tv.channels = [dict(id=1,name='One'),dict(id=2,name='Two')]
            tv.guide = {1:{60:(60,120,'New')}}
            view.channel = 1
            view.go('guide')
            view.select()
            self.assertEqual(view.dialog, ('book','leave'))
            tv.schedule(2, 90, 150, 'First')
            view.select()
            self.assertEqual(view.dialog, ('conflict',))
            self.assertEqual(view.item['title'], 'First')
            view.select()
            view.select()
            self.assertEqual(view.dialog, ('conflict',))
            self.assertEqual(len(tv.recordings), 1)
            self.assertTrue(tv.conflict(100,110))
            self.assertTrue(tv.conflict(50,200))
            self.assertIsNone(tv.conflict(20,90))
            tv.schedule(2,150,180,'Next')
            self.assertEqual(len(tv.recordings),2)


    def test_recordings_back_on_empty_and_scrolling_lists(self):
        from zmala_terminal.common.ui.television import TelevisionView, State, FG
        view = TelevisionView.__new__(TelevisionView)
        view.app = Mock(language='fr')
        view.app.model.state = State.HOME
        view.app.root.winfo_width.return_value = 1280
        view.app.root.winfo_height.return_value = 720
        view.tv = Mock(enabled=True, error='', channels=[], recordings=[])
        view.canvas, view.tile, view.label = Mock(), Mock(), Mock()
        view.fit, view.draw_header, view.popup, view.tick = Mock(), Mock(), Mock(), Mock()
        view.art, view.scale, view.images, view.card = {'loaded': True}, 1, [], 1
        view.go('recordings')
        with patch('tkinter.Misc.lift'):
            view.draw()
            view.label.assert_called_with((1164, 680), 'Retour', (21, FG))
            view.tile.assert_called_with((1164, 680), (192, 52), ('#9f2438', False))
            view.tv.recordings = [dict(channel=1, title='News', start=100, state='scheduled')]*10
            view.logo = Mock(return_value=False)
            view.index = 9
            view.draw()
            self.assertEqual(view.canvas.create_rectangle.call_count, 9)  # Eight rows and the selection frame.
            self.assertLess(view.canvas.create_rectangle.call_args.args[3], 654)
            view.tile.reset_mock()
            view.dialog = ('planned', 'cancel')
            view.draw()
            view.tile.assert_not_called()
            view.press('red')
            self.assertEqual(view.page, 'recordings')
            view.press('red')
            self.assertEqual((view.page, view.index), ('home', 1))


    def test_on_demand_guide_is_channel_scoped_and_bounded(self):
        from zmala_terminal.common.television import Television
        with tempfile.TemporaryDirectory() as directory, patch('zmala_terminal.common.television.time.time', return_value=100):
            tv = Television(Path(directory))
            tv.channels = [{'id': 5, 'name': 'Five'}]
            limit = 100 + 7 * 86400
            tv.guide = {5: {10: (10, 100, 'Past'), 130: (130, 200, 'Next'),
                            80: (80, 130, 'Now'), limit: (limit, limit+60, 'Later')},
                        6: {90: (90, 120, 'Other')}}
            self.assertNotIn('guide', tv.report())
            config = Mock()
            config.request.return_value = '{"command":null}'
            tv.messages.put((config, None, {}, 5))
            with patch('zmala_terminal.common.television.threading.Thread') as thread:
                tv.sync(config)
                thread.call_args.kwargs['target']()
            self.assertEqual(config.request.call_args.args[1]['guide'],
                             {'channel': 5, 'programmes': [[80, 130, 'Now'], [130, 200, 'Next']]})
            tv.guide[5] = {i: (i, i+60, 'x'*200) for i in range(110, 1200)}
            rows = tv.guide_report(5)['programmes']
            self.assertEqual(len(rows), 1024)
            self.assertEqual(len(rows[0][2]), 160)

    def test_detect_select_and_schedule(self):
        from zmala_terminal.common.television import Television
        with tempfile.TemporaryDirectory() as directory, patch('zmala_terminal.common.television.detected',return_value=True):
            tv = Television(Path(directory))
            self.assertTrue(tv.enabled and tv.pending_scan)
            tv.channels = [dict(id=i,name=str(i)) for i in (1,2)]
            tv.apply(dict(action='select',visible=[2]))
            self.assertEqual([s['id'] for s in tv.visible],[2])
            tv.schedule(2,2100000000,2100001000,'Show')
            with self.assertRaises(ValueError):
                tv.schedule(1,2100000500,2100001500,'Overlap')
            restored = Television(Path(directory))
            self.assertEqual(restored.recordings,tv.recordings)
            restored.apply(dict(action='cancel',recording=restored.recordings[0]['id']))
            self.assertFalse(restored.recordings)
            restored.apply(dict(action='enable',enabled=False))
            self.assertFalse(Television(Path(directory)).enabled)

    def test_television_home_before_server_configuration_arrives(self):
        from zmala_terminal.common.ui.television import TelevisionView
        view = TelevisionView.__new__(TelevisionView)
        view.draw = Mock()
        view.tv = Mock(enabled=True)
        view.app = Mock(configuration=object(), setup_stage=None)
        view.app.model.config = None
        view.app.update_client.locked = False
        view.show_startup()
        view.draw.assert_called_once()
        view.app.root.update_idletasks.assert_called_once()
        view.draw.reset_mock()
        view.tv.enabled = False
        view.show_startup()
        view.tv.enabled = True
        view.app.setup_stage = 'wifi'
        view.show_startup()
        view.app.setup_stage = None
        view.app.update_client.locked = True
        view.show_startup()
        view.draw.assert_not_called()

    def test_watch_during_scan_preserves_tuner_and_can_be_dismissed(self):
        from zmala_terminal.common.ui.television import TelevisionView
        view = TelevisionView.__new__(TelevisionView)
        view.tv = Mock(task='scan', visible=[dict(id=1)], wanted=None, active=None)
        view.channel, view.choice, view.page = 1, 0, 'channels'
        for dismiss in (view.select, view.back):
            view.dialog = ('watch', 'guide')
            view.select()
            self.assertEqual(view.dialog, ('dismiss',))
            dismiss()
            self.assertFalse(view.dialog)
            self.assertIsNone(view.tv.wanted)
            self.assertEqual(view.page, 'channels')
            view.tv.stop.assert_not_called()

    def test_playback_requires_single_hdmi_and_exact_progressive_mode(self):
        from zmala_terminal.linux.tv_media import playback_output
        query = ("HDMI-1 connected primary 1280x720+0+0\n"
                 "   1920x1080     60.00    50.00   59.94\n"
                 "   1280x720      60.00   59.94*+\n")
        self.assertEqual(playback_output(query), ('HDMI-1', '1280x720', '59.94'))
        for invalid in (query.replace('1080 ', '1080i '), query.replace('50.00', '49.95'),
                        query.replace('HDMI-1', 'DP-1'), query + query.replace('HDMI-1', 'HDMI-2'),
                        query.replace('50.00', '50.00*').replace('59.94*+', '59.94')):
            self.assertIsNone(playback_output(invalid))

    def test_restore_hdmi_after_viewer_exit_and_failed_start(self):
        from zmala_terminal.common.television import Television
        from zmala_terminal.linux import tv_media
        with tempfile.TemporaryDirectory() as directory, patch.object(tv_media, 'set_mode') as mode, \
             patch.object(tv_media.subprocess, 'run') as query, patch.object(tv_media.subprocess, 'Popen') as spawn, \
             patch('zmala_terminal.common.television.os.killpg', create=True):
            query.return_value.stdout = "HDMI-1 connected primary\n   1920x1080 50.00\n   1280x720 60.00*\n"
            tv = Television(Path(directory))
            tv.worker('capture', {})
            mode.assert_not_called()
            for action in ('watch', 'play', 'follow'):
                process = tv.worker(action, {})
                mode.assert_called_with('HDMI-1', '1920x1080', '50.00')
                tv.terminate(process)
                mode.assert_called_with('HDMI-1', '1280x720', '60.00')
            spawn.side_effect = OSError('failed')
            with self.assertRaises(OSError):
                tv.worker('play', 'recording.ts')
            mode.assert_called_with('HDMI-1', '1280x720', '60.00')
            self.assertEqual(mode.call_count, 8)

    def test_dvb_audio_arriving_after_video_is_presented_in_time(self):
        from types import SimpleNamespace
        from zmala_terminal.linux.tv_media import ordered_packets

        def packet(kind, stamp):
            return SimpleNamespace(stream=SimpleNamespace(type=kind), pts=stamp, dts=stamp, time_base=0.001)

        video = [packet('video', stamp) for stamp in (0, 40, 80, 120)]
        audio = [packet('audio', stamp) for stamp in (210, 250)]
        self.assertEqual(list(ordered_packets(video + audio)),
                         [video[0], audio[0], video[1], audio[1], video[2], video[3]])
        # Do not block playback forever if a broadcast loses a stream.
        self.assertIs(next(ordered_packets(iter(video * 26))), video[0])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux DVB reader")
    def test_broadcast_title_continuations(self):
        from zmala_terminal.linux.broadcast import programme_title
        def descriptor(name, summary):
            return b"eng" + bytes([len(name)]) + name + bytes([len(summary)]) + summary
        self.assertEqual(programme_title(descriptor(b"Planet Earth III: Wonders of...", b"...Nature. Explore.")),
                         "Planet Earth III: Wonders of Nature")
        self.assertEqual(programme_title(descriptor(b"Short...", b"No explicit continuation.")), "Short...")
        self.assertEqual(programme_title(descriptor(b"Complete title", b"...Other text.")), "Complete title")

    def test_hd_guide_fills_gaps_without_replacing_native_or_regional_listings(self):
        from zmala_terminal.common.television import guide_with_simulcasts
        channels = [dict(id=1, number=1, name="BBC ONE NE&C"),
                    dict(id=2, number=101, name="BBC ONE NE&CHD"),
                    dict(id=3, number=101, name="BBC ONE Yks HD")]
        events = [(1, 100, 160, "Now"), (1, 160, 200, "Next"), (1, 200, 260, "SD show"),
                  (2, 205, 265, "HD special"), (1, 265, 300, "Later")]
        guide = guide_with_simulcasts(channels, events)
        self.assertEqual([v[2] for v in sorted(guide[2].values())],
                         ["Now", "Next", "HD special", "Later"])
        self.assertNotIn(3, guide)
        self.assertEqual(len(guide[1]), 4)

    def test_short_live_probe_can_report_h264_before_height(self):
        from types import SimpleNamespace
        from zmala_terminal.linux.tv_media import hd_h264
        for name, height, expected in [('h264', 0, True), ('h264', 1080, True),
                                       ('h264', 576, False), ('mpeg2video', 0, False)]:
            self.assertEqual(hd_h264(SimpleNamespace(name=name, height=height)), expected)

    def test_hd_decode_ahead_orders_due_frames_and_stops_on_seek(self):
        import itertools
        from types import SimpleNamespace
        from zmala_terminal.linux.tv_media import AUDIO_END, buffered_hd_frames

        class AudioFrame(SimpleNamespace):
            pass

        audio = [AudioFrame(time=t) for t in (.21, .25)]
        video = [SimpleNamespace(time=t) for t in (0, .04, .08)]
        with patch.dict(sys.modules, {"av": SimpleNamespace(AudioFrame=AudioFrame)}):
            result = list(buffered_hd_frames(iter(audio + video + [AUDIO_END])))
            self.assertEqual(result, [video[0], audio[0], video[1], audio[1], video[2]])
            stream = buffered_hd_frames(itertools.repeat(video[0]))
            self.assertIs(next(stream), video[0])
            stream.close()

    def test_playback_metrics_use_deltas_and_handle_missing_gpu(self):
        from zmala_terminal.linux import tv_media
        stats = tv_media.PlaybackStats()
        with patch.object(tv_media.time, 'monotonic', side_effect=[1, 16, 31]), \
             patch.object(tv_media.time, 'process_time', side_effect=[2, 5, 11]), \
             patch.object(tv_media, 'render_time', side_effect=[1, 2.5, None]), \
             patch('builtins.print') as log:
            stats.present()
            stats.shown, stats.late = 749, 4
            stats.present()
            self.assertIn('50.00 fps, 4 late drops, player CPU 20.0%, GPU render 10.0%', log.call_args.args[0])
            stats.present()
            self.assertIn('0 late drops, player CPU 40.0%, GPU render unavailable', log.call_args.args[0])

    def test_watch_during_capture_uses_separate_reader(self):
        from zmala_terminal.common.television import Television
        from zmala_terminal.common.ui.television import TelevisionView
        with tempfile.TemporaryDirectory() as directory:
            tv = Television(Path(directory))
            tv.state['enabled'] = True
            tv.channels = [dict(id=1, name='One'), dict(id=2, name='Two')]
            tv.task = 'capture'
            tv.active = dict(channel=1, id='sample', end=4102444800)
            tv.file(tv.active).write_bytes(b'packets')
            tv.process = Mock()
            tv.process.poll.return_value = None
            tv.worker = Mock()
            tv.worker.return_value.poll.return_value = None
            tv.terminate = Mock()
            view = TelevisionView.__new__(TelevisionView)
            view.tv, view.page, view.choice = tv, 'channels', 0
            view.channel, view.dialog = 2, ('watch', 'guide')
            view.select()
            self.assertEqual(view.dialog, ('busy',))
            self.assertIsNone(tv.wanted)
            view.channel, view.dialog = 1, ('watch', 'guide')
            view.select()
            tv.tick(None, True)
            tv.worker.assert_called_once_with('follow', str(tv.file(tv.active)))
            tv.tick(None, False)
            self.assertIsNone(tv.viewer)
            tv.tick(None, True)
            self.assertEqual(tv.worker.call_count, 2)
            tv.wanted = None
            tv.tick(None, True)
            self.assertIsNone(tv.viewer)
            self.assertEqual(tv.task, 'capture')
            self.assertNotIn(unittest.mock.call(tv.process), tv.terminate.call_args_list)

    def test_live_arrows_wrap_visible_channels_and_keep_hdmi_mode(self):
        from zmala_terminal.common.television import Television
        from zmala_terminal.common.ui.television import TelevisionView
        with tempfile.TemporaryDirectory() as directory:
            tv = Television(Path(directory))
            tv.state.update(enabled=True, visible=[1, 3, 4])
            tv.channels = [dict(id=i, name=str(i)) for i in range(1, 5)]
            tv.task, tv.process = 'watch', Mock()
            tv.process.poll.return_value = None
            tv.running = tv.wanted = ('watch', tv.channels[0])
            tv.terminate, tv.worker = Mock(), Mock()
            tv.worker.return_value.poll.return_value = None
            view = TelevisionView.__new__(TelevisionView)
            view.app = Mock()
            view.app.model.state = State.HOME
            view.tv, view.dialog, view.page = tv, (), 'live'
            view.tick = lambda force: tv.tick(None, True)
            for key, target in [('right', 3), ('right', 4), ('right', 1), ('left', 4)]:
                old = tv.process
                self.assertTrue(view.press(key))
                self.assertEqual(view.channel, target)
                self.assertEqual(tv.running, ('watch', tv.station(target)))
                tv.terminate.assert_called_with(old, keep_display=True)
            tv.active = dict(channel=4)
            view.change_channel(1)
            self.assertEqual(tv.wanted, ('watch', tv.station(4)))
            tv.active = None
            tv.wanted = ('play', 'file.ts')
            view.change_channel(-1)
            self.assertEqual(tv.wanted, ('play', 'file.ts'))

    def test_tuning_logo_or_name(self):
        from zmala_terminal.common.ui.television import TelevisionView
        view = TelevisionView.__new__(TelevisionView)
        view.w, view.h = 1280, 720
        station = dict(id=3, name='ITV1')
        view.tv = Mock(guide={3: {200: (200, 300, "Later")}})
        view.logo, view.fit = Mock(return_value=True), Mock()
        with patch('time.time', return_value=150):
            view.draw_tuning(station)
        self.assertEqual(view.logo.call_args.args[:3], ('ITV1', 640, 360))
        view.fit.assert_not_called()
        view.logo.return_value = False
        view.tv.guide[3][100] = (100, 200, "Now")
        with patch('time.time', return_value=100):
            view.draw_tuning(station)
        self.assertEqual([call.args[2] for call in view.fit.call_args_list], ['ITV1', 'Now'])
        with patch('time.time', return_value=200):
            view.draw_tuning(station)
        self.assertEqual(view.fit.call_args.args[2], 'Later')

    def test_tuning_hd_badge_tracks_logo_or_fallback_bounds(self):
        from zmala_terminal.common.ui.television import TelevisionView
        view = TelevisionView.__new__(TelevisionView)
        view.w, view.h = 1280, 720
        view.scale = 1.0
        view.tv, view.canvas, view.hd_badge = Mock(guide={}), Mock(), Mock()
        view.canvas.bbox.return_value = (480, 260, 800, 460)
        view.fit = Mock(return_value=17)
        for logo in (12, False):
            view.logo = Mock(return_value=logo)
            view.draw_tuning(dict(id=3, name="BBC ONE NE&CHD"))
            view.canvas.bbox.assert_called_with(logo or 17)
            view.hd_badge.assert_called_with(800, 460 + 19 * view.scale)
        view.hd_badge.reset_mock()
        view.draw_tuning(dict(id=4, name="Channel 4"))
        view.hd_badge.assert_not_called()

    def test_saved_recording_routes_green_and_arrows_but_red_exits(self):
        from zmala_terminal.common.television import Television
        from zmala_terminal.common.ui.television import TelevisionView
        with tempfile.TemporaryDirectory() as directory:
            view = TelevisionView.__new__(TelevisionView)
            view.app, view.tick = Mock(language='fr'), Mock()
            view.app.model.state = State.HOME
            view.tv = Television(Path(directory))
            view.tv.state['enabled'] = True
            view.dialog, view.choice, view.card = ('play', 'delete'), 0, 1
            view.item = dict(id='sample')
            view.select()
            self.assertEqual(view.tv.resume_label, 'Reprendre')
            player = view.tv.display_owner = Mock()
            player.poll.return_value = None
            for key in ('right', 'green', 'left', 'green'):
                self.assertTrue(view.press(key))
                self.assertEqual(view.page, 'live')
            view.press('red')
            self.assertIsNone(view.tv.wanted)
            self.assertEqual(view.page, 'home')
            self.assertEqual([call.args[0] for call in player.stdin.write.call_args_list],
                             [b'>', b'p', b'<', b'p'])

    def test_recording_position_survives_reload_and_clears_on_finish_or_delete(self):
        from zmala_terminal.common.television import Television
        from zmala_terminal.linux import tv_media
        with tempfile.TemporaryDirectory() as directory, patch.object(tv_media, 'prepare_output', return_value=None), \
                patch.object(tv_media.subprocess, 'Popen'), patch('zmala_terminal.common.television.os.killpg', create=True):
            tv = Television(Path(directory))
            a, b = (dict(id=name, state='recorded') for name in ('first', 'second'))
            tv.recordings.extend([a, b])
            tv.save()

            def session(item, expected, shown):
                process = tv.worker('play', str(tv.file(item)))
                player = tv_media.PlaybackVolume(Mock(), tv.volume_file.fileno())
                try:
                    self.assertEqual(player.start_position(), expected)
                    if shown is not None:
                        player.remember(shown)
                    tv.set_volume(65, False)
                finally:
                    player.close()
                    tv.terminate(process)

            session(a, 0, 81.25)
            session(b, 0, 36)
            tv = Television(Path(directory))
            self.assertEqual(tv.position_ms('first'), 81250)
            self.assertNotIn('positions_ms', tv.report())
            self.assertEqual(tv.report()['recordings'], [a, b])
            session(a, 81.25, 90)
            tv.restart_id = 'first'
            session(a, 0, None)
            self.assertEqual(tv.position_ms('first'), 90000)
            tv.restart_id = 'first'
            session(a, 0, 5.5)
            session(a, 5.5, 0)
            self.assertEqual(tv.position_ms('first'), 0)
            self.assertEqual(tv.position_ms('second'), 36000)
            tv.remove(b, False)
            self.assertEqual(Television(Path(directory)).position_ms('second'), 0)

    def test_recording_resume_dialog_defaults_to_continue_and_back_preserves_position(self):
        from zmala_terminal.common.television import Television
        from zmala_terminal.common.ui.television import TelevisionView
        with tempfile.TemporaryDirectory() as directory:
            view = TelevisionView.__new__(TelevisionView)
            view.app = Mock(language='fr')
            view.tv = Television(Path(directory))
            view.tv.state['positions_ms'] = {'sample': 79000}
            view.item = dict(id='sample')
            for choice in (None, 0, 1):
                view.page, view.dialog, view.choice = 'recordings', ('play', 'delete'), 0
                view.tv.wanted = None
                view.select()
                self.assertEqual(view.dialog, ('continue', 'restart'))
                self.assertEqual(view.choice, 0)
                self.assertIsNone(view.tv.wanted)
                if choice is None:
                    view.back()
                    self.assertIsNone(view.tv.wanted)
                    self.assertEqual(view.tv.position_ms('sample'), 79000)
                else:
                    view.choice = choice
                    view.select()
                    self.assertEqual(view.tv.wanted, ('play', str(view.tv.file(view.item))))
                    self.assertEqual(view.tv.restart_id, 'sample' if choice else None)

    def test_deleting_recording_requires_separate_confirmation(self):
        from zmala_terminal.common.ui.television import TelevisionView
        view = TelevisionView.__new__(TelevisionView)
        view.tv = Mock()
        view.item = {'title': 'One'}
        view.tv.recordings = [view.item]
        for initial in ('play', 'keep'):
            for answer in ('back', 'keep', 'delete'):
                view.tv.remove.reset_mock()
                view.dialog, view.choice = (initial, 'delete'), 1
                view.select()
                view.tv.remove.assert_not_called()
                self.assertEqual((view.dialog, view.choice), (('keep', 'confirm_delete'), 0))
                if answer == 'back':
                    view.back()
                else:
                    view.choice = int(answer == 'delete')
                    view.select()
                if answer == 'delete':
                    view.tv.remove.assert_called_once_with(view.item, False)
                else:
                    view.tv.remove.assert_not_called()
                self.assertFalse(view.dialog)

    def test_recording_padding_shares_gaps(self):
        from zmala_terminal.common.television import Television
        with tempfile.TemporaryDirectory() as directory:
            tv = Television(Path(directory))
            first = dict(id='one', channel=1, start=1000, end=1300, state='scheduled')
            second = dict(id='two', channel=2, start=1420, end=1600, state='scheduled')
            tv.recordings.extend([first, second])
            tv.channels = [dict(id=1), dict(id=2)]
            tv.start = Mock()
            self.assertFalse(tv.process_due_recording(879))
            self.assertTrue(tv.process_due_recording(880))
            self.assertIs(tv.active, first)
            self.assertEqual(tv.capture_end(first), 1360)
            second['start'] = 1300
            self.assertEqual(tv.capture_end(first), 1300)
            self.assertEqual(tv.capture_end(second), 1720)
            self.assertEqual((first['start'], first['end']), (1000, 1300))

    def test_recording_progress_pause_bounds_and_expiry(self):
        from zmala_terminal.linux import recording_controls as rc
        root = Mock()
        root.winfo_screenwidth.return_value = 1280
        self.assertEqual(rc.minutes(3661.5), '61 min 01 s')
        with patch.object(rc.os, 'set_blocking'), patch.object(rc.os, 'read') as read, \
                patch.object(rc.tk, 'Canvas'), patch.object(rc.tk.Misc, 'lift'), \
                patch.object(rc.time, 'monotonic') as clock:
            clock.return_value = 0
            controls = rc.RecordingControls(root, 150, 'Resume', 7)
            read.side_effect = [b'>', b'p', b'>>', b'<', b'<<', b'p']
            for position, paused in [(60,False), (60,True), (149,True), (89,True), (0,True), (0,False)]:
                self.assertTrue(controls.poll())
                self.assertEqual((controls.position, controls.paused), (position, paused))
                if paused:
                    clock.return_value += 10
                    controls.draw()
                    controls.canvas.place_forget.assert_not_called()
            clock.return_value += 4
            controls.draw()
            controls.canvas.place_forget.assert_called_once()

    def test_resume_live_after_call(self):
        from zmala_terminal.common.television import Television
        with tempfile.TemporaryDirectory() as directory, patch('zmala_terminal.common.television.detected',return_value=True):
            tv = Television(Path(directory))
            tv.pending_scan = False
            tv.wanted = ('watch',dict(id=1))
            tv.running = tv.wanted
            tv.task = 'watch'
            tv.start = Mock()
            tv.tick(None,False)
            self.assertIsNone(tv.task)
            tv.tick(None,True)
            tv.start.assert_called_once_with('watch',dict(id=1))


if __name__ == '__main__':
    unittest.main()
