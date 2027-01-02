"""Radio favourites, display timeout and Astrid's local playback handoff."""

from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch
from dataclasses import asdict
import socket

from zmala_terminal.common.input_control import InputControl
from zmala_terminal.common.model import State
from zmala_terminal.common.radio import Station, stations_from, public_connect
from zmala_terminal.common.radio_titles import current_title, UNKNOWN
from zmala_terminal.common.settings_control import SettingsControl
from zmala_terminal.common.ui.radio import RadioHub
from zmala_terminal.experimental.astrid.tv_display import TVDisplay
from zmala_terminal.experimental.astrid.tv_tools import TVTools


class Controller(InputControl, SettingsControl):
    pass


class RadioTest(TestCase):
    def setUp(self):
        app = self.app = Controller()
        app.model = NS(state=State.HOME, config={})
        app.settings_open = False
        app.settings_hold = NS(started=None)
        app.setup_stage = None
        app.keys_down = set()
        app.last_key = {}
        app.key_release_jobs = {}
        app.pointer_serial = 0
        app.volume_control = Mock(active=False)
        app.remote_setup_blocked = lambda: False
        app.tv_control = Mock()
        app.action_sounds = Mock()
        app.render = Mock()
        view = self.view = app.television = RadioHub.__new__(RadioHub)
        view.app = app
        view.tv = NS(enabled=True, visible=[])
        view.radio = Mock(status="En direct", overlay=False, volume=25)
        view.playing_since = None
        view.blank = view.tuner_present = False
        view.page = "listen"
        view.card = 1
        view.index = view.last_station = 0
        view.presets = tuple(
            Station(str(i), f"France {i}", "France", "https://example.org/" + str(i))
            for i in range(1, 13)
        )
        view.tick = Mock()
        view.clear_title_scroll = Mock()
        self.tools = TVTools(view.tv, lambda: view.presets)

    def test_only_real_playback_counts_and_a_station_change_restarts_timeout(self):
        v = self.view
        v.radio.status = "Connexion…"
        v.update_screen(0)
        v.radio.status = "En direct"
        v.update_screen(42)
        v.update_screen(71.99)
        self.assertFalse(v.blank)
        v.press("right")
        v.update_screen(72)
        self.assertFalse(v.blank)
        v.update_screen(102)
        self.assertTrue(v.blank)

    def test_held_wake_key_never_triggers_feedback_volume_settings_or_navigation(self):
        for button in ("left", "right", "green", "red", "pointer"):
            with self.subTest(button=button):
                a = self.app
                a.television.blank = True
                if button == "pointer":
                    a.pointer_button(True)
                    a.pointer_button(True)
                    a.pointer_button(False)
                    a.volume_control.pointer.assert_called_once_with(False)
                else:
                    a.keypress(button)
                    a.keypress(button)
                    a.keyrelease(button)
                self.assertFalse(a.television.blank)
                self.assertEqual(a.television.index, 0)
                self.assertEqual(a.television.page, "listen")
                a.tv_control.handle_button.assert_not_called()
                a.action_sounds.play.assert_not_called()
                a.television.radio.play.assert_not_called()
                a.television.radio.stop.assert_not_called()

    def test_station_identity_survives_reordering_and_removal_stops_sound(self):
        v = self.view
        items = v.presets
        v.update_stations(items[::-1])
        self.assertEqual(v.index, 11)
        v.radio.stop.assert_not_called()
        v.update_stations(items[1:])
        v.radio.stop.assert_called_once()
        self.assertEqual(v.page, "radio")
        v.update_stations(())
        self.assertEqual(v.page, "home")
        self.assertNotIn("radio", v.rows())

    def test_limit_and_no_private_destinations(self):
        entries = [asdict(s) for s in self.view.presets]
        self.assertEqual(
            len(
                stations_from(
                    {"radio_stations": entries + [dict(entries[0], key="extra")]}
                )
            ),
            12,
        )
        with (
            patch.object(
                socket,
                "getaddrinfo",
                return_value=[(2, 1, 6, "", ("192.168.1.1", 443))],
            ),
            patch.object(socket, "socket") as sock,
        ):
            with self.assertRaises(OSError):
                public_connect(("example.org", 443), 1, None)
            sock.assert_not_called()

    def test_metadata_ignores_old_tracks_and_prefers_current_song(self):
        schedule = {
            "steps": {
                "show": dict(start=10, end=20, title="Show"),
                "track": dict(
                    start=10, end=14, title="Song", authors="Artist", embedType="song"
                ),
            }
        }
        self.assertEqual(current_title(schedule, 12), "Artist – Song")
        self.assertEqual(current_title(schedule, 14), "Show")
        self.assertEqual(current_title(schedule, 20), UNKNOWN)

    def test_ambiguous_choice_and_radio_titles_are_not_tv_shows(self):
        tools = self.tools
        tools.execute(dict(action="ecouter", chaine="France"), 1, "")
        self.assertIsNone(tools.pending)
        tools.radio_titles = {"1": "Le journal"}
        results = tools.execute(dict(action="radio_direct"), 1, "")["resultats"]
        self.assertEqual(len(results), 12)
        self.assertEqual(results[0]["en_direct"], "Le journal")
        self.assertEqual(results[1]["en_direct"], UNKNOWN)
        self.assertNotIn("https", str(results))
        scene = NS(app=self.app, session=NS(last_user=2), dismiss=Mock(), canvas=Mock())
        display = TVDisplay(scene, tools, 1920, 1080)
        display.input("left")
        self.assertEqual(tools.page, 3)
        display.input("green")
        self.assertTrue(display.poll_playback())
        self.view.radio.play.assert_called_once_with(self.view.presets[11])
        scene.dismiss.assert_called_once()

    def test_direct_voice_choice_rechecks_favourites(self):
        tools = self.tools
        tools.execute(dict(action="ecouter", chaine="France 4"), 1, "")
        self.assertEqual(tools.pending[1].identity, "4")
        self.view.presets = ()
        play = Mock()
        tools.commit(play)
        play.assert_not_called()
