"""Cached Tk card layers presented by GLES during carousel motion only."""

import ctypes as C
from dataclasses import replace
from io import BytesIO
from threading import Event, Thread
import time
from pathlib import Path

import cairo
from gi.repository import PangoCairo
from PIL import Image, ImageDraw, ImageTk

from zmala_terminal.linux.text_renderer import color_rgb, layout_for


def library():
    lib = C.CDLL(str(Path(__file__).parent / "media/video/libzmala_cards.so"))
    lib.cards_open.argtypes = [C.c_ulong, C.c_int, C.c_int]
    lib.cards_upload.argtypes = [C.c_int, C.c_int, C.c_char_p]
    lib.cards_upload.restype = C.c_uint
    lib.cards_draw.argtypes = [C.c_uint, C.c_float, C.c_float, C.c_float, C.c_float]
    lib.cards_delete.argtypes = [C.c_uint]
    for name in ("cards_close", "cards_delete", "cards_hide", "cards_draw"):
        getattr(lib, name).restype = None
    return lib


def glyph(canvas, item):
    family, size, *style = canvas.tk.splitlist(canvas.itemcget(item, "font"))
    text = canvas.itemcget(item, "text")
    ctx = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1))
    layout = layout_for(ctx, text, family, int(size), 1024, "bold" in style)
    layout.set_width(-1)
    width, height = layout.get_pixel_size()
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(width, 1), max(height, 1))
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(*color_rgb(canvas.itemcget(item, "fill")))
    PangoCairo.show_layout(ctx, layout)
    data = BytesIO()
    surface.write_to_png(data)
    return Image.open(data).convert("RGBA")


def layers(canvas, pose):
    """Read the same shaped labels, badges and geometry the Tk fallback draws."""
    images = {str(image): image for image in pose.images}
    for item in canvas.find_withtag(pose.tag):
        kind = canvas.type(item)
        x, y, *end = canvas.coords(item)
        x -= pose.x
        if kind in ("image", "text"):
            if kind == "image":
                bitmap = ImageTk.getimage(images[canvas.itemcget(item, "image")])
            else:
                bitmap = glyph(canvas, item)
            yield bitmap, (x - bitmap.width / 2, y - bitmap.height / 2, *bitmap.size)
        elif kind in ("rectangle", "oval"):
            w, h = end[0] - pose.x - x, end[1] - y
            fill = canvas.itemcget(item, "fill")
            if kind == "oval":
                bitmap = Image.new("RGBA", (512, 512))
                ImageDraw.Draw(bitmap).ellipse((0, 0, 511, 511), fill=fill)
                yield bitmap, (x, y, w, h)
                continue
            edge = canvas.itemcget(item, "outline")
            d = float(canvas.itemcget(item, "width")) if edge else 0
            if edge:
                yield Image.new("RGBA", (1, 1), edge), (x-d/2, y-d/2, w+d, h+d)
            yield Image.new("RGBA", (1, 1), fill), (x+d/2, y+d/2, w-d, h-d)
        else:
            raise ValueError(f"Unsupported card item {kind}")


# @llr LLR-TERM-UI-019
class CardSurface:
    def __init__(self, app, width, height):
        self.lib = library()
        self.canvas = app.avatar
        self.size = width, height
        self.visible = False
        self.cards = {}
        self.worker = None
        self.stop = Event()
        self.failure = None
        if not self.lib.cards_open(self.canvas.winfo_id(), width, height):
            self.lib.cards_close()
            raise RuntimeError("No V3D window surface")
        try:
            _, _, x, y = app.linen_geometry
            linen = ImageTk.getimage(app.scene.backdrop)
            self.backdrop = self.upload(linen.crop((x, y, x+width, y+height)))
            # Compile the driver shader variant before the first button press.
            self.lib.cards_draw(self.backdrop, 0, 0, width, height)
            self.arrows = []
            for item in self.canvas.find_withtag("nav-arrow"):
                bitmap = glyph(self.canvas, item)
                x, y = self.canvas.coords(item)
                self.arrows.append((self.upload(bitmap), x-bitmap.width/2, y-bitmap.height/2, *bitmap.size))
        except Exception:
            self.close()
            raise

    def upload(self, image):
        texture = self.lib.cards_upload(*image.size, image.tobytes())
        if not texture:
            raise RuntimeError("Texture upload failed")
        return texture

    def retain(self, keys):
        self.stop_motion()
        if not self.lib.cards_begin():
            raise RuntimeError("Lost EGL context")
        for key in self.cards.keys() - keys:
            for texture, _ in self.cards.pop(key):
                self.lib.cards_delete(texture)

    def prepare(self, key, pose):
        self.cards[key] = [(self.upload(image), rect) for image, rect in layers(self.canvas, pose)]

    def animate(self, motion, keys, layout, empty):
        # Only Tk accesses the directory. Publish immutable layer keys and a
        # copy of the easing curve so a retarget cannot change a frame halfway.
        if self.failure:
            raise self.failure
        self.plan = replace(motion, contacts=keys), layout, empty
        if self.worker and self.worker.is_alive():
            return
        if not self.lib.cards_begin() or not self.lib.cards_release():
            raise RuntimeError("Could not transfer carousel context")
        self.stop.clear()
        worker = Thread(target=self.run, daemon=True, name="carousel")
        worker.start()
        self.worker = worker
        self.visible = True

    def run(self):
        try:
            while not self.stop.is_set():
                motion, layout, empty = self.plan
                now = time.monotonic()
                layers = [(*(pair or empty), slot) for pair, slot in motion.frames(now, layout.slots)]
                if any(a not in self.cards or b not in self.cards for a, b, _ in layers):
                    break
                self.present(layers, layout)
                if motion.progress(now) >= 1:
                    # A new button press can retarget while swap is blocking.
                    self.stop.wait(.02)
                    if motion.started == self.plan[0].started:
                        break
        except Exception as error:
            self.failure = error
        finally:
            self.lib.cards_release()

    def stop_motion(self):
        if self.worker:
            self.stop.set()
            self.worker.join()
            self.worker = None

    def present(self, cards, layout):
        if not self.lib.cards_begin():
            raise RuntimeError("Lost EGL context")
        width, height = self.size
        draw = self.lib.cards_draw
        draw(self.backdrop, 0, 0, width, height)
        for small, large, slot in sorted(cards, key=lambda c: abs(c[2]), reverse=True):
            focus = max(0, 1-abs(slot))
            x = width/2 + layout.offset(slot)
            for (left, a), (right, b) in zip(self.cards[small], self.cards[large], strict=True):
                dx, y, w, h = (u+(v-u)*focus for u, v in zip(a, b))
                draw(right if focus > .5 else left, x+dx, y, w, h)
        for arrow in self.arrows:
            draw(*arrow)
        if not self.lib.cards_present():
            raise RuntimeError("Carousel swap failed")

    def hide(self):
        self.stop_motion()
        if self.visible:
            self.lib.cards_hide()
            self.visible = False

    def close(self):
        self.stop_motion()
        self.visible = False
        self.lib.cards_close()
