"""Four large remote-selectable TV results, drawn only when the panel changes."""

from base64 import b64decode
from datetime import datetime
from io import BytesIO
from tkinter.font import Font

from PIL import Image, ImageTk
from .labels import label as local_label

DAYS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
STATES = {
    "scheduled": "Programmé",
    "recording": "En cours",
    "recorded": "Enregistré",
    "failed": "Échec",
}


class TVDisplay:
    def __init__(self, scene, tools, w, h):
        self.scene = scene
        self.tools = tools
        self.canvas = scene.canvas
        self.w, self.h = w, h
        self.key = None
        self.images = []

    def play(self, row, item):
        app = self.scene.app
        view = app.television
        if row.state == "radio":
            index = next(i for i, s in enumerate(view.presets) if s.key == row.identity)
            self.scene.dismiss()
            view.open_station(index)
            app.render()
            view.tick(force=True)
            return
        self.scene.dismiss()
        view.channel = row.sid
        view.item = item
        view.heading = row.title
        view.go(
            "recordings" if item else "channels",
            view.tv.recordings.index(item) if item else 0,
        )
        view.choice = 0
        view.dialog = ("continue" if item else "watch",)
        view.press("green")
        app.render()

    def input(self, button):
        t = self.tools
        if not t.panel:
            return False
        rows = t.panel[1]
        if button == "green":
            if t.pending:
                t.commit(self.play)
            elif rows and t.panel[2] == "list":
                row = rows[t.focus]
                action = {
                    "guide": "regarder" if t.news_choice else "programmer",
                    "scheduled": "annuler",
                    "recording": "annuler",
                    "recorded": "lire",
                    "radio": "ecouter",
                }.get(row.state, "supprimer")
                t.execute(
                    {
                        "action": action,
                        "ref": list(t.refs)[
                            t.focus + (t.radio_offset if row.state == "radio" else 0)
                        ],
                    },
                    self.scene.session.last_user,
                    "",
                    remote=True,
                )
            else:
                t.panel = None
        elif button in ("left", "right"):
            if t.pending or not rows or t.panel[2] != "list":
                t.pending = t.panel = None
            elif rows[0].state == "radio":
                index = (
                    t.radio_offset + t.focus + (1 if button == "right" else -1)
                ) % len(t.radio_rows)
                t.radio_offset = index // 4 * 4
                t.page = index // 4 + 1
                t.focus = index % 4
                t.panel = (
                    t.panel[0],
                    tuple(t.radio_rows[t.radio_offset : t.radio_offset + 4]),
                    "list",
                    len(t.radio_rows) > 4,
                )
            else:
                t.focus = (t.focus + (1 if button == "right" else -1)) % len(rows)
        else:
            return False
        return True

    def poll_playback(self):
        t = self.tools
        t.poll()
        if t.pending and t.pending[0] in ("regarder", "lire", "ecouter"):
            return t.commit(self.play) is None
        return False

    def update(self):
        if self.poll_playback():
            return
        t = self.tools
        key = t.sequence, t.focus, t.page, bool(t.panel)
        if self.key == key:
            return
        self.key = key
        c, w, h = self.canvas, self.w, self.h
        c.delete("tv-results")
        self.images.clear()
        if not t.panel:
            return
        label, rows, tone, more = t.panel
        accent = {"success": "#65e4af", "warning": "#ffae95", "prompt": "#ffda56"}.get(
            tone, "#93e6eb"
        )
        y = 0.15 if len(rows) > 2 else 0.245
        self.text(0.396, y, local_label(t.language, label), 0.038, accent, 0.55)
        if more:
            self.text(0.855, y, f"Page {t.page}  ›", 0.023, "#a8bdda", 0.106)
        for i, row in enumerate(rows):
            cy = y + 0.104 + i * 0.124
            selected = (i == t.focus and tone == "list") or tone == "prompt"
            border = "#ffda56" if selected else accent if tone != "list" else "#304458"
            bg = (
                "#143b35" if tone == "success" else "#21334b" if selected else "#142337"
            )
            x1, x2 = 0.39 * w, 0.967 * w
            y1, y2 = (cy - 0.055) * h, (cy + 0.055) * h
            radius = h * 0.017
            c.create_polygon(
                x1 + radius,
                y1,
                x2 - radius,
                y1,
                x2,
                y1,
                x2,
                y1 + radius,
                x2,
                y2 - radius,
                x2,
                y2,
                x2 - radius,
                y2,
                x1 + radius,
                y2,
                x1,
                y2,
                x1,
                y2 - radius,
                x1,
                y1 + radius,
                x1,
                y1,
                smooth=True,
                fill=bg,
                outline=border,
                width=max(2, round(h * (0.004 if selected else 0.0015))),
                tags="tv-results",
            )
            self.text(
                0.404,
                cy,
                str(row.sid if row.state == "radio" else i + 1)
                if tone == "list"
                else "•",
                0.032,
                border if selected else accent,
                0.03,
            )
            if row.state == "radio":
                self.text(0.45, cy - 0.022, row.name, 0.033, "#ffffff", 0.49)
                self.text(0.45, cy + 0.022, row.title, 0.024, "#bcd1e8", 0.49)
                continue
            self.logo(row.name, cy)
            if row.name.upper().endswith("HD"):
                self.text(0.488, cy + 0.036, "HD", 0.014, "#96deff", 0.027)
            start = datetime.fromtimestamp(row.start)
            date = (
                (("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun") if t.language == "en" else DAYS)[start.weekday()]
                + " "
                + start.strftime("%d/%m  ·  %H:%M")
                + " – "
                + datetime.fromtimestamp(row.end).strftime("%H:%M")
            )
            state = local_label(t.language, STATES.get(row.state, "")) if tone == "list" else ""
            self.text(0.519, cy - 0.022, row.title, 0.031, "#ffffff", 0.433)
            self.text(
                0.519,
                cy + 0.022,
                date + ("   ·   " + state if state else ""),
                0.024,
                "#bcd1e8",
                0.433,
            )
        if (
            tone == "list"
            and rows
            and (
                len(rows) < 4
                or not (self.scene.app.model.config or {}).get("astrid_captions")
            )
        ):
            self.text(
                0.396,
                y + 0.104 + len(rows) * 0.124 - 0.018,
                local_label(t.language, "‹   ›   Choisir       ●   Sélectionner"),
                0.023,
                "#95e2cf",
                0.55,
            )
        if tone == "prompt":
            hint = (
                "Dites « oui » ou appuyez sur le bouton vert"
                if t.pending[0] == "programmer"
                else "Bouton vert pour confirmer"
            )
            self.text(0.394, y + 0.207, local_label(t.language, hint), 0.029, "#65e4af", 0.56)
            self.text(
                0.394, y + 0.258, local_label(t.language, "←   →    Ne rien modifier"), 0.024, "#bcd1e8", 0.56
            )

    def text(self, x, y, text, size, color, limit):
        font = Font(
            root=self.canvas,
            family=self.scene.app.font_family,
            size=-round(self.h * size),
            weight="bold",
        )
        text = " ".join(text.split())
        if font.measure(text) > limit * self.w:
            font.configure(size=-round(self.h * size * 0.8))
        if font.measure(text) > limit * self.w:
            lo, hi = 0, len(text)
            while lo + 1 < hi:
                mid = (lo + hi) // 2
                if font.measure(text[:mid] + "…") <= limit * self.w:
                    lo = mid
                else:
                    hi = mid
            text = text[:lo] + "…"
        self.images.append(font)
        self.canvas.create_text(
            self.w * x,
            self.h * y,
            text=text,
            font=font,
            fill=color,
            anchor="w",
            tags="tv-results",
        )

    def logo(self, name, y):
        data = self.tools.tv.logos.get(name)
        if data:
            try:
                with Image.open(
                    BytesIO(b64decode(data, validate=True)), formats=["PNG"]
                ) as src:
                    if src.width * src.height > 2000000:
                        raise ValueError()
                    img = src.convert("RGBA")
                    img = img.crop(img.getbbox())
                    img.thumbnail(
                        (round(self.w * 0.067), round(self.h * 0.064)),
                        Image.Resampling.LANCZOS,
                    )
                    photo = ImageTk.PhotoImage(img)
                self.images.append(photo)
                self.canvas.create_image(
                    self.w * 0.47, self.h * y, image=photo, tags="tv-results"
                )
                return
            except (OSError, ValueError, Image.DecompressionBombError):
                pass
        self.text(0.436, y, name, 0.021, "#ffffff", 0.073)
