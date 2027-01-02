"""Each new call uses the current terminal language."""

from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from zmala_terminal.common.localization import LANGUAGES
from zmala_terminal.experimental.astrid.blackboard import configure_board
from zmala_terminal.experimental.astrid.chalk import weather_icon
from zmala_terminal.experimental.astrid.labels import label
from zmala_terminal.experimental.astrid.language import FRENCH_GREETING, conversation_language, welcome
from zmala_terminal.experimental.astrid.linux_view import LinuxAssistant
from zmala_terminal.experimental.astrid.memory import configure_memory, preference
from zmala_terminal.experimental.astrid.session import start_event
from zmala_terminal.experimental.astrid.tv_tools import TVTools, vague_news
from zmala_terminal.experimental.astrid.view import AssistantView


class AstridLanguage(TestCase):
    def test_language_is_read_again_for_each_call(self):
        app = SimpleNamespace(configuration=SimpleNamespace(cache=Path("test.json")),
                              television=None, usb_power=None)
        view = SimpleNamespace(app=app, demo=False)
        for locale in [*LANGUAGES, "fr-CA", "fr_FR", "de", "unknown", "fr"]:
            with self.subTest(locale=locale):
                app.language = locale
                session = LinuxAssistant.create_session(view)
                expected = "fr" if locale in ("fr", "fr-CA", "fr_FR") else "en"
                self.assertEqual(session.language, expected)
                self.assertEqual(session.language, conversation_language(locale))

    def test_profile_does_not_force_french_greeting_or_board_on_english_calls(self):
        profile = {"greeting": FRENCH_GREETING, "goals": "Aide la personne."}
        for language in ("en", "fr", "en"):
            event = start_event(profile, language=language)
            configure_board(event, language=language)
            configure_memory(event, language=language)
            TVTools(SimpleNamespace(visible=[]), lambda: [1]).configure(event, language=language)
            session = event["session"]
            self.assertEqual(session["audio"]["output"]["voice"], "marin")
            greeting = welcome(language, profile["greeting"])
            backend = session["delegation"]["responses"]
            self.assertIn(profile["goals"], session["instructions"])
            self.assertIn("radio_direct", backend["instructions"])
            self.assertEqual(len(backend["tools"]), 4)
            if language == "en":
                self.assertIn("Hello", greeting)
                self.assertNotIn("Bonjour", greeting)
                self.assertIn("Listen for English", session["instructions"])
                self.assertIn("all pages in English", backend["instructions"])
                self.assertNotIn("en français", backend["instructions"])
            else:
                self.assertIn(FRENCH_GREETING, greeting)
                self.assertIn("uniquement en français", session["instructions"])
                self.assertIn("pages en français", backend["instructions"])
        self.assertIn("Translate", welcome("en", "Bonjour Lucie"))
        self.assertEqual(profile["greeting"], FRENCH_GREETING)

    def test_english_text_and_safe_preferences(self):
        scene = Mock(transcript="Hello", caption="Good morning", language="en")
        scene.app.model.config = {"astrid_captions": True}
        AssistantView.show_conversation(scene, 1080)
        self.assertEqual([c.args[1] for c in scene.show_caption.call_args_list],
                         ["You · Hello", "Good morning"])
        self.assertEqual(label("en", "Je vous écoute"), "I'm listening")
        self.assertEqual(weather_icon("Rain"), "rain")
        self.assertTrue(vague_news("Could you put the news on, please?"))
        self.assertFalse(vague_news("Put BBC News on"))
        self.assertEqual(preference("I love gardening."), "Likes · gardening")
        self.assertEqual(preference("I don't like coffee."), "Dislikes · coffee")
        for text in ("I love gardening?", "I like gardening and my code is 1234", "I like my doctor"):
            self.assertIsNone(preference(text))
