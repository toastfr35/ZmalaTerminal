"""Pre-rendered model poses with independently replaceable jaw and eyelids."""

from zipfile import ZipFile
from PIL import Image
from .portrait import FRAME_SIZE

JAW = (206, 396, 518, 582)
EYES = (185, 306, 535, 432)
BORDER = 8
ATLAS = 'expression-v2.zip'
PORTRAIT_SIZE = 549


def sized(folder, size):
    return folder / f'expression-v2-{size}.zip'


class Atlas:
    def __init__(self, folder, size, *, source=False):
        ready = sized(folder, size)
        self.direct = not source and ready.is_file()
        self.archive = ZipFile(ready if self.direct else folder / ATLAS)
        self.size = size
        self.scale = size / FRAME_SIZE
        self.jaw = self.scaled(JAW)
        self.eyes = self.scaled(EYES)

    def scaled(self, bounds):
        return tuple(round(v * self.scale) for v in bounds)

    def close(self):
        self.archive.close()

    def image(self, pose, layer):
        data = self.archive.read(f'{pose}/{layer}')
        if self.direct:
            if layer == 'base':
                return Image.frombytes('RGBA', (self.size, self.size), data)
            l, t, r, b = self.eyes if layer.startswith('eyes') else self.jaw
            return Image.frombytes('RGBA', (r - l, b - t), data)
        if layer == 'base':
            frame = Image.frombytes('RGBA', (FRAME_SIZE, FRAME_SIZE), data)
            frame = frame.resize((self.size, self.size), Image.Resampling.BILINEAR)
            frame.paste((0, 0, 0, 0), self.jaw)
            return frame
        rect = EYES if layer.startswith('eyes') else JAW
        x, y, right, bottom = rect
        raw_size = (right - x + 2 * BORDER, bottom - y + 2 * BORDER)
        tile = Image.frombytes('RGBA', raw_size, data)
        # Sample at the same pixel centres as the base, including a filter margin.
        u, v, r, b = self.scaled(rect)
        region = tuple(
            val / self.scale - offset + BORDER for val, offset in zip((u, v, r, b), (x, y, x, y))
        )
        return tile.resize((r - u, b - v), Image.Resampling.BILINEAR, box=region)
