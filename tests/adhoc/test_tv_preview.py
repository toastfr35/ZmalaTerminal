"""Navigation checks for the non-shipping TV preview."""
import sys
import unittest
from datetime import datetime, timedelta

from tests.support.terminal.tv_listings import CHANNELS, NOW, header_date, schedule
from tests.support.terminal.tv_navigation import MENU, Navigation, Page
from zmala_terminal.common.model import TerminalModel, State


class PreviewNavigation(unittest.TestCase):
    def setUp(self):
        self.nav = Navigation(TerminalModel())

    def open_schedule(self):
        self.nav.toggle_tv()
        for key in ('green', 'green', 'right', 'green'):
            self.nav.navigate(key)

    def test_channel_options_preserve_the_selected_station(self):
        self.nav.toggle_tv()
        self.nav.open()
        self.nav.move(9)
        for keys in [('red',), ('left', 'red')]:
            self.nav.open()
            self.assertEqual(self.nav.dialog, ('Watch', 'See guide'))
            self.assertEqual(self.nav.programme.station, 'TMC')
            for key in keys:
                self.nav.navigate(key)
            self.assertFalse(self.nav.dialog)
            self.assertEqual(self.nav.row, 9)
            self.assertEqual(self.nav.page, Page.GUIDE)
        self.nav.open()
        self.nav.open()
        self.assertEqual(self.nav.page, Page.LIVE)
        self.assertEqual(self.nav.channel, 9)

    def test_header_spells_out_the_day_and_month(self):
        self.assertEqual(header_date(datetime(2026, 12, 28, 22, 22)), 'lundi 28 décembre   22:22')

    def test_disabled_stays_on_family(self):
        self.nav.back()
        self.assertEqual(self.nav.page, Page.FAMILY)
        self.nav.toggle_tv()
        self.nav.open()
        self.nav.toggle_tv()
        self.assertEqual(self.nav.page, Page.FAMILY)

    def test_carousel_order_and_wrap(self):
        self.nav.toggle_tv()
        for page in (Page.GUIDE, Page.RECORDINGS, Page.FAMILY, Page.POWER):
            self.nav.open()
            self.assertEqual(self.nav.page, page)
            self.nav.back()
            self.assertEqual(self.nav.page, Page.HOME)
            self.nav.navigate('right')
        self.assertEqual(self.nav.selection, 0)
        self.nav.navigate('left')
        self.assertEqual(MENU[self.nav.selection], Page.POWER)

    def test_remaining_minutes_round_up_and_advance_at_the_end(self):
        current, following = schedule(0)[:2]
        moment = current.end-timedelta(seconds=61)
        self.assertEqual(current.duration_label(moment), '+ 2 min')
        self.assertEqual(following.duration_label(moment), '30 min')
        self.assertEqual(current.duration_label(current.end-timedelta(seconds=1)), '+ 1 min')
        self.assertEqual(schedule(0, current.end)[0], following)
        self.assertEqual(following.duration_label(current.end), '+ 30 min')

    def test_rollover_keeps_the_selected_programme_and_expires_booking_dialog(self):
        self.open_schedule()
        self.nav.move(2)
        selected = self.nav.programme
        self.nav.open()
        self.nav.update_clock(NOW+timedelta(minutes=30))
        self.assertEqual(self.nav.slot, 1)
        self.assertEqual(self.nav.programme, selected)
        self.nav.update_clock(selected.start)
        self.assertEqual(self.nav.dialog, ())
        self.assertEqual(self.nav.slot, 0)
        self.nav.open()
        self.assertEqual(self.nav.page, Page.LIVE)

    def test_seven_days_are_contiguous_on_every_channel(self):
        for channel in range(len(CHANNELS)):
            shows = schedule(channel)
            self.assertEqual(shows[0].start, NOW)
            self.assertEqual(shows[-1].end, NOW + timedelta(days=7))
            self.assertTrue(all(a.end == b.start for a, b in zip(shows, shows[1:])))

    def test_day_navigation_and_booking_at_the_end_of_the_week(self):
        self.open_schedule()
        self.nav.jump_day(-1)
        self.assertEqual(self.nav.slot, 0)
        self.nav.jump_day(1)
        self.assertEqual(self.nav.programme.start, NOW+timedelta(days=1))
        self.nav.jump_day(-1)
        self.assertEqual(self.nav.slot, 0)
        for _ in range(7):
            self.nav.jump_day(1)
        self.nav.move(1)
        self.assertEqual(self.nav.programme, schedule(0)[-1])
        self.nav.open()
        self.nav.open()
        self.assertEqual(self.nav.recordings[0], schedule(0)[-1])

    def test_guide_tunes_and_returns(self):
        self.nav.toggle_tv()
        self.nav.open()
        self.nav.navigate('left')
        self.nav.open()
        self.nav.move(1)
        self.nav.open()
        self.assertEqual(self.nav.page, Page.PROGRAMMES)
        self.nav.open()
        self.assertEqual(self.nav.page, Page.LIVE)
        self.assertEqual(self.nav.channel, len(CHANNELS)-1)
        self.nav.back()
        self.assertEqual(self.nav.page, Page.HOME)
        self.assertEqual(self.nav.row, len(CHANNELS)-1)

    def test_back_from_record_dialog_preserves_programme_without_recording(self):
        self.open_schedule()
        self.nav.move(1)
        selected = self.nav.programme
        self.nav.open()
        self.assertEqual(self.nav.dialog, ('Record', 'Skip'))
        self.nav.navigate('right')
        self.nav.navigate('green')
        self.assertEqual(self.nav.dialog, ())
        self.assertEqual(self.nav.programme, selected)
        self.assertNotIn(selected, self.nav.recordings)

    def test_guide_defaults_to_keeping_a_booking_and_can_cancel_it(self):
        self.open_schedule()
        self.nav.move(1)
        show = self.nav.programme
        self.nav.open()
        self.nav.open()
        for key in ('red', 'green'):
            self.nav.open()
            self.assertEqual(self.nav.dialog[self.nav.choice], 'Keep recording')
            self.nav.navigate(key)
            self.assertIn(show, self.nav.recordings)
        self.nav.open()
        self.nav.move(-1)
        self.nav.open()
        self.assertNotIn(show, self.nav.recordings)
        self.assertEqual(self.nav.programme, show)

    def test_schedule_and_cancel_in_library(self):
        self.open_schedule()
        self.nav.move(1)
        show = self.nav.programme
        self.nav.open()
        self.assertNotIn(show, self.nav.recordings)
        self.nav.open()
        self.assertIn(show, self.nav.recordings)
        times = [entry.start for entry in self.nav.recordings]
        self.assertEqual(times, sorted(times, reverse=True))
        self.nav.open()
        self.assertEqual(self.nav.dialog, ('Cancel recording', 'Keep recording'))
        self.nav.back()
        self.nav.back()
        self.nav.back()
        self.nav.move(1)
        self.nav.open()
        self.assertEqual(self.nav.programme, show)
        self.nav.open()
        self.nav.move(1)
        self.nav.open()
        self.assertNotIn(show, self.nav.recordings)

    def test_delete_requires_confirmation_and_empty_list_is_safe(self):
        self.nav.toggle_tv()
        self.nav.move(1)
        self.nav.open()
        self.nav.recordings = self.nav.recordings[-1:]
        self.nav.open()
        self.nav.move(1)
        self.nav.open()
        self.nav.back()
        self.assertEqual(len(self.nav.recordings), 1)
        for key in ('green', 'right', 'green', 'right', 'green', 'right', 'green'):
            self.nav.navigate(key)
        self.assertEqual(self.nav.recordings, [])
        self.assertEqual(self.nav.dialog, ())

    def test_live_returns_home_and_guide_remembers_channel(self):
        for key in ('green', 'red'):
            with self.subTest(key=key):
                nav = Navigation(TerminalModel())
                nav.toggle_tv()
                for _ in range(3):
                    nav.navigate('green')
                self.assertEqual(nav.page, Page.LIVE)
                nav.move(1)
                nav.navigate(key)
                self.assertEqual(nav.page, Page.HOME)
                nav.open()
                self.assertEqual(nav.page, Page.GUIDE)
                self.assertEqual(nav.row, 1)

    def test_volume_captures_arrows_and_back(self):
        self.nav.toggle_tv()
        self.nav.open()
        self.nav.open()
        self.nav.open()
        self.nav.navigate('middle')
        for direction, limit in [('left', 0), ('right', 100)]:
            for _ in range(25):
                self.nav.navigate(direction)
            self.assertEqual(self.nav.volume.percent, limit)
        self.nav.navigate('red')
        self.assertEqual(self.nav.channel, 0)
        self.assertEqual(self.nav.page, Page.LIVE)
        self.assertFalse(self.nav.adjusting)

    def test_in_progress_recording_requires_confirmation_to_stop(self):
        self.nav.toggle_tv()
        self.nav.move(1)
        self.nav.open()
        self.nav.move(1)
        show = self.nav.programme
        self.assertTrue(show.on_air(self.nav.moment))
        self.nav.open()
        self.assertEqual(self.nav.dialog, ('Stop',))
        self.nav.open()
        self.nav.back()
        self.assertIn(show, self.nav.recordings)
        self.nav.open()
        self.nav.open()
        self.nav.move(1)
        self.nav.open()
        self.assertNotIn(show, self.nav.recordings)

    def test_paused_recording_survives_call(self):
        self.nav.toggle_tv()
        self.nav.move(1)
        self.nav.open()
        self.nav.move(2)
        self.nav.open()
        self.nav.open()
        self.nav.open()
        self.nav.model.state = State.RINGING
        self.nav.toggle_tv()
        self.nav.model.ended()
        self.assertTrue(self.nav.paused)
        self.assertEqual(self.nav.page, Page.PLAYER)
        self.nav.back()
        self.assertEqual(self.nav.page, Page.RECORDINGS)


