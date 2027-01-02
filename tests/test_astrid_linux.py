import errno
from pathlib import Path
from threading import Event
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
import sys

import numpy as np
from zmala_terminal.experimental.astrid.replay import Replay
from zmala_terminal.experimental.astrid.linux_audio import transfer, stream, alsa, CAPTURE, PLAYBACK, NuroumAudio


class ReplayTests(TestCase):
    @patch('zmala_terminal.experimental.astrid.replay.time.monotonic')
    def test_silent_positions_do_not_drift_during_pause(self, now):
        now.return_value = 100
        session = Replay([(0, 'LISTENING', '', '')], [0] * 50, 48000)
        session.play()
        now.return_value = 100.5
        session.input('green')
        now.return_value = 105
        self.assertEqual(session.position(), 24000)
        session.input('green')
        now.return_value = 105.25
        self.assertEqual(session.position(), 36000)
        now.return_value = 106
        session.update(Mock(), 1080)
        self.assertTrue(session.replay)
        session.input('green')
        self.assertEqual(session.position(), 0)

    def test_shared_view_has_no_windows_imports(self):
        folder = Path(__file__).resolve().parents[1] / 'zmala_terminal/experimental/astrid'
        for name in ('view', 'assistant_portrait', 'replay'):
            code = (folder / (name + '.py')).read_text(encoding='utf-8')
            self.assertNotIn('import sounddevice', code)
            self.assertNotIn('import hid', code)
            self.assertNotIn('zmala_terminal.windows', code)


class AudioTests(TestCase):
    def test_partial_stereo_io_handles_recovery(self):
        lib = Mock()
        lib.snd_pcm_wait.return_value = 1
        lib.snd_pcm_recover.return_value = 0
        data = np.zeros((960, 2), dtype='<i2')
        operation = Mock(side_effect=[-errno.EAGAIN, 256, -errno.EPIPE, 704])
        self.assertTrue(transfer(lib, 123, operation, data, Event()))
        operation.assert_called_with(123, data.ctypes.data + 1024, 704)

    def test_missing_nuroum_does_not_fall_back_to_system_audio(self):
        with (
            patch('zmala_terminal.experimental.astrid.linux_audio.audio_card', side_effect=FileNotFoundError),
            patch('zmala_terminal.experimental.astrid.linux_audio.alsa') as load,
        ):
            with self.assertRaises(FileNotFoundError):
                NuroumAudio(None).open(Mock())
            load.assert_not_called()

    @skipUnless(sys.platform == 'linux', 'Linux ALSA null device only')
    def test_alsa_null_device(self):
        lib = alsa()
        for direction, channels, operation in (
            (CAPTURE, 1, lib.snd_pcm_readi),
            (PLAYBACK, 2, lib.snd_pcm_writei),
        ):
            with stream(lib, 'null', direction, channels) as handle:
                block = np.zeros((960, channels), dtype='<i2')
                self.assertFalse(transfer(lib, handle, operation, block, Event()))


