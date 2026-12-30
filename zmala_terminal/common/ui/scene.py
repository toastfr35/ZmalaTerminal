"""Shared TV and family call background, clock and connection indicators."""

from datetime import datetime
from io import BytesIO
from pathlib import Path
import time
import tkinter as tk

from PIL import Image, ImageOps, ImageTk

from zmala_terminal.common.model import State
from zmala_terminal.common.theme import FG

ART = Path(__file__).resolve().parents[1] / "assets" / "television"


def date_label(language, seconds):
    date = datetime.fromtimestamp(seconds)
    if language != "fr":
        return date.strftime("%A %d %B")
    days = "lundi mardi mercredi jeudi vendredi samedi dimanche".split()
    months = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
    return f"{days[date.weekday()]} {date.day} {months[date.month - 1]}"


def transparent(widget, image, scale=1):
    """Remove the black matte from the existing shaped text and status icons."""
    raw = widget.tk.call(str(image), "data", "-format", "png")
    icon = Image.open(BytesIO(raw)).convert("RGBA")
    icon.putalpha(icon.convert("L").point(lambda n: min(255, n * 8)))
    if scale != 1:
        icon = icon.resize(
            (round(icon.width * scale), round(icon.height * scale)), Image.Resampling.LANCZOS
        )
    return ImageTk.PhotoImage(icon)


# @llr LLR-TERM-UI-014
class Scene:
    def __init__(self, app):
        self.app = app
        self.backdrop = None
        self.canvas = tk.Canvas(app.root, highlightthickness=0)
        self.images = []
        self.next_header = None
        self.pending = False

    def invalidate(self, event=None):
        if not self.pending:
            self.pending = True
            self.app.root.after_idle(self.refresh)

    def schedule(self, status):
        key = (status, int(time.time() / 60))
        if self.next_header != key:
            self.next_header = key
            self.invalidate()

    def background(self, canvas, width, height, x=0, y=0):
        size = (width, height)
        if self.backdrop is None or (self.backdrop.width(), self.backdrop.height()) != size:
            with Image.open(ART / "linen.png") as linen:
                self.backdrop = ImageTk.PhotoImage(ImageOps.fit(linen.convert("RGB"), size))
        canvas.create_image(-x, -y, image=self.backdrop, anchor="nw", tags="linen")

    def header(self, canvas, width, images, x=18):
        scale = getattr(self.app, "ui_scale", 1)
        now = time.time()
        canvas.create_text(
            x * scale,
            36 * scale,
            anchor="w",
            text=date_label(self.app.language, now) + datetime.fromtimestamp(now).strftime("    %H:%M"),
            fill=FG,
            font=("DejaVu Sans", -round(20 * scale), "bold"),
        )
        source = self.app.connectivity
        offset = width - (self.app.status_width + 18) * scale
        for item in source.find_all():
            points = source.coords(item)
            style = {
                key: source.itemcget(item, key) for key in ("anchor",) if source.type(item) != "polygon"
            }
            if source.type(item) == "image":
                photo = transparent(source, source.itemcget(item, "image"), scale)
                images.append(photo)
                canvas.create_image(
                    offset + points[0] * scale, (12 + points[1]) * scale, image=photo, **style
                )
            elif source.type(item) == "polygon":
                canvas.create_polygon(
                    *[v * scale + (offset if i % 2 == 0 else 12 * scale) for i, v in enumerate(points)],
                    fill=source.itemcget(item, "fill"),
                )
            elif source.type(item) == "text":
                canvas.create_text(
                    offset + points[0] * scale,
                    (12 + points[1]) * scale,
                    text=source.itemcget(item, "text"),
                    fill=source.itemcget(item, "fill"),
                    **style,
                )

    def labels(self, widgets):
        app = self.app
        for widget in widgets:
            if not widget.winfo_ismapped() or not widget.cget("text"):
                continue
            w, h = widget.winfo_width(), widget.winfo_height()
            x = widget.winfo_rootx() - app.root.winfo_rootx()
            y = widget.winfo_rooty() - app.root.winfo_rooty()
            button = widget in (app.ringing_answer, app.ringing_decline)
            if button:
                button_image = app.icon_renderer.rounded_button(w, h, widget.cget("bg"), None)
                self.images.append(button_image)
                self.canvas.create_image(x, y, image=button_image, anchor="nw")
            image = getattr(widget, "image", None)
            if image:
                photo = image if button else transparent(widget, image)
                self.images.append(photo)
                self.canvas.create_image(x + w / 2, y + h / 2, image=photo)
            else:
                self.canvas.create_text(
                    x + w / 2,
                    y + h / 2,
                    text=widget.cget("text"),
                    width=w,
                    font=widget.cget("font"),
                    fill=widget.cget("fg"),
                )

    def refresh(self):
        self.pending = False
        app = self.app
        if app.closed:
            return
        state = app.model.state
        if state in (State.CONFIRMING, State.CONFIRM_CALLBACK, State.REQUESTING_CALLBACK):
            app.draw_confirmation()
            return
        if app.setup_stage:
            self.canvas.place_forget()
            return
        width, height = app.root.winfo_width(), app.root.winfo_height()
        if width < 100 or height < 100:
            return
        video = state == State.IN_CALL
        labels = (
            (app.call_name,)
            if video
            else (app.title, app.name, app.subtitle, app.ringing_answer, app.ringing_decline)
        )
        self.canvas.place(
            x=0, y=0, width=width, height=round(72 * getattr(app, "ui_scale", 1)) if video else height
        )
        tk.Misc.lift(self.canvas, app.body)
        self.canvas.delete("all")
        self.images.clear()
        self.background(self.canvas, width, height)
        self.header(self.canvas, width, self.images)
        if app.corner_notification_state:
            self.canvas.create_image(18, 78, anchor="nw", image=app.corner_badge_image)
        self.labels(labels)