@unittest.skipUnless(sys.platform == 'win32', 'Windows Tk preview')
class SettingsAccess(unittest.TestCase):
    def test_pointer_toggles_call_volume_without_changing_guide_selection(self):
        from types import SimpleNamespace
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import terminal_fixture

        with terminal_fixture() as (app, _):
            preview = Preview(app, presenter=True)
            preview.press('green')
            pointer = SimpleNamespace(keysym='space')
            preview.key(pointer)
            preview.key(pointer)
            preview.release_blocked(pointer)
            preview.press('right')
            canvas = app.volume_control.canvas
            self.assertEqual(canvas.itemcget('volume-level', 'text'), '55%')
            self.assertEqual(preview.nav.row, 0)
            preview.press('green')
            self.assertTrue(preview.nav.adjusting)
            preview.press('red')
            self.assertFalse(canvas.place_info())
            self.assertEqual(preview.nav.page, Page.GUIDE)
            preview.press('middle')
            preview.press('middle')
            self.assertFalse(canvas.place_info())

    def test_presenter_buttons_follow_focus_and_ignore_unrelated_reports(self):
        from unittest.mock import Mock, patch
        from tests.support.terminal.tv_presenter import PresenterButtons
        root = Mock()
        device = Mock()
        device.read.side_effect = [
            [4, 63, 1, 0, 0, 0, 0, 0], [4, 63, 0, 0, 0, 0, 0, 0],
            [4, 62, 1, 0, 0, 0, 0, 0], [4, 62, 0, 0, 0, 0, 0, 0],
            [4, 61, 1, 0, 0, 0, 0, 0], [4, 61, 0, 0, 0, 0, 0, 0],
            [4, 60, 1, 0, 0, 0, 0, 0], [], [4, 63, 1, 0, 0, 0, 0, 0], []]
        with patch('tests.support.terminal.tv_presenter.open_presenter', return_value=device):
            buttons = PresenterButtons(root)
            root.focus_displayof.return_value = None
            buttons.poll()
            buttons.close()
        self.assertEqual([call.args[0] for call in root.event_generate.call_args_list],
                         [f'<Key{edge}-{key}>' for key in ('Return', 'Escape', 'space')
                          for edge in ('Press', 'Release')])
        device.close.assert_called_once()

    def test_presenter_taps_holds_and_focus_loss(self):
        from types import SimpleNamespace
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import terminal_fixture

        with terminal_fixture() as (app, _):
            preview = Preview(app, presenter=True)

            def slide(key, held=False):
                event = SimpleNamespace(keysym=key)
                preview.key(event)
                if held:
                    preview.slide_started[key] -= 1
                    preview.key(event)
                preview.release_blocked(event)

            slide('Next')
            self.assertEqual(preview.nav.selection, 1)
            slide('Prior')
            slide('Next', held=True)
            self.assertEqual(preview.nav.page, Page.GUIDE)
            slide('Right')
            self.assertEqual(preview.nav.row, 1)
            slide('Right', held=True)
            self.assertTrue(preview.nav.dialog)
            slide('Left', held=True)
            self.assertFalse(preview.nav.dialog)
            event = SimpleNamespace(keysym='Next')
            preview.key(event)
            preview.focus_lost(event)
            preview.release_blocked(event)
            self.assertEqual(preview.nav.row, 1)
            slide('Prior', held=True)
            self.assertEqual(preview.nav.page, Page.HOME)

    def test_hold_edit_and_return(self):
        from types import SimpleNamespace
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import pump, terminal_fixture

        with terminal_fixture() as (app, _):
            preview = Preview(app)
            preview.press('right')
            escape = SimpleNamespace(keysym='Escape')
            hold = app.settings_hold
            for direction, count in [('right', 5), ('left', 3)]:
                preview.key(escape)
                hold.started -= hold.HOLD_SECONDS
                preview.key(escape)
                preview.release_escape(escape)
                self.assertTrue(app.settings_open)
                draft = app.settings_draft
                for _ in range(draft.fields_order.index('carousel_portraits')):
                    preview.press('right')
                preview.press('green')
                preview.press(direction)
                preview.press('green')
                pump(app, lambda: not draft.busy)
                preview.press('red')
                preview.press('green')
                self.assertFalse(app.settings_open)
                self.assertEqual(preview.nav.selection, 1)
                self.assertEqual(app.model.config['carousel_portraits'], count)
                self.assertEqual(len(preview.images), 4)

    def test_channel_dialog_draws_logo_and_moves_green_focus(self):
        from tests.support.terminal.tv_preview import Preview, SELECTED_ACTION
        from tests.support.terminal.ui_fixture import terminal_fixture

        with terminal_fixture() as (app, _):
            preview = Preview(app)
            preview.press('green')
            preview.press('right')
            preview.press('green')
            canvas = preview.canvas
            for index in (0, 1, 0):
                self.assertEqual(len(preview.images), 9)
                frame, *buttons = canvas.find_withtag('card-frame')
                self.assertEqual(len(buttons), 3)
                selected = next(photo for (_, _, fill, active), photo in preview.frames.items()
                                if active and fill == SELECTED_ACTION)
                self.assertEqual(canvas.itemcget(buttons[index], 'image'), str(selected))
                preview.press('right')

    def test_recording_marker_and_dialog_actions(self):
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import terminal_fixture

        with terminal_fixture() as (app, _):
            preview = Preview(app)
            canvas = preview.canvas
            for key in ('green', 'green', 'right', 'green', 'right', 'green'):
                preview.press(key)
            self.assertEqual(len(preview.images), 1)
            self.assertEqual(preview.nav.dialog, ('Record', 'Skip'))
            preview.press('green')
            marker, = canvas.find_withtag('recording-marker')
            self.assertEqual(canvas.type(marker), 'image')
            self.assertLess(canvas.bbox(marker)[2], preview.w*.956)
            preview.press('green')
            self.assertEqual(len(preview.images), 1)
            self.assertEqual(preview.nav.dialog, ('Cancel recording', 'Keep recording'))
            preview.press('left')
            preview.press('green')
            self.assertFalse(canvas.find_withtag('recording-marker'))

    def test_visible_card_counts(self):
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import terminal_fixture

        with terminal_fixture() as (app, _):
            preview = Preview(app)
            def centres():
                return [preview.canvas.coords(item) for item in preview.canvas.find_all()
                        if preview.canvas.type(item) == 'image' and not preview.canvas.gettags(item)]
            self.assertTrue(preview.canvas.find_withtag('linen'))
            home = centres()
            preview.press('left')
            self.assertEqual(centres(), home)
            preview.press('right')
            preview.press('green')
            self.assertEqual(len(home), 4)
            self.assertEqual(preview.nav.page, Page.GUIDE)
            preview.press('green')
            labels = {preview.canvas.itemcget(item, 'text') for item in preview.canvas.find_all()
                      if preview.canvas.type(item) == 'text'}
            self.assertTrue({'Regarder', 'Voir le guide', 'Retour'} <= labels)
            preview.press('right')
            preview.press('green')
            self.assertEqual(len(preview.canvas.find_withtag('guide-row')), 13)
            self.assertTrue(preview.clock.cget('image'))
            app.root.geometry('900x620')
            app.root.update_idletasks()
            preview.nav.update_clock(NOW)
            preview.draw()
            remaining = next(item for item in preview.canvas.find_all()
                             if preview.canvas.type(item) == 'text'
                             and preview.canvas.itemcget(item, 'text') == '+ 30 min')
            left, _, right, _ = preview.canvas.bbox(remaining)
            self.assertGreater(left, .327*preview.w)
            self.assertLess(right, .457*preview.w)
            preview.clock.configure(text='mercredi 30 septembre   23:59')
            app.root.update_idletasks()
            self.assertEqual(preview.clock.winfo_width(), preview.clock.winfo_reqwidth())
            self.assertLess(preview.clock.winfo_width(), app.connectivity.winfo_x())
            self.assertEqual(len(preview.canvas.find_withtag('guide-divider')),
                             2*len(preview.canvas.find_withtag('guide-row')))
            self.assertEqual([preview.canvas.itemcget(item, 'text')
                              for item in preview.canvas.find_withtag('guide-heading')],
                             ['Jour', 'Début', 'Durée', 'Titre'])
            self.assertEqual(preview.canvas.itemcget('guide-thumb', 'capstyle'), 'round')
            preview.press('red')
            self.assertFalse(preview.clock.cget('image'))

    def test_eight_numbered_guide_rows_track_the_visible_range(self):
        from tests.support.terminal.tv_preview import NIGHT, Preview
        from tests.support.terminal.ui_fixture import pump, terminal_fixture

        with terminal_fixture() as (app, _):
            preview = Preview(app)
            preview.press('green')
            canvas = preview.canvas
            pump(app)
            rows = len(canvas.find_withtag('guide-row'))
            self.assertEqual(rows, 8)

            def numbers():
                return [canvas.itemcget(item, 'text') for item in canvas.find_all()
                        if canvas.type(item) == 'text' and canvas.coords(item)[0] < .085*preview.w]

            self.assertEqual(numbers(), [str(i) for i in range(1, 9)])

            def row_colours():
                return [canvas.itemcget(row, 'fill') for row in canvas.find_withtag('guide-row')]

            initial = row_colours()
            self.assertEqual(len(set(initial)), 2)
            self.assertEqual(initial[:-2], initial[2:])
            for _ in range(rows//2+1):
                preview.press('right')
            self.assertEqual(row_colours()[:-1], initial[1:])
            for _ in range(rows//2+1):
                preview.press('left')
            self.assertEqual(len(preview.images), rows)
            dividers = canvas.find_withtag('guide-divider')
            self.assertEqual(len(dividers), rows*3)
            self.assertTrue(all(canvas.itemcget(item, 'fill') == NIGHT for item in dividers))
            text = {canvas.itemcget(item, 'text') for item in canvas.find_all() if canvas.type(item) == 'text'}
            self.assertFalse(text.intersection(name for name, _, _ in CHANNELS))
            self.assertNotIn('Guide TV', text)
            self.assertEqual(canvas.itemcget('guide-track', 'capstyle'), 'round')
            self.assertEqual(canvas.coords('guide-thumb')[1], canvas.coords('guide-track')[1])
            preview.press('left')
            self.assertAlmostEqual(canvas.coords('guide-thumb')[3], canvas.coords('guide-track')[3])
            app.root.geometry('900x620')
            pump(app)
            self.assertEqual(len(canvas.find_withtag('guide-row')), rows)
            self.assertEqual(numbers(), [str(i) for i in range(14, 22)])
            preview.press('green')
            preview.press('right')
            preview.press('green')
            self.assertEqual(preview.nav.programme.station, CHANNELS[-1][0])
            app.root.geometry('1920x1080')
            pump(app)
            for heading in canvas.find_withtag('guide-heading'):
                self.assertGreaterEqual(canvas.bbox(heading)[1], 72)
                self.assertLessEqual(canvas.bbox(heading)[3], 116)

    def test_deletion_dialog_names_both_outcomes(self):
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import terminal_fixture

        with terminal_fixture() as (app, _):
            preview = Preview(app)
            for key in ('right', 'green', 'right', 'right', 'green', 'right', 'green'):
                preview.press(key)
            canvas = preview.canvas
            labels = [canvas.itemcget(item, 'text') for item in canvas.find_all() if canvas.type(item) == 'text']
            self.assertEqual(labels[-3:], ['Conserver', 'Supprimer', 'Retour'])
            self.assertEqual(preview.nav.choice, 0)

    def test_recording_colours_remain_visible_on_selection(self):
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import terminal_fixture
        with terminal_fixture() as (app, _):
            preview = Preview(app)
            preview.nav.update_clock(NOW)
            preview.press('right')
            preview.press('green')
            for _ in range(3):
                canvas = preview.canvas
                rows = canvas.find_withtag('recording-row')
                self.assertEqual(len(rows), len(preview.images))
                titles = canvas.find_withtag('recording-title')
                self.assertEqual(len(titles), len(rows))
                for title in titles:
                    left, _, right, _ = canvas.bbox(title)
                    self.assertGreater(left, .285*preview.w)
                    self.assertLess(right, .815*preview.w)
                self.assertEqual(len({canvas.itemcget(row, 'fill') for row in rows}), 3)
                preview.press('right')

    def test_visible_days_are_merged_and_centred_when_scrolling(self):
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import terminal_fixture
        with terminal_fixture() as (app, _):
            preview = Preview(app)
            for key in ('green', 'green', 'right', 'green'):
                preview.press(key)
            canvas = preview.canvas
            self.assertGreaterEqual(int(preview.clock.cget('padx')), 24)
            preview.press('right')
            first, second = canvas.find_withtag('guide-row')[:2]
            self.assertEqual(canvas.itemcget(first, 'fill'), '#16483f')
            self.assertNotEqual(canvas.itemcget(second, 'outline'), '')
            for slot in (0, 9, 21, 50):
                preview.nav.slot = slot
                preview.draw()
                labels = canvas.find_withtag('day-label')
                cells = canvas.find_withtag('day-cell')
                self.assertEqual(len(labels), len({canvas.itemcget(i, 'text') for i in labels}))
                self.assertGreater(len(labels), 0)
                for label, cell in zip(labels, cells, strict=True):
                    _, top, _, bottom = canvas.coords(cell)
                    self.assertAlmostEqual(canvas.coords(label)[1], (top+bottom)/2)

    def test_french_header_and_logos(self):
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import pump, terminal_fixture

        with terminal_fixture() as (app, _):
            preview = Preview(app)
            self.assertEqual(app.language, 'fr')
            self.assertEqual(len(preview.logos), len(CHANNELS))
            self.assertTrue(all(logo.getbbox() for logo in preview.logos))
            for key in ('green', 'green', 'green', 'incoming', 'red', 'red',
                        'green', 'green', 'right', 'green'):
                preview.press(key)
                pump(app)
                self.assertTrue(app.connectivity.winfo_ismapped())
                if app.model.state == State.HOME and preview.nav.page == Page.LIVE:
                    self.assertTrue(app.root.attributes('-fullscreen'))
                    self.assertFalse(preview.clock.winfo_ismapped())
                    self.assertEqual([preview.canvas.type(item) for item in preview.canvas.find_all()],
                                     ['image', 'polygon'])
                elif key != 'incoming':
                    self.assertFalse(app.root.attributes('-fullscreen'))
                    self.assertTrue(preview.clock.winfo_ismapped())
                    self.assertIn(':', preview.clock.cget('text'))
                    self.assertTrue(preview.canvas.find_withtag('status-strip'))

    def test_standby_consumes_early_and_held_keys_then_wakes_on_channels(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import terminal_fixture

        with terminal_fixture() as (app, _):
            commands = []
            preview = Preview(app, commands.append)
            preview.press('left')
            enter = SimpleNamespace(keysym='Return')
            arrow = SimpleNamespace(keysym='Right')
            preview.key(enter)
            self.assertEqual(preview.nav.page, Page.POWER)
            with patch('time.monotonic', return_value=preview.wake_after-.01):
                preview.key(arrow)
            with patch('time.monotonic', return_value=preview.wake_after):
                preview.key(arrow)
                preview.key(enter)
                self.assertEqual(commands, ['standby'])
                preview.release_enter(enter)
                preview.release_blocked(arrow)
                preview.key(arrow)
                preview.key(arrow)
            self.assertEqual(commands, ['standby', 'wake'])
            self.assertEqual(preview.nav.page, Page.HOME)
            self.assertEqual(MENU[preview.nav.selection], Page.GUIDE)

    def test_call_interrupts_hold(self):
        from types import SimpleNamespace
        from tests.support.terminal.tv_preview import Preview
        from tests.support.terminal.ui_fixture import terminal_fixture

        with terminal_fixture() as (app, _):
            preview = Preview(app)
            escape = SimpleNamespace(keysym='Escape')
            preview.key(escape)
            preview.press('incoming')
            preview.release_escape(escape)
            self.assertIsNone(app.settings_hold.started)
            self.assertEqual(app.model.state, State.RINGING)


class HdmiPowerTest(unittest.TestCase):
    def test_only_directed_tv_power_and_source_commands(self):
        from unittest.mock import Mock, call
        from tests.support.terminal.tv_power import HdmiPower

        transport = Mock(address='1.0.0.0')
        power = HdmiPower(transport)
        power.standby()
        power.wake()
        self.assertEqual(transport.run.call_args_list, [
            call(power.cancel, '--to', '0', '--standby'),
            call(power.cancel, '--to', '0', '--image-view-on'),
            call(power.cancel, '--active-source', 'phys-addr=1.0.0.0'),
        ])