class ManagedAssistantTests(TestCase):
    @patch('zmala_terminal.experimental.astrid.linux_view.Thread')
    @patch('zmala_terminal.experimental.astrid.view.AssistantView.__init__', return_value=None)
    def test_only_live_contact_preloads_audio_in_background(self, init, thread):
        from zmala_terminal.experimental.astrid.linux_view import LinuxAssistant, preload_audio

        LinuxAssistant(Mock(), 'silent')
        thread.assert_not_called()
        app = Mock()
        app.configuration.cache.with_name.return_value.is_file.return_value = False
        LinuxAssistant(app, 'live')
        thread.assert_called_once_with(target=preload_audio, name='astrid-preload', daemon=True)
        thread.return_value.start.assert_called_once_with()
        app.configuration.cache.with_name.return_value.is_file.return_value = True
        LinuxAssistant(app, 'live')
        from zmala_terminal.experimental.astrid.usage import submit
        thread.assert_any_call(target=submit, args=(app.configuration,), name='astrid-usage', daemon=True)

    @patch('zmala_terminal.experimental.astrid.linux_view.import_module')
    def test_preload_only_imports_modules_and_allows_retry(self, load):
        from zmala_terminal.experimental.astrid.linux_view import preload_audio

        load.side_effect = ImportError()
        with self.assertLogs(level='WARNING'):
            preload_audio()
        load.reset_mock(side_effect=True)
        preload_audio()
        self.assertEqual([call.args[0] for call in load.call_args_list], ['.session', '.linux_audio'])
        self.assertEqual(load.return_value.mock_calls, [])

    def test_settings_on_enrolled_terminal_only(self):
        from zmala_terminal.common.settings_control import SettingsControl

        app = SettingsControl()
        app.model = Mock(config={})
        app.managed_astrid = True
        self.assertNotIn('astrid_enabled', app.new_settings_draft().fields_order)
        config = app.model.config = {'astrid_configured': True}
        draft = app.new_settings_draft()
        draft.row = draft.fields_order.index('astrid_enabled')
        draft.open(config)
        self.assertEqual(draft.expected, {'astrid_enabled': True})
        draft.move(-1)
        self.assertEqual(draft.change(config), {'astrid_enabled': False})
        app.managed_astrid = False
        self.assertNotIn('astrid_enabled', app.new_settings_draft().fields_order)

    @patch('zmala_terminal.experimental.astrid.linux_view.LinuxAssistant')
    def test_contact_lifetime_and_revocation(self, factory):
        from zmala_terminal.experimental.astrid.linux_view import sync_assistant

        app = Mock(assistant=None)
        sync_assistant(app, {'astrid_configured': False, 'astrid_enabled': True})
        sync_assistant(app, {'astrid_configured': True, 'astrid_enabled': False})
        factory.assert_not_called()
        sync_assistant(app, {'astrid_configured': True})
        sync_assistant(app, {'astrid_configured': True, 'astrid_enabled': True})
        factory.assert_called_once_with(app, 'live')
        sync_assistant(app, {})
        factory.return_value.close.assert_called_once()
        factory.return_value.canvas.destroy.assert_called_once()
        self.assertIsNone(app.assistant)

    def test_key_only_over_https_in_current_enrollment(self):
        from zmala_terminal.experimental.astrid.linux_view import read_key

        config = Mock(cancelled=False, bootstrap={'server_url': 'http://server'})
        with self.assertRaises(PermissionError):
            read_key(config)
        config.request.assert_not_called()
        config.bootstrap['server_url'] = 'https://server'
        config.request.return_value = b'{"key":"sk-example"}'
        self.assertEqual(read_key(config), 'sk-example')
        config.request.assert_called_once_with('/api/device/astrid')
        config.cancelled = True
        with self.assertRaises(PermissionError):
            read_key(config)

    def test_conversation_text_off_by_default_and_cleared_on_disable(self):
        from zmala_terminal.experimental.astrid.view import AssistantView

        scene = Mock(transcript='Bonjour', caption='Salut')
        config = scene.app.model.config = {}
        for visible in (None, True, False):
            if visible is not None:
                config['astrid_captions'] = visible
            scene.show_caption.reset_mock()
            AssistantView.show_conversation(scene, 1080)
            labels = [call.args[1] for call in scene.show_caption.call_args_list]
            self.assertEqual(labels, ['Vous · Bonjour', 'Salut'] if visible else ['', ''])

    def test_caption_setting_controls_status_and_vertical_position(self):
        from zmala_terminal.experimental.astrid.view import AssistantView

        scene = Mock(start_failed=False, demo=False, diagnostic=False, comparison=False, live=False)
        scene.portrait.size = 549
        for captions, centre, state in [(False, 540, 'hidden'), (True, 400, 'normal')]:
            scene.app.model.config = {'astrid_captions': captions}
            scene.canvas.create_text.reset_mock()
            AssistantView.layout(scene, 1920, 1080)
            scene.portrait.place.assert_called_with(960, centre)
            self.assertEqual(scene.canvas.create_text.call_args_list[0].kwargs['state'], state)

    @patch('zmala_terminal.experimental.astrid.assistant_portrait.ImageTk.PhotoImage', new=lambda image: image)
    def test_halo_clips_shoulders_and_stays_fixed_during_breathing(self):
        from PIL import Image
        from zmala_terminal.experimental.astrid.assistant_portrait import PortraitView
        from zmala_terminal.experimental.astrid.motion import Pose

        canvas = Mock()
        canvas.create_image.side_effect = range(5)
        with patch('zmala_terminal.experimental.astrid.assistant_portrait.Portrait') as still:
            still.return_value.box = (0, 0)
            still.return_value.base.return_value = Image.new('RGBA', (549, 549), 'white')
            portrait = PortraitView(canvas, Path(__file__).parent, 549)
            base = portrait.place(960, 540)
            self.assertEqual(base.getpixel((274, 274))[3], 255)
            self.assertEqual(base.getpixel((274, 548))[3], 0)
            self.assertEqual(canvas.create_image.call_args_list[0].args, (960, 540))
            self.assertEqual(canvas.create_image.call_args_list[1].args, (686, 306))
            with patch.object(portrait, 'show'):
                portrait.draw(Pose('rest', 0, 0, 3))
            canvas.move.assert_called_once_with('astrid-figure', 0, -3)
            portrait.close()

    def test_no_research_spinner_or_model_badge_with_hidden_state(self):
        from zmala_terminal.experimental.astrid.research_display import ResearchDisplay

        display = ResearchDisplay.__new__(ResearchDisplay)
        display.canvas = Mock()
        display.canvas.bbox.return_value = None
        display.width = 1920
        display.targets = {}
        display.active = False
        display.sources = ()
        display.note = None
        display.update(Mock(searching=True, sources=(), note=''), 1)
        self.assertFalse(display.active)
        display.canvas.create_text.assert_not_called()
