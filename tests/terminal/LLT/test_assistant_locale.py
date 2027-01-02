# @test T-LLT-141
# @requirements LLR-TERM-CONFIG-026
# @environment portable
# @plan Select every terminal language and check the assistant language, greeting and confirmation text.
# @pass Only French uses French. Other languages use English and the selected Marin voice.
from unittest import TestCase

from zmala_terminal.common.localization import LANGUAGES
from zmala_terminal.experimental.astrid.labels import label
from zmala_terminal.experimental.astrid.language import (
    ENGLISH_VOICE, FRENCH_GREETING, conversation_language, welcome,
)


class AssistantLocale(TestCase):
    def test_language_choice(self):
        self.assertEqual(ENGLISH_VOICE, 'marin')
        for locale in [*LANGUAGES, 'fr-CA', 'fr_FR', 'unknown']:
            with self.subTest(locale=locale):
                french = locale in ('fr', 'fr-CA', 'fr_FR')
                language = conversation_language(locale)
                self.assertEqual(language, 'fr' if french else 'en')
                self.assertIn('Bonjour' if french else 'Hello', welcome(language, FRENCH_GREETING))
                self.assertEqual(label(language, 'Bouton vert pour confirmer'),
                                 'Bouton vert pour confirmer' if french else 'Press green to confirm')
