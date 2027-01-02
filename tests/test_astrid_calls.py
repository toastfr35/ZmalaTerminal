"""Native Calls carousel with the optional local Astrid contact."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from zmala_terminal.common.carousel import call_entries, TV_CARD
from zmala_terminal.common.input_control import InputControl
from zmala_terminal.common.model import State, TerminalModel
from zmala_terminal.common.ui.television import TelevisionView
from zmala_terminal.experimental.astrid.contact import AssistantContact


def request(sender='bob', target='me', status='pending'):
    return {'id': 'req', 'from': sender, 'to': target, 'status': status}


class CallsTests(unittest.TestCase):
    def setUp(self):
        app = self.app = InputControl()
        app.model = TerminalModel()
        app.model.configure(
            {
                'sip': {'username': 'me', 'domain': 'example.test'},
                'contacts': [
                    {'id': name, 'name': name, 'can_call': True, 'can_receive': True, 'online': True}
                    for name in ('alice', 'bob')
                ],
            }
        )
        app.settings_open = False
        app.setup_stage = app.television = app.carousel_motion = app.callback_alert = None
        app.assistant = AssistantContact(app)
        app.assistant.enter = Mock()
        app.render = app.assistant.sync_calls
        app.render_selection = app.render
        app.missed_calls_store = Mock()
        app.action = Mock()
        app.engine = Mock(registered=True)
        app.contact_online = Mock(return_value=True)
        self.press = app._press_action

    def selected(self):
        entries, index = call_entries(self.app)
        return entries[index]

    def enable_tv(self):
        view = self.app.television = TelevisionView.__new__(TelevisionView)
        view.app, view.tv, view.tick = self.app, SimpleNamespace(enabled=True), Mock()
        view.tv_selected, view.page, view.card = False, 'home', 2
        view.go('family')
        self.app.render()
        return view

    def test_astrid_is_first_but_never_dialled(self):
        self.app.render()
        self.assertEqual([p['name'] for p in call_entries(self.app)[0]], ['Astrid', 'alice', 'bob'])
        self.assertIs(self.selected(), self.app.assistant.card)
        self.press('right')
        self.assertEqual(self.selected()['id'], 'alice')
        self.app.render()
        self.assertEqual(self.selected()['id'], 'alice')
        self.press('left')
        self.press('green')
        self.app.assistant.enter.assert_called_once()
        self.app.action.assert_not_called()
        self.assertIsNone(self.app.carousel_motion)
        self.assertEqual(len(self.app.model.contacts), 2)

    def test_pending_incoming_request_opens_on_the_right_person(self):
        self.app.model.config['callbacks'] = [request()]
        self.app.render()
        self.assertEqual(self.selected()['id'], 'bob')
        self.press('green')
        self.assertEqual(self.app.model.state, State.CONFIRMING)
        self.assertEqual(self.app.model.contact['id'], 'bob')
        self.app.assistant.enter.assert_not_called()

    def test_outgoing_completed_and_hidden_requests_do_not_take_priority(self):
        self.app.model.config['callbacks'] = [
            request('me', 'bob'),
            request(status='completed'),
            request('unknown'),
            request('bob', 'other'),
        ]
        self.app.render()
        self.press('red')
        self.assertIs(self.selected(), self.app.assistant.card)
        self.assertEqual(self.app.model.state, State.HOME)

    def test_reopening_from_tv_honours_changes_without_hijacking_arrow_navigation(self):
        tv = self.enable_tv()
        self.press('left')
        self.assertIs(self.selected(), TV_CARD)
        self.press('green')
        self.assertEqual(tv.page, 'home')
        self.app.model.config['callbacks'] = [request()]
        tv.go('family')
        self.app.render()
        self.assertEqual(self.selected()['id'], 'bob')
        self.press('left')
        self.assertEqual(self.selected()['id'], 'alice')
        self.press('red')
        self.app.model.config['callbacks'] = []
        tv.go('family')
        self.app.render()
        self.assertIs(self.selected(), self.app.assistant.card)

    def test_no_people_can_still_start_astrid_and_return_to_tv(self):
        self.app.model.config['contacts'] = []
        tv = self.enable_tv()
        self.press('green')
        self.app.assistant.enter.assert_called_once()
        self.press('right')
        self.press('green')
        self.assertEqual(tv.page, 'home')

    def test_ready_alert_selects_person_even_when_astrid_was_selected(self):
        self.app.render()
        self.app.model.index = 1
        self.app.callback_alert = ('bob', 100)
        self.app.render()
        self.assertEqual(self.selected()['id'], 'bob')
        self.press('green')
        self.assertEqual(self.app.model.contact['id'], 'bob')

    def test_late_callback_refresh_yields_to_explicit_selection(self):
        self.app.render()
        self.app.model.config['callbacks'] = [request()]
        self.app.render()
        self.assertEqual(self.selected()['id'], 'bob')
        self.press('left')
        self.app.render()
        self.assertEqual(self.selected()['id'], 'alice')
        self.app.model.config['callbacks'] = []
        self.app.render()
        self.assertEqual(self.selected()['id'], 'alice')

    def test_first_requester_in_contacts_wins_and_remains_navigable(self):
        self.app.model.config['callbacks'] = [request(), request('alice')]
        self.app.render()
        self.assertEqual(self.selected()['id'], 'alice')
        self.press('left')
        self.app.render()
        self.assertIs(self.selected(), self.app.assistant.card)
        self.press('left')
        self.assertEqual(self.selected()['id'], 'bob')

    def test_only_an_authorized_call_interrupts_astrid_before_ring(self):
        from zmala_terminal.common.call_control import CallControl

        app = self.app
        app.root = Mock()
        app.assistant.session = Mock()
        app.assistant.dismiss = Mock()
        app.engine.hold_call.side_effect = lambda call: app.assistant.dismiss.assert_called_once()
        CallControl.call_event(app, 1, 1, 'unknown', 'example.test')
        app.assistant.dismiss.assert_not_called()
        CallControl.call_event(app, 2, 1, 'alice', 'example.test')
        self.assertEqual(app.model.state, State.RINGING)
        app.assistant.dismiss.assert_called_once()
