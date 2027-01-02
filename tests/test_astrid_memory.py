import json
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase

from zmala_terminal.experimental.astrid.memory import Memory, preference
from zmala_terminal.experimental.astrid.session import start_event


class AstridMemory(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = SimpleNamespace(
            cache=Path(tmp.name) / "config.json",
            cancelled=False,
            lock=threading.Lock(),
            bootstrap={"device_id": "test"},
            request=lambda _, data: json.dumps(dict(data, revision="two")),
        )
        self.state = dict(enabled=True, revision="one", notes=[])

    def test_ordinary_interests_only(self):
        self.assertEqual(preference("J’aime le jazz."), "Aime · jazz")
        self.assertEqual(
            preference("Je préfère les films policiers."), "Aime · films policiers"
        )
        for text in [
            "Je préfère les films policiers ?",
            "J’aime le jazz et mon code est 1234",
            "Mon adresse est ici",
            "Je prends un médicament",
            "Elle aime le jazz",
        ]:
            self.assertIsNone(preference(text))

    def test_reenrollment_drops_unsent_notes_for_the_old_device_token(self):
        self.config.bootstrap["device_token"] = "old-token"
        first = Memory(self.config)
        first.load(self.state)
        first.state["notes"] = ["Private to previous enrollment"]
        first.write(True)
        self.config.bootstrap["device_token"] = "new-token"
        self.config.request = self.fail
        second = Memory(self.config)
        self.assertEqual(second.load(self.state), [])
        self.assertNotIn("previous enrollment", second.path.read_text())

    def test_saved_and_replaced_by_admin(self):
        m = Memory(self.config)
        m.load(self.state)
        m.observe("J’aime le jazz.")
        m.finish()
        self.assertEqual(m.state["notes"], [])
        self.assertEqual(m.state["archive"][0]["text"], "Aime · jazz")
        m = Memory(self.config)
        m.load(dict(self.state, revision="three", enabled=False, notes=["Guitare"]))
        m.observe("J’adore le tennis !")
        m.finish()
        self.assertEqual(json.loads(m.path.read_text())["notes"], ["Guitare"])

    def test_deferred_sync_never_overwrites_admin(self):
        def offline(*args):
            raise OSError()

        self.config.request = offline
        m = Memory(self.config)
        m.load(self.state)
        m.observe("J’adore le tennis !")
        m.finish()
        self.assertTrue(json.loads(m.path.read_text())["pending"])
        self.assertEqual(Memory(self.config).load(dict(self.state, revision="new")), [])
        self.assertFalse(json.loads(m.path.read_text())["pending"])

    def test_profile_reaches_both_models(self):
        session = start_event(
            dict(personality="Tutoie", household="York", goals="Aider", notes=["Jazz"])
        )["session"]
        for obj in (session, session["delegation"]["responses"]):
            for word in ("Tutoie", "York", "Aider", "Jazz"):
                self.assertIn(word, obj["instructions"])
            self.assertNotIn("Vouvoie", obj["instructions"])

    def test_repetition_promotion_correction_and_pinning(self):
        m = Memory(self.config)
        m.load(self.state)
        m.observe("J'aime le jazz.")
        m.observe("J'adore le jazz.")
        m.finish()
        self.assertEqual(m.state["archive"][0]["hits"], 1)

        def another(text):
            n = Memory(self.config)
            n.load(m.state)
            n.observe(text)
            n.finish()
            return n

        m = another("J'aime le jazz.")
        self.assertEqual(m.state["auto"], ["Aime · jazz"])
        self.assertEqual(m.state["archive"], [])
        m = another("Je déteste le jazz.")
        self.assertEqual(m.state["notes"], ["N’aime pas · jazz"])
        m.state["auto"] = []
        self.assertEqual(
            another("J'adore le jazz.").state["notes"], ["N’aime pas · jazz"]
        )

    def test_only_relevant_history_leaves_device(self):
        m = Memory(self.config)
        archive = [
            dict(text=f"Film {i}", category="Culture", date="2026-01-01", hits=1)
            for i in range(399)
        ]
        archive.append(
            dict(text="Tomates", category="Jardin", date="2025-01-01", hits=1)
        )
        notes = m.load(dict(self.state, archive=archive))
        self.assertNotIn("Tomates", str(start_event(dict(notes=notes))))

        def search(term):
            return m.dispatch(
                {
                    "arguments": json.dumps(
                        dict(action="chercher", sujet=term, categorie="Autre")
                    )
                },
                "",
            )["souvenirs"]

        self.assertEqual(len(search("film")), 5)
        self.assertEqual(search("jardin"), archive[-1:])
        m.observe("J'aime le jazz.")
        m.finish()
        self.assertEqual(len(m.state["archive"]), 400)

    def test_forget_and_disabled_learning(self):
        m = Memory(self.config)
        m.load(self.state)
        m.observe("J'aime le jazz.")
        m.dispatch(
            {
                "arguments": json.dumps(
                    dict(action="oublier", sujet="", categorie="Autre")
                )
            },
            "Oublie ça",
        )
        m.finish()
        self.assertEqual(m.state["archive"], [])
        m.load(dict(self.state, enabled=False))
        m.observe("Je préfère les films policiers.")
        m.finish()
        self.assertEqual(m.state["archive"], [])
