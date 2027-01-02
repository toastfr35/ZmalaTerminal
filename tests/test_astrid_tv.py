import tempfile
import time
from pathlib import Path
from unittest import TestCase

from zmala_terminal.common.television import Television
from zmala_terminal.experimental.astrid.tv_display import TVDisplay
from zmala_terminal.experimental.astrid.tv_tools import TVTools


class VoiceTV(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        tv = self.tv = Television(Path(folder.name))
        tv.state = dict(enabled=True, visible=[101], recordings=[])
        tv.channels = [
            dict(id=101, number=101, name="BBC ONE NE&CHD"),
            dict(id=2, name="Hidden"),
        ]
        start = self.start = int(time.time()) + 7200
        tv.guide = {
            101: {
                start + i * 1800: (
                    start + i * 1800,
                    start + (i + 1) * 1800,
                    f"Émission {i}",
                )
                for i in range(6)
            }
        }
        tv.guide[2] = tv.guide[101]
        self.tools = TVTools(tv)

    def request(self, action, turn=1, speech="", **args):
        return self.tools.execute(dict(action=action, **args), turn, speech)

    def propose(self):
        result = self.request("guide", chaine="BBC 1")
        self.assertTrue(result["suite"])
        self.assertEqual(len(result["resultats"]), 4)
        self.request("programmer", ref=result["resultats"][1]["ref"])

    def test_search_and_page(self):
        self.assertEqual(
            self.request("guide", titre="emission", page=2)["resultats"][0]["titre"],
            "Émission 4",
        )
        self.assertFalse(self.request("guide", chaine="Hidden")["resultats"])

    def test_fresh_confirmation_and_cancel(self):
        self.propose()
        self.request("confirmer", 1, "Oui")
        self.request("confirmer", 2, "Oui mais non")
        self.assertEqual(self.tv.recordings, [])
        self.request("confirmer", 3, "Oui, je confirme.")
        self.request("confirmer", 4, "Oui")
        self.assertEqual([r["title"] for r in self.tv.recordings], ["Émission 1"])
        row = self.request("enregistrements")["resultats"][0]
        self.request("annuler", ref=row["ref"])
        self.request("confirmer", 5, "Oui")
        self.assertEqual(len(self.tv.recordings), 1)
        self.tools.commit()
        self.assertEqual(self.tv.recordings, [])

    def test_english_requires_an_unambiguous_later_yes_for_scheduling_only(self):
        from zmala_terminal.experimental.astrid.session import start_event

        self.tools.configure(start_event(language="en"), language="en")
        self.propose()
        self.request("confirmer", 1, "Yes")
        self.request("confirmer", 2, "Yes, but no.")
        self.request("confirmer", 3, "Oui")
        self.assertFalse(self.tv.recordings)
        self.request("confirmer", 4, "Yes, please.")
        self.assertEqual(len(self.tv.recordings), 1)
        row = self.request("enregistrements")["resultats"][0]
        self.request("annuler", 5, ref=row["ref"])
        self.request("confirmer", 6, "Yes")
        self.assertEqual(len(self.tv.recordings), 1)

    def test_race_with_another_booking(self):
        self.propose()
        self.tv.schedule(101, self.start + 1700, self.start + 2100, "Already booked")
        result = self.tools.commit()
        self.assertIn("Conflit", result["statut"])
        self.assertEqual([r["title"] for r in self.tv.recordings], ["Already booked"])

    def test_stale_guide_and_reference(self):
        self.propose()
        del self.tv.guide[101][self.start + 1800]
        self.tools.commit()
        self.assertFalse(self.tv.recordings)
        self.request("programmer", ref="P1-2")
        self.assertIsNone(self.tools.pending)

    def test_delete_requires_remote(self):
        self.tv.schedule(101, self.start, self.start + 1200, "Film")
        r = self.tv.recordings[0]
        r["state"] = "recorded"
        self.tv.file(r).write_bytes(b"example")
        ref = self.request("enregistrements")["resultats"][0]["ref"]
        self.request("supprimer", ref=ref)
        self.request("confirmer", 5, "Oui")
        self.assertTrue(self.tv.file(r).exists())
        self.tools.commit()
        self.assertFalse(self.tv.file(r).exists())

    def test_combined_channel_number_and_name(self):
        self.assertEqual(
            len(self.request("guide", chaine="101 BBC ONE NE&CHD")["resultats"]), 4
        )

    def test_recheck_before_playback(self):
        log = []
        ref = self.request("guide")["resultats"][0]["ref"]
        self.request("regarder", ref=ref)
        self.tools.commit(lambda row, r: log.append(row.sid))
        self.assertEqual(log, [101])
        self.tv.schedule(101, self.start, self.start + 1200, "Film")
        r = self.tv.recordings[0]
        r["state"] = "recorded"
        ref = self.request("enregistrements")["resultats"][0]["ref"]
        result = self.request("lire", ref=ref)
        self.assertNotIn("confirmation", result)
        display = TVDisplay.__new__(TVDisplay)
        display.tools = self.tools
        display.play = lambda row, r: log.append(r["title"])
        self.assertTrue(display.poll_playback())
        self.assertFalse(display.poll_playback())
        self.assertEqual(log, [101, "Film"])
        self.assertEqual(len(self.tv.recordings), 1)

    def test_vague_news_requires_new_turn_before_channel_selection(self):
        now = int(time.time())
        self.tv.state["visible"] = [101, 2]
        self.tv.channels[1]["name"] = "France 2"
        self.tv.guide = {
            101: {now - 80: (now - 80, now + 900, "BBC News at One")},
            2: {now - 20: (now - 20, now + 880, "Journal de 13 heures")},
        }
        result = self.request("guide", speech="Mets les infos !", chaine="BBC One")
        self.assertEqual(len(result["resultats"]), 2)
        ref = result["resultats"][1]["ref"]
        self.request("regarder", speech="Mets les infos !", ref=ref)
        self.assertIsNone(self.tools.pending)
        self.request("regarder", ref=ref)
        self.assertIsNone(self.tools.pending)
        result = self.request("regarder", turn=2, speech="La deuxième", ref=ref)
        self.assertNotIn("confirmation", result)
        display = TVDisplay.__new__(TVDisplay)
        display.tools = self.tools
        played = []
        display.play = lambda row, item: played.append(row.sid)
        self.assertTrue(display.poll_playback())
        self.assertFalse(display.poll_playback())
        self.assertEqual(played, [2])

    def test_news_skips_hidden_future_stale_and_comedy(self):
        now = int(time.time())
        self.tv.guide = {
            101: {
                now - 100: (now - 100, now + 600, "BBC News"),
                now - 40: (now - 40, now + 600, "Have I Got News for You"),
                now + 600: (now + 600, now + 1200, "BBC News"),
            },
            2: {now - 60: (now - 60, now + 600, "ITV News")},
        }
        self.assertFalse(self.request("actualites")["resultats"])
        self.tv.state["visible"].append(2)
        news = self.request("actualites")
        self.assertEqual([item["titre"] for item in news["resultats"]], ["ITV News"])
        self.assertNotIn("consigne", news)
