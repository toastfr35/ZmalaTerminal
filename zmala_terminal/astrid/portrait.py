"""Cache only the changing part of the pre-rendered Kei portrait."""

from pathlib import Path

from PIL import Image

# The union of all eye and jaw changes, padded for bilinear resampling.
FACE = (200, 320, 520, 600)
FRAME_SIZE = 720


class Portrait:
    @staticmethod
    def available(folder: Path) -> bool:
        return all((folder / f'{eye}-{jaw}.png').is_file()
                   for eye in range(2) for jaw in range(13))

    def __init__(self, folder: Path, size: int):
        self.folder = folder
        self.size = size
        scale = size / FRAME_SIZE
        self.box = tuple(round(v * scale) for v in FACE)
        self.region = tuple(v / scale for v in self.box)

    def base(self):
        with Image.open(self.folder / '0-0.png') as frame:
            portrait = frame.resize((self.size, self.size), Image.Resampling.BILINEAR)
        # Keep the cutout transparent so alpha at the jaw is composited just once.
        portrait.paste((0, 0, 0, 0), self.box)
        return portrait

    def tile(self, blink: int, level: int):
        left, top, right, bottom = self.box
        with Image.open(self.folder / f'{blink}-{level}.png') as frame:
            if self.size == FRAME_SIZE:
                return frame.crop(self.box)
            return frame.resize((right - left, bottom - top), Image.Resampling.BILINEAR, box=self.region)
