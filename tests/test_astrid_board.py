"""Exercise the native blackboard without a live account, audio or a display."""

import json
import unittest
from unittest.mock import Mock

from zmala_terminal.experimental.astrid.blackboard import Blackboard, configure_board
from zmala_terminal.experimental.astrid.chalk import Slate, weather_icon
from zmala_terminal.experimental.astrid.session import LiveConversation, start_event
from zmala_terminal.experimental.astrid.view import AssistantView


def document(layout='liste', rows=('250 g|de farine', '3|œufs')):
    return json.dumps(
        {
            'action': 'ecrire',
            'titre': 'Crêpes',
            'precision': 'Pour quatre personnes',
            'pages': [
                {'format': layout, 'rubrique': 'Ingrédients', 'lignes': rows},
                {'format': 'etapes', 'rubrique': 'Préparation', 'lignes': ['Mélangez la pâte.']},
            ],
        }
    )


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.board = Blackboard()
        self.board.dispatch(document())

    def test_voice_and_buttons_share_the_same_page(self):
        self.assertTrue(self.board.input('left'))
        self.assertEqual(self.board.state.index, 0)
        self.assertTrue(self.board.input('right'))
        self.assertEqual(self.board.state.index, 1)
        self.assertTrue(self.board.input('green'))
        self.assertFalse(self.board.state.visible)
        self.assertFalse(self.board.input('right'))
        result = self.board.dispatch('{"action":"revoir"}')
        self.assertEqual(result['rubrique'], 'Préparation')
        self.assertEqual(self.board.dispatch('{"action":"precedente"}')['page'], 1)
        self.board.dispatch('{"action":"effacer"}')
        self.assertFalse(self.board.state.pages)
        self.assertFalse(self.board.input('red'))

    def test_invalid_content_cannot_replace_visible_page(self):
        original = self.board.state
        for value in (
            None,
            '{',
            'null',
            '{}',
            document(rows=['x'] * 6),
            document(rows=['x' * 1000]),
            document(rows=[None]),
            document('svg'),
            '{"action":"page","numero":-1}',
        ):
            self.board.dispatch(value)
            self.assertIs(original, self.board.state)

    def test_pages_render_for_each_layout(self):
        for layout, rows in [
            ('meteo', ['Lundi|Pluie|7°|3°', 'Mardi|Soleil|10°|5°']),
            ('chronologie', ['1945|Une date'] * 5),
            ('liste', ['50 cl|de lait']),
            ('etapes', ['Fouettez les œufs.']),
        ]:
            self.board.dispatch(document(layout, rows))
            self.assertEqual(self.board.state.pages[0].layout, layout)
            if layout == 'chronologie':
                self.assertEqual(len(self.board.state.pages), 3)
            slate = Slate((750, 432))
            bands = slate.render(self.board.state)
            self.assertEqual(bands[-1], 432)
            self.assertEqual(bands, sorted(set(bands)))
        self.assertEqual(weather_icon('Éclaircies'), 'showers')
        self.assertEqual(weather_icon('inconnu'), '')

    def test_preserve_tv_confirmation_and_recentre_once(self):
        scene = Mock(portrait_offset=0)
        scene.board_display.board = self.board
        scene.tv_display.tools.pending = None
        AssistantView.update_panels(scene, 1920)
        self.assertEqual(scene.portrait_offset, -576)
        self.assertIsNone(scene.tv_display.tools.panel)
        scene.tv_display.tools.pending = object()
        scene.tv_display.tools.panel = 'confirmation'
        AssistantView.update_panels(scene, 1920)
        self.assertFalse(self.board.state.visible)
        self.assertEqual(scene.tv_display.tools.panel, 'confirmation')
        scene.tv_display.tools.panel = None
        AssistantView.update_panels(scene, 1920)
        AssistantView.update_panels(scene, 1920)
        self.assertEqual(scene.portrait_offset, 0)
        self.assertEqual(scene.canvas.move.call_count, 4)


class BoardSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_replies_once_and_ignores_retired_turns(self):
        event = start_event()
        configure_board(event)
        tools = event['session']['delegation']['responses']['tools']
        self.assertEqual([t['type'] for t in tools], ['web_search', 'function'])
        self.assertEqual(tools[1]['name'], 'tableau')
        session = LiveConversation(Mock(), Mock(), Mock())
        session.research.begin('current')
        item = dict(type='function_call', name='tableau', arguments=document(), call_id='call')

        class Socket:
            sent = []

            async def __aiter__(self):
                for turn in ('retired', 'current'):
                    yield json.dumps(
                        dict(
                            type='response.event',
                            delegation_id=turn,
                            event=dict(type='response.output_item.done', item=item),
                        )
                    )

            async def send(self, message):
                self.sent.append(json.loads(message))

        ws = Socket()
        with self.assertRaises(ConnectionError):
            await session.receive(ws)
        self.assertTrue(session.board.state.visible)
        self.assertEqual(len(ws.sent), 2)
        self.assertEqual(ws.sent[0]['item']['call_id'], 'call')
        self.assertEqual(ws.sent[1]['type'], 'response.create')
        self.assertFalse(LiveConversation(Mock(), Mock(), Mock()).board.state.visible)
