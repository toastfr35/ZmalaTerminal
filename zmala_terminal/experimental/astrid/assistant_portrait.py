"""Draw only changed portrait layers and keep a bounded working set in Tk."""

from collections import OrderedDict
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageTk
from zmala_terminal.experimental.astrid.atlas import ATLAS, PORTRAIT_SIZE, Atlas, sized
from zmala_terminal.experimental.astrid.portrait import Portrait

# Keep the 37 reusable head frames through the session (43 MiB at 1080p).
# Only the much smaller combinations of jaw and eyelid tiles need eviction.
TILE_BYTES = 14 * 1024**2

# Geometry of the 1080p artwork, including the soft glow outside the ring.
HALO_RADIUS = 306
SHOULDER_OVERHANG = 9


class Halo:
    def __init__(self, size: int):
        scale = size / PORTRAIT_SIZE
        radius = round(HALO_RADIUS * scale)
        self.bottom = radius + round(SHOULDER_OVERHANG * scale)
        self.mask = Image.new('L', (size, size))
        x, y = size // 2, size - self.bottom
        ImageDraw.Draw(self.mask).ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)

        with Image.open(Path(__file__).with_name('halo.png')) as artwork:
            half = round(artwork.width * scale / 2)
            frame = artwork.resize((2 * half, 2 * half), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(frame)
        # Keep the lower rim in front of the shoulders throughout the breathing motion.
        self.arc_top = radius // 2
        arc = frame.crop((half - x, half + self.arc_top, half - x + size, half + self.bottom))
        self.arc = self._rim(arc, radius)

    def _rim(self, arc: Image.Image, radius: int) -> ImageTk.PhotoImage:
        # Stop at the solid edge so the translucent glow isn't drawn twice.
        arc.putalpha(arc.getchannel('A').point(lambda a: 255 if a >= 230 else 0))
        inner = radius - max(2, round(5 * radius / HALO_RADIUS))
        x, y = arc.width // 2, -self.arc_top
        ImageDraw.Draw(arc).ellipse((x - inner, y - inner, x + inner, y + inner), fill=(0, 0, 0, 0))
        return ImageTk.PhotoImage(arc)

    def clip(self, image: Image.Image) -> None:
        image.putalpha(ImageChops.darker(image.getchannel('A'), self.mask))


class PortraitView:
    def __init__(self, canvas, folder, size):
        self.canvas = canvas
        self.size = size
        self.halo = Halo(size)
        self.cache = OrderedDict()
        self.heads = {}
        self.used = 0
        self.visible = {}
        self.atlas = (
            Atlas(folder, size) if sized(folder, size).is_file() or (folder / ATLAS).exists() else None
        )
        self.still = Portrait(folder, size) if not self.atlas and Portrait.available(folder) else None

    def close(self):
        if self.atlas:
            self.atlas.close()
        self.visible.clear()
        self.cache.clear()
        self.heads.clear()

    def place(self, centre_x, centre_y):
        self.visible.clear()
        self.lift = 0
        left = centre_x - self.size // 2
        top = centre_y + self.halo.bottom - self.size
        self.canvas.create_image(centre_x, centre_y, image=self.halo.photo, tags='astrid-portrait')
        if not self.atlas and not self.still:
            # The portrait pack is optional. Keep the audio indicator in the same layout.
            self.bars = [
                self.canvas.create_line(centre_x + i * self.size / 12, centre_y,
                                        centre_x + i * self.size / 12, centre_y + 1,
                                        width=max(3, self.size // 23), capstyle='round',
                                        fill='#a99bff' if i % 2 else '#63e5ce', tags='astrid-portrait')
                for i in range(-3, 4)
            ]
            self.draw_bars(0)
            return self.halo.photo

        def layer(x=0, y=0):
            return self.canvas.create_image(
                left + x, top + y, anchor='nw', tags=('astrid-portrait', 'astrid-figure')
            )

        self.base = layer()
        self.jaw = layer(*(self.atlas.jaw if self.atlas else self.still.box)[:2])
        if self.atlas:
            self.eyes = layer(*self.atlas.eyes[:2])
        self.canvas.create_image(
            left, centre_y + self.halo.arc_top, anchor='nw', image=self.halo.arc, tags='astrid-portrait'
        )
        return self.show(self.base, 'rest', 'base')

    def show(self, item, pose, layer):
        key = pose, layer
        if item in self.visible and self.visible[item][0] == key:
            return self.visible[item][1]
        cache = self.heads if layer == 'base' else self.cache
        photo = cache.pop(key, None)
        if photo is None and layer:
            if self.atlas:
                image = self.atlas.image(pose, layer)
            elif layer == 'base':
                image = self.still.base()
            else:
                image = self.still.tile(*layer)
            if layer == 'base':
                self.halo.clip(image)
            photo = ImageTk.PhotoImage(image)
            if cache is self.cache:
                self.used += 4 * photo.width() * photo.height()
            while self.used > TILE_BYTES and self.cache:
                _, old = self.cache.popitem(last=False)
                self.used -= 4 * old.width() * old.height()
        if photo is not None:
            cache[key] = photo
        # The current layers stay pinned even if evicted from the cache.
        self.visible[item] = (key, photo)
        self.canvas.itemconfigure(item, image=photo or '')
        return photo

    def draw_bars(self, jaw):
        for bar, height in zip(self.bars, (1, 3, 2, 4, 2, 3, 1)):
            x, top, _, bottom = self.canvas.coords(bar)
            centre = (top + bottom) / 2
            half = self.size * height * (0.025 + jaw / 300)
            self.canvas.coords(bar, x, centre - half, x, centre + half)

    def draw(self, pose):
        if not self.atlas and not self.still:
            self.draw_bars(pose.jaw)
            return
        lift = round(pose.lift * self.size / PORTRAIT_SIZE)
        if lift != self.lift:
            self.canvas.move('astrid-figure', 0, self.lift - lift)
            self.lift = lift
        if not self.atlas:
            self.show(self.jaw, 'rest', (int(pose.blink == 2), pose.jaw))
            return
        self.show(self.base, pose.head, 'base')
        self.show(self.jaw, pose.head, f'jaw{pose.jaw}')
        if pose.blink == 1 and abs(pose.gaze) >= 3:
            self.show(self.eyes, pose.head, 'eyes-half4' if pose.gaze > 0 else 'eyes-half-4')
        elif pose.blink:
            self.show(self.eyes, pose.head, f'eyes{pose.blink}')
        elif pose.gaze:
            self.show(self.eyes, pose.head, f'eyes-look{pose.gaze}')
        else:
            self.show(self.eyes, 'rest', None)
