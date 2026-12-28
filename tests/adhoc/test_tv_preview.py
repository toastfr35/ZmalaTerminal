"""Navigation checks for the non-shipping TV preview."""
import unittest

from tests.support.terminal.tv_navigation import MENU, Navigation, Page
from zmala_terminal.common.model import TerminalModel, State


class PreviewNavigation(unittest.TestCase):
    def setUp(self):
        self.nav = Navigation(TerminalModel())

    def test_disabled_stays_on_family(self):
        self.nav.back()
        self.assertEqual(self.nav.page, Page.FAMILY)
        self.nav.toggle_tv()
        self.nav.open()
        self.nav.toggle_tv()
        self.assertEqual(self.nav.page, Page.FAMILY)

    def test_carousel_order_and_wrap(self):
        self.nav.toggle_tv()
        for page in (Page.CHANNELS, Page.GUIDE, Page.RECORDINGS, Page.FAMILY):
            self.nav.open()
            self.assertEqual(self.nav.page, page)
            self.nav.back()
            self.assertEqual(self.nav.page, Page.HOME)
            self.nav.navigate('right')
        self.assertEqual(self.nav.selection, 0)
        self.nav.navigate('left')
        self.assertEqual(MENU[self.nav.selection], Page.FAMILY)

    def test_guide_tunes_and_returns(self):
        self.nav.toggle_tv()
        self.nav.navigate('right')
        self.nav.open()
        self.nav.navigate('left')
        self.nav.open()
        self.assertEqual(self.nav.channel, 2)
        self.nav.open()
        self.assertEqual(self.nav.page, Page.LIST)
        self.nav.navigate('right')
        self.nav.open()
        self.assertEqual(self.nav.channel, 0)
        self.nav.back()
        self.assertEqual(self.nav.page, Page.GUIDE)

    def test_volume_captures_arrows_and_back(self):
        self.nav.toggle_tv()
        self.nav.open()
        self.nav.navigate('middle')
        for direction, limit in [('left', 0), ('right', 100)]:
            for _ in range(25):
                self.nav.navigate(direction)
            self.assertEqual(self.nav.volume, limit)
        self.nav.navigate('red')
        self.assertEqual(self.nav.channel, 0)
        self.assertEqual(self.nav.page, Page.CHANNELS)

    def test_paused_recording_survives_call(self):
        self.nav.toggle_tv()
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
