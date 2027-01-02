"""Check the split portrait against all local, pre-rendered desktop frames."""

from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from zmala_terminal.experimental.astrid.portrait import Portrait

FRAMES = Path(__file__).resolve().parents[1] / 'zmala_terminal/data/kei-frames'


class VoiceIndicatorTests(unittest.TestCase):
    @patch('zmala_terminal.experimental.astrid.assistant_portrait.ImageTk.PhotoImage', new=lambda image: image)
    def test_missing_private_portrait_has_a_speech_indicator(self):
        from zmala_terminal.experimental.astrid.assistant_portrait import PortraitView
        from zmala_terminal.experimental.astrid.motion import Pose
        with TemporaryDirectory() as folder:
            canvas = Mock()
            canvas.coords.return_value = (0, 0, 0, 1)
            view = PortraitView(canvas, Path(folder), 280)
            view.place(360, 200)
            resting = canvas.coords.call_args.args[-1]
            view.draw(Pose("rest", 12, 0, 0))
            self.assertGreater(canvas.coords.call_args.args[-1], resting)
            self.assertEqual(canvas.create_line.call_count, 7)
            view.close()


@unittest.skipUnless((FRAMES / '0-0.png').exists(), 'Local Kei artwork unavailable')
class PortraitTests(unittest.TestCase):
    def test_all_poses_align_and_use_less_than_one_fourth_of_full_frame_pixels(self):
        for size in (160, 429, 594, 720):
            portrait = Portrait(FRAMES, size)
            base = portrait.base()
            pixels = size**2
            for blink in range(2):
                for level in range(13):
                    with self.subTest(size=size, blink=blink, level=level):
                        frame = base.copy()
                        tile = portrait.tile(blink, level)
                        pixels += tile.width * tile.height
                        frame.paste(tile, portrait.box)
                        with Image.open(FRAMES / f'{blink}-{level}.png') as original:
                            expected = original.resize((size, size), Image.Resampling.BILINEAR)
                        diff = np.abs(np.asarray(frame, dtype=np.int16) - np.asarray(expected))
                        self.assertLess(diff.mean(), 0.001)
                        self.assertLessEqual(diff[:, :, 3].max(), 1)
            self.assertLess(pixels, 26 * size**2 / 4)
