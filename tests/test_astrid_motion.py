import unittest
from zmala_terminal.experimental.astrid.motion import Motion
from zmala_terminal.experimental.astrid.settings import Phase


class MotionTests(unittest.TestCase):
    def test_speech_keeps_jaw_and_blinks_independent_of_head_pose(self):
        motion = Motion(seed=0)
        frames = [motion.sample(i / 40, Phase.SPEAKING, i % 13) for i in range(400)]
        self.assertEqual([i % 13 for i in range(400)], [f.jaw for f in frames])
        self.assertEqual({0, 1, 2}, {f.blink for f in frames})
        self.assertTrue(any(f.head.startswith('welcome') for f in frames[:80]))
        self.assertTrue(any(f.head.startswith('speak') for f in frames[80:]))
        self.assertFalse(any(f.head.startswith('welcome') for f in frames[100:]))

    def test_quiet_wait_has_no_nods(self):
        motion = Motion(seed=1)
        frames = [motion.sample(i / 40, Phase.LISTENING, 0) for i in range(320)]
        self.assertEqual({'rest'}, {f.head for f in frames})
        self.assertGreater(len({f.lift for f in frames}), 1)

    def test_live_voice_then_pause_prompts_a_glance(self):
        motion = Motion(seed=1)
        frames = [motion.sample(i / 40, Phase.LISTENING, 0, 0.04 if i < 80 else 0) for i in range(280)]
        self.assertTrue(any(f.head.startswith('listen') for f in frames[:80]))
        self.assertTrue(any(f.head.startswith('think') for f in frames[80:]))
        self.assertEqual('rest', frames[-1].head)

    def test_interruption_returns_via_neutral(self):
        motion = Motion(seed=1)
        frames = [
            motion.sample(i / 40, Phase.THINKING if i < 20 else Phase.SPEAKING, 0) for i in range(55)
        ]
        self.assertTrue(frames[19].head.startswith('think'))
        self.assertIn('rest', [f.head for f in frames[20:40]])
        self.assertTrue(frames[-1].head.startswith('welcome'))

    def test_thinking_blink_then_eyes_lead_head(self):
        motion = Motion(seed=7)
        frames = [motion.sample(i / 40, Phase.THINKING, 0) for i in range(60)]
        blink = next(i for i, p in enumerate(frames) if p.blink == 2)
        gaze = next(i for i, p in enumerate(frames) if p.gaze)
        tilt = next(i for i, p in enumerate(frames) if p.head != 'rest')
        self.assertLess(blink, gaze)
        self.assertLess(gaze, tilt)
        self.assertTrue(all(p.jaw == 0 for p in frames))

    def test_long_search_shifts_gaze_while_head_stays_still(self):
        motion = Motion(seed=4)
        frames = [motion.sample(i / 40, Phase.THINKING, 0) for i in range(280)]
        held = frames[44:]
        self.assertEqual({'think9'}, {p.head for p in held})
        self.assertEqual({-4, 4}, {p.gaze for p in held if abs(p.gaze) == 4})

    def test_buffered_reply_prompts_eye_contact_and_small_nod(self):
        motion = Motion(seed=7)
        frames = [motion.sample(i / 40, Phase.THINKING, 0, reply_pending=i >= 52) for i in range(68)]
        self.assertNotEqual(0, frames[51].gaze)
        self.assertEqual(0, frames[58].gaze)
        self.assertTrue(frames[58].head.startswith('think'))
        self.assertTrue(any(p.head.startswith('welcome') for p in frames[60:]))
        self.assertEqual(10, motion.sample(1.7, Phase.SPEAKING, 10).jaw)

    def test_resumed_user_speech_cancels_the_glance(self):
        motion = Motion(seed=3)
        frames = [
            motion.sample(i / 40, Phase.THINKING if i < 48 else Phase.RECORDING, 0) for i in range(80)
        ]
        self.assertEqual(0, frames[54].gaze)
        self.assertFalse(any(f.head.startswith('welcome') for f in frames))
        self.assertTrue(frames[-1].head.startswith('listen'))
