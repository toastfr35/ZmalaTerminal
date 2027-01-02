"""Remote-driven television views on the Terminal's existing Tk display."""

from base64 import b64decode
from io import BytesIO
from datetime import datetime
from pathlib import Path
import time
import tkinter as tk
from PIL import Image, ImageDraw, ImageTk

from zmala_terminal.common.model import State
from zmala_terminal.common.ui.scene import ART, date_label
from zmala_terminal.common.television import Television, recording_readable
from zmala_terminal.common.theme import ACCENT, FG, MUTED

NIGHT = "#0c1120"
SELECTION_WEIGHT = 1.25
ROW_FOCUS = "#ffe44d"
MENU = ("channels", "recordings", "family", "power")
TEXT = {
    "channels": ("TV channels", "Chaînes TV"),
    "recordings": ("Recordings", "Enregistrements"),
    "family": ("Family calls", "Appels famille"),
    "power": ("Power off", "Éteindre la TV"),
    "watch": ("Watch", "Regarder"),
    "guide": ("See guide", "Voir le guide"),
    "book": ("Record", "Enregistrer"),
    "leave": ("Do not record", "Ne pas enregistrer"),
    "cancel": ("Cancel recording", "Annuler l’enregistrement"),
    "keep": ("Keep", "Conserver"),
    "planned": ("Leave as planned", "Maintenir la programmation"),
    "delete": ("Delete", "Supprimer"),
    "delete_question": ("Delete this recording?", "Supprimer cet enregistrement ?"),
    "play": ("Play", "Lire"),
    "resume": ("Resume", "Reprendre"),
    "continue": ("Resume at", "Reprendre à"),
    "restart": ("From the beginning", "Depuis le début"),
    "back": ("Back", "Retour"),
    "return_tv": ("Back to TV", "Retour à la TV"),
    "now": ("Now", "En ce moment"),
    "next": ("Next", "Ensuite"),
    "day": ("Day", "Jour"),
    "start": ("Start", "Début"),
    "duration": ("Duration", "Durée"),
    "title": ("Title", "Titre"),
    "empty": ("No listings available", "Aucun programme disponible"),
    "scheduled": ("Scheduled", "Programmé"),
    "recording": ("Recording", "En cours"),
    "recorded": ("Recorded", "Enregistré"),
    "failed": ("Failed", "Échec"),
    "scan_tv": ("Scan channels", "Rechercher les chaînes"),
    "view_tv": ("TV viewing", "Télévision"),
    "Scanning": ("Scanning…", "Recherche…"),
    "recording_busy": ("Recording in progress", "Enregistrement en cours"),
    "until": ("until", "jusqu’à"),
    "tuner_busy": ("Channel scan in progress", "Recherche des chaînes en cours"),
    "try_after_scan": (
        "Choose Watch again when the scan finishes.",
        "Sélectionnez Regarder à la fin de la recherche.",
    ),
    "dismiss": ("OK", "OK"),
    "Scan queued": ("Scan queued", "En attente"),
    "No channels found": ("No channels found", "Aucune chaîne trouvée"),
    "one_recording": (
        "Only one programme can be recorded at a time.",
        "Un seul programme peut être enregistré à la fois.",
    ),
    "Recording conflict": ("Recording conflict", "Conflit d’enregistrement"),
    "Playback ended": ("Playback ended", "Lecture terminée"),
    "USB unavailable": (
        "USB drive unavailable. Connect the recording drive.",
        "Clé USB indisponible. Branchez la clé d’enregistrement.",
    ),
    "USB full": ("Not enough space on the USB drive.", "Espace insuffisant sur la clé USB."),
    "Storage unavailable": ("Storage unavailable", "Stockage indisponible"),
    "Storage full": ("Not enough storage space", "Espace de stockage insuffisant"),
    "skipped": ("Recording skipped", "Enregistrement impossible"),
    "Recording interrupted": ("Recording interrupted", "Enregistrement interrompu"),
}


def phrase(language, key):
    if language == "fr" and key.startswith("Scanning "):
        return key.replace("Scanning ", "Recherche ")
    if language == "fr" and key.endswith(" channels"):
        return key.split()[0] + " chaînes"
    return TEXT.get(key, (key, key))[language == "fr"]


def stamp(seconds):
    return datetime.fromtimestamp(seconds).strftime("%H:%M")


def is_hd_service(name):
    return name.rstrip().upper().endswith("HD")


class ScrollingTitle(tk.Canvas):
    """Clip moving text to the selected cell."""

    def __init__(self, parent, key, text, font, height, overflow, scale):
        super().__init__(parent, highlightthickness=0, borderwidth=0, takefocus=False)
        self.key = key
        self.y = height / 2
        self.line = self.create_text(1, self.y, anchor="w", text=text, fill=FG, font=font)
        self.overflow = overflow
        self.speed = 54 * scale
        self.restart()

    def restart(self):
        self.coords(self.line, 1, self.y)
        self.started = time.monotonic() + 1
        self.timer = self.after(1000, self.advance)

    def advance(self):
        offset = min(self.overflow, max(0, time.monotonic() - self.started) * self.speed)
        self.coords(self.line, 1 - offset, self.y)
        if offset < self.overflow:
            self.timer = self.after(32, self.advance)
        else:
            self.timer = self.after(1000, self.restart)

    def destroy(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
        super().destroy()


# @llr LLR-TERM-CONFIG-019
class TelevisionView:
    def __init__(self, app):
        self.app = app
        self.tuner_present = Path("/dev/dvb/adapter0/frontend0").exists()
        self.tv = Television(app.enrollment.path.parent / "television")
        self.canvas = tk.Canvas(app.root, highlightthickness=0, bg=NIGHT)
        self.canvas.tag_bind("recordings-back", "<Button-1>", lambda event: self.press("red"))
        self.title_viewports = {}
        self.logo_images = {}
        self.page = "home"
        self.tv_selected = False
        self.index = self.channel = self.choice = self.card = 0
        self.dialog = ()
        self.signature = None
        self.images = []
        self.frames = {}
        self.art = {}
        self.covers = {}
        self.pictures = {}
        self.wake_after = self.due = 0
        self.power = None

    def configured(self):
        app = self.app
        return bool(app.configuration and not app.setup_stage and not app.update_client.locked)

    def show_startup(self):
        if self.tv.enabled and self.configured():
            self.draw()
            self.app.root.update_idletasks()

    def text(self, key):
        return phrase(self.app.language, key)

    def rows(self):
        if self.page == "home":
            return MENU
        if self.page == "channels":
            return self.tv.visible
        if self.page == "recordings":
            return self.tv.recordings
        if self.page == "guide":
            return self.shows(self.channel)
        return []

    def shows(self, sid):
        now = time.time()
        return sorted(
            show
            for show in self.tv.guide.get(sid, {}).values()
            if show[1] > now and show[0] < now + 7 * 86400
        )

    def restore_channel(self):
        stations = self.tv.visible
        self.index = next((i for i, station in enumerate(stations) if station["id"] == self.channel), 0)
        if stations:
            self.channel = stations[self.index]["id"]

    def go(self, page, index=0):
        self.clear_title_scroll()
        if page == "family" and getattr(self.app, "assistant", None):
            self.app.assistant.follow_default = True
        self.page, self.index = page, index
        if page == "channels":
            self.restore_channel()
        self.dialog = ()
        self.signature = None

    def back(self):
        if self.dialog:
            self.dialog = ()
        elif self.page == "guide":
            self.go("channels")
        else:
            self.tv.wanted = None
            self.go("home", self.card)

    def tv_shortcut_selected(self):
        if not self.tv.enabled or self.page != "family":
            return False
        return self.tv_selected or (not self.app.model.contacts and not getattr(self.app, "assistant", None))

    def press(self, button):
        if not self.tv.enabled or self.app.model.state != State.HOME:
            return False
        if self.page == "family":
            return_to_tv = button == "green" and self.tv_shortcut_selected()
            if not return_to_tv and button != "red":
                return False
            self.app.carousel_motion = None
            self.tv_selected = False
            self.go("home", 0 if return_to_tv else self.card)
            self.tick(force=True)
            return True
        self.tv.error = ""
        if self.page == "power":
            if time.monotonic() >= self.wake_after:
                self.send_power("wake")
                self.card = 0
                self.go("home")
        elif button == "red":
            self.back()
        elif self.page == "live" and self.tv.wanted and self.tv.wanted[0] == "play":
            self.tv.recording_button(button)
        elif button in ("left", "right"):
            step = 1 if button == "right" else -1
            if self.dialog:
                self.choice = (self.choice + step) % len(self.dialog)
            elif self.page == "live":
                self.change_channel(step)
            elif rows := self.rows():
                self.index = (self.index + step) % len(rows)
                if self.page == "channels":
                    self.channel = rows[self.index]["id"]
        elif button == "green":
            try:
                self.select()
            except (ValueError, StopIteration, OSError) as error:
                self.tv.error = str(error) or "empty"
                self.dialog = ()
        self.tick(force=True)
        return True

    def change_channel(self, step):
        tv = self.tv
        if not tv.wanted or tv.wanted[0] != "watch" or tv.active or tv.task == "scan":
            return
        stations = tv.visible
        current = tv.wanted[1]["id"]
        for index, station in enumerate(stations):
            if station["id"] == current:
                target = stations[(index + step) % len(stations)]
                self.channel = target["id"]
                tv.wanted = ("watch", target)
                return

    def send_power(self, action):
        from zmala_terminal.linux.tv_power import hdmi_commands

        if self.power is None:
            self.power = hdmi_commands()
            self.send = self.power.__enter__()
        self.send(action)

    def show_conflict(self):
        booking = self.tv.conflict(*self.programme[:2])
        if not booking:
            return False
        self.item = booking
        self.choice = 0
        self.dialog = ("conflict",)
        return True

    def select(self):
        if self.dialog:
            action = self.dialog[self.choice]
            self.dialog = ()
            if action == "watch":
                if not any(c["id"] == self.channel for c in self.tv.visible):
                    self.go("channels")
                    return
                if self.tv.task == "scan":
                    self.choice = 0
                    self.dialog = ("dismiss",)
                    return
                if self.tv.active and self.tv.active["channel"] != self.channel:
                    self.choice = 0
                    self.dialog = ("busy",)
                    return
                self.tv.wanted = ("watch", self.tv.station(self.channel))
                self.go("live")
            elif action == "guide":
                self.go("guide")
            elif action == "book" and not self.show_conflict():
                self.tv.schedule(self.channel, *self.programme)
            elif action == "delete":
                self.choice = 0
                self.dialog = ("keep", "confirm_delete")
            elif action in ("confirm_delete", "cancel") and self.item in self.tv.recordings:
                self.tv.remove(self.item, action == "cancel")
            elif action in ("play", "continue", "restart"):
                if action == "play" and self.tv.position_ms(self.item["id"]):
                    self.choice = 0
                    self.dialog = ("continue", "restart")
                    return
                if self.item.get("usb") and not self.tv.usb_asleep() and not recording_readable(self.tv.file(self.item)):
                    raise ValueError("USB unavailable")
                self.tv.restart_id = self.item["id"] if action == "restart" else None
                self.tv.resume_label = self.text("resume")
                self.tv.wanted = ("play", str(self.tv.file(self.item)))
                self.go("live")
            return
        if self.page == "live":
            self.back()
            return
        rows = self.rows()
        if not rows:
            return
        value = rows[min(self.index, len(rows) - 1)]
        self.choice = 0
        if self.page == "home":
            self.card = self.index
            self.go(value)
            if value == "family":
                self.tv_selected = False
                self.app.carousel_motion = None
                self.app.render()
            if value == "power":
                self.wake_after = time.monotonic() + 2
                self.send_power("standby")
        elif self.page == "channels":
            self.channel = value["id"]
            self.heading = value["name"]
            self.dialog = ("watch", "guide")
        elif self.page == "guide":
            self.programme = value
            self.heading = (
                self.tv.station(self.channel)["name"] + "   ·   " + stamp(value[0]) + "   " + value[2]
            )
            self.item = next(
                (
                    r
                    for r in self.tv.recordings
                    if r["channel"] == self.channel and r["start"] == value[0] and r["state"] == "scheduled"
                ),
                None,
            )
            if value[0] <= time.time():
                self.dialog = ("watch",)
            elif self.item:
                self.dialog = ("planned", "cancel")
            elif not self.show_conflict():
                self.dialog = ("book", "leave")
        elif self.page == "recordings":
            self.item = value
            self.heading = value["title"]
            if value["state"] in ("scheduled", "recording"):
                self.dialog = ("planned", "cancel")
            elif value["state"] == "failed":
                if value.get("storage_error"):
                    self.heading = value["title"] + "   ·   " + self.text(value["storage_error"])
                self.dialog = ("keep", "delete")
            else:
                self.dialog = ("play", "delete")

    def tick(self, force=False):
        app, tv = self.app, self.tv
        if not force and time.monotonic() < self.due:
            return
        self.due = time.monotonic() + 0.25
        available = (
            app.model.state == State.HOME
            and self.configured()
            and not app.settings_open
            and not app.settings_hold.capturing
        )
        if tv.wanted and available:
            app.action_sounds.cancel()
        tv.tick(app.configuration, available)
        if (
            available
            and tv.enabled
            and tv.storage_notice
            and not self.dialog
            and self.page in ("home", "channels", "guide", "recordings")
        ):
            self.storage_item = tv.storage_notice
            tv.storage_notice = None
            tv.error = ""
            self.dialog = ("storage",)
            self.choice = 0
        if self.dialog == ("dismiss",) and tv.task != "scan":
            self.dialog = ()
        if not tv.enabled:
            was_family = self.page == "family"
            self.go("home")
            if was_family:
                self.tv_selected = False
                app.carousel_motion = None
                app.render()
        if self.dialog == ("busy",) and not tv.active:
            self.dialog = ()
        if self.page == "guide" and not any(c["id"] == self.channel for c in tv.visible):
            self.go("channels")
        if self.page == "channels" and not self.dialog:
            self.restore_channel()
        if self.page == "live" and not tv.wanted:
            self.go("home")
        if not tv.enabled or not available or self.page == "family":
            self.clear_title_scroll()
            self.canvas.place_forget()
            self.signature = None
            if app.settings_open and app.settings_draft.key in ("view_tv", "scan_tv"):
                app.draw_settings()
            return
        signature = (
            self.page,
            self.index,
            self.dialog,
            self.choice,
            tv.status(),
            tv.guide_stamp,
            tv.error,
            tuple(c["name"] for c in tv.visible),
            len(tv.logos),
            getattr(app, "connection_drawn", None),
            str(tv.recordings),
            app.language,
            int(time.time() / 60),
            app.root.winfo_width(),
            app.root.winfo_height(),
        )
        if self.signature != signature or force:
            self.signature = signature
            self.draw()

    def draw(self):
        self.w, self.h = self.app.root.winfo_width(), self.app.root.winfo_height()
        if self.w < 100:
            return
        scale = min(self.w / 1280, self.h / 720)
        if getattr(self, "scale", None) != scale:
            self.covers.clear()
            self.pictures.clear()
            self.frames.clear()
        self.scale = scale
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.lift(self.canvas)
        if self.page not in ("channels", "guide") or self.dialog:
            self.clear_title_scroll()
        self.canvas.delete("all")
        self.images.clear()
        if self.page == "live":
            if self.tv.wanted and self.tv.wanted[0] == "watch":
                self.draw_tuning(self.tv.wanted[1])
            return
        if self.page == "power":
            return
        if not self.art:
            self.art = {key: Image.open(ART / (key + ".png")).convert("RGBA") for key in MENU}
            self.tape = Image.open(ART / "vhs.png").convert("RGBA")
        self.app.scene.background(self.canvas, self.w, self.h)
        self.app.draw_connectivity(bool(self.app.engine and self.app.engine.registered))
        self.draw_header()
        if self.page == "home":
            self.home()
        else:
            self.table()
        if self.dialog:
            self.popup()
        elif self.page == "recordings":
            self.back_button(
                (self.w - 116 * scale, self.h - 40 * scale), (192 * scale, 52 * scale), "recordings-back"
            )
        if self.tv.error:
            if self.page == "recordings":
                width = self.w - 264 * scale
                self.fit(width / 2 + 16 * scale, self.h - 40 * scale, self.text(self.tv.error), width)
            else:
                self.label((self.w / 2, self.h * 0.94), self.text(self.tv.error), (22, "#ff9999"))

    def clear_title_scroll(self):
        for viewport in getattr(self, "title_viewports", {}).values():
            viewport.destroy()
        self.title_viewports = {}

    def selected_title(self, column, identity, title, left, right, y, height, fill):
        font = ("DejaVu Sans", -max(1, int(25 * self.scale)), "bold")
        text = " ".join(title.splitlines())
        item = self.canvas.create_text((left + right) / 2, y, text=text, fill=FG, font=font)
        x1, _, x2, _ = self.canvas.bbox(item)
        width = max(1, int(right - left))
        overflow = x2 - x1 - width
        key = (identity, text, width, height)
        viewport = self.title_viewports.get(column)
        if viewport is not None and (overflow <= 0 or viewport.key != key):
            self.title_viewports.pop(column).destroy()
            viewport = None
        if overflow <= 0:
            return
        self.canvas.delete(item)
        if viewport is None:
            viewport = ScrollingTitle(self.canvas, key, text, font, height, overflow, self.scale)
            self.title_viewports[column] = viewport
        viewport.configure(bg=fill)
        self.canvas.create_window(left, y, anchor="w", window=viewport, width=width, height=height)

    def table(self):
        rows = self.rows()
        if not rows:
            self.clear_title_scroll()
            message = self.tv.status() if self.page == "channels" else "empty"
            self.label((self.w / 2, self.h / 2), self.text(message), (30, FG))
            return
        self.index = min(self.index, len(rows) - 1)
        start = max(0, min(self.index - 3, len(rows) - 8))
        w, h = self.w, self.h
        s = self.scale
        footer = 72 * s if self.page == "recordings" else 0
        pitch = (h - 132 * s - footer) / 8
        cols, headers = {
            "channels": ((0.06, 0.24, 0.61, 1), ("", "", "now", "next")),
            "guide": ((0.22, 0.33, 0.46, 1), ("day", "start", "duration", "title")),
            "recordings": ((0.16, 0.32, 0.5, 1), ("channels", "start", "", "title")),
        }[self.page]
        for left, right, title in zip((0, *cols), cols, headers):
            self.label(((left + right) * w / 2, 94 * s), self.text(title), (21, MUTED))
        if self.page == "guide":
            self.day_cells(rows[start : start + 8], pitch)
        row_left = cols[0] * w if self.page == "guide" else 12 * s
        for index, row in enumerate(rows[start : start + 8], start):
            y = 119 * s + (index - start) * pitch
            fill = ("#202226", "#2c2e32")[index % 2]
            if self.page == "channels":
                shows = self.shows(row["id"])
                titles = [s[2] for s in shows[:2]]
                if shows and shows[0][0] > time.time():
                    titles.insert(0, "—")
                values = [str(row.get("number") or "–"), row["name"], *(titles + ["—", "—"])[:2]]
            elif self.page == "guide":
                begin, end, title = row
                live = begin <= time.time()
                fill = "#16493f" if live else ("#192230", "#263949")[datetime.fromtimestamp(begin).day % 2]
                minutes = round((end - (time.time() if live else begin)) / 60)
                values = ["", stamp(begin), ("+ " if live else "") + str(minutes) + " min", title]
            else:
                fill = {
                    "recorded": "#124335",
                    "recording": "#70282e",
                    "scheduled": "#57491a",
                    "failed": "#52252a",
                }[row["state"]]
                name = next((c["name"] for c in self.tv.channels if c["id"] == row["channel"]), "—")
                values = [
                    name,
                    datetime.fromtimestamp(row["start"]).strftime("%d/%m %H:%M"),
                    self.text(row["state"]),
                    row["title"],
                ]
            self.canvas.create_rectangle(
                row_left,
                y,
                w - 20 * s,
                y + pitch - 4 * s,
                fill=fill,
                outline="",
            )
            for left, right, value in zip((0, *cols), cols, values):
                if left:
                    self.canvas.create_line(w * left, y + 3 * s, w * left, y + pitch - 7 * s, fill=NIGHT)
                x, width = (left + right) * w / 2, w * (right - left) - 24 * s
                station = (self.page == "channels" and left == cols[0]) or (
                    self.page == "recordings" and not left
                )
                if self.page == "channels" and station and is_hd_service(value):
                    # Reserve a corner even when a wide logo or a fallback name fills the cell.
                    badge_right = right * w - 7 * s
                    badge_bottom = y + pitch - 10 * s
                    self.hd_badge(badge_right, badge_bottom)
                    width -= 34 * s
                    x -= 17 * s
                if station and self.logo(value, x, y + pitch / 2, width, pitch - 16 * s):
                    continue
                if self.page == "guide" and left == cols[2] and index == self.index and not self.dialog:
                    marked = any(r["start"] == begin and r["channel"] == self.channel for r in self.tv.recordings)
                    right_edge = w - (100 if marked else 32) * s
                    self.selected_title("title", (self.channel, begin), value, left * w + 12 * s, right_edge,
                                              y + pitch / 2, pitch - 16 * s, fill)
                elif self.page == "channels" and left >= cols[1]:
                    edge = min(right * w, w - 20 * s)
                    if index == self.index and not self.dialog:
                        self.selected_title(left, row["id"], value, left * w + 12 * s, edge - 12 * s,
                                            y + pitch / 2, pitch - 16 * s, fill)
                    else:
                        self.fit((left * w + edge) / 2, y + pitch / 2, value, edge - left * w - 24 * s,
                                 truncate=True)
                else:
                    self.fit(x, y + pitch / 2, value, width)
            if self.page == "guide" and any(
                r["start"] == begin and r["channel"] == self.channel for r in self.tv.recordings
            ):
                self.picture((w - 64 * s, y + pitch / 2), self.tape, (59 * s, 34 * s))
        # Paint the frame above the dividers, keeping the guide's shared day cell outside it.
        y = 119 * s + (self.index - start) * pitch
        self.canvas.create_rectangle(row_left, y, w - 20 * s, y + pitch - 4 * s, outline=ROW_FOCUS, width=8 * s)
        if len(rows) > 8:
            self.canvas.create_line(
                w - 9 * s,
                120 * s + 8 * pitch * start / len(rows),
                w - 9 * s,
                120 * s + 8 * pitch * (start + 8) / len(rows),
                width=7 * s,
                fill=ACCENT,
                capstyle="round",
            )

    def day_cells(self, rows, pitch):
        from itertools import groupby

        s = self.scale
        y = 119 * s
        for day, group in groupby(rows, lambda r: date_label(self.app.language, r[0])):
            shows = list(group)
            height = pitch * len(shows)
            fill = ("#192230", "#263949")[datetime.fromtimestamp(shows[0][0]).day % 2]
            self.canvas.create_rectangle(
                12 * s, y, 0.22 * self.w, y + height - 4 * s, fill=fill, outline=""
            )
            self.fit(0.11 * self.w + 6 * s, y + height / 2, day, 0.22 * self.w - 25 * s)
            y += height

    def fit(self, x, y, text, width, *, truncate=False):
        if not text:
            return
        text = " ".join(text.splitlines())
        item = self.canvas.create_text(x, y, text=text, fill=FG)
        for size in range(25, 24 if truncate else 10, -1):
            self.canvas.itemconfigure(item, font=("DejaVu Sans", -int(size * self.scale), "bold"))
            a, _, b, _ = self.canvas.bbox(item)
            if b - a <= width:
                return item
        # Measure the actual prefix including the ellipsis. Broadcast titles
        # often mix wide letters and narrow punctuation.
        low, high = 0, len(text) - 1
        best = ""
        while low <= high:
            middle = (low + high) // 2
            candidate = text[:middle].rstrip() + "…"
            self.canvas.itemconfigure(item, text=candidate)
            a, _, b, _ = self.canvas.bbox(item)
            if b - a <= width:
                best = candidate
                low = middle + 1
            else:
                high = middle - 1
        self.canvas.itemconfigure(item, text=best)
        return item

    def popup(self):
        x, y = self.w / 2, self.h / 2
        self.tile((x, y), (0.82 * self.w, 0.56 * self.h), (NIGHT, True))
        if self.dialog == ("storage",):
            self.label((x, y - 0.19 * self.h), self.text("skipped"), (27, "#ff9999"))
            self.fit(x, y - 0.12 * self.h, self.storage_item["title"], 0.74 * self.w)
            self.fit(x, y - 0.055 * self.h, self.text(self.storage_item["storage_error"]), 0.74 * self.w)
            y += 0.055 * self.h
        elif self.dialog == ("conflict",):
            item = self.item
            name = next(
                (c["name"] for c in self.tv.channels if c["id"] == item["channel"]), str(item["channel"])
            )
            start, end = (datetime.fromtimestamp(item[k]) for k in ("start", "end"))
            finish = end.strftime("%H:%M" if start.date() == end.date() else "%d/%m %H:%M")
            self.label((x, y - 0.21 * self.h), self.text("Recording conflict"), (27, "#ff9999"))
            self.fit(x, y - 0.15 * self.h, self.text("one_recording"), 0.74 * self.w)
            self.fit(x, y - 0.085 * self.h, item["title"], 0.74 * self.w)
            self.fit(x, y - 0.03 * self.h, f"{name}  ·  {start:%d/%m %H:%M} – {finish}", 0.74 * self.w)
            y += 0.07 * self.h
        elif self.dialog == ("keep", "confirm_delete"):
            self.popup_heading(x, y)
            self.fit(x, y - 0.046 * self.h, self.text("delete_question"), 0.74 * self.w)
            y += 0.04 * self.h
        elif self.dialog == ("busy",):
            item = self.tv.active
            name = self.tv.station(item["channel"])["name"]
            self.fit(x, y - 0.19 * self.h, self.text("recording_busy"), 0.74 * self.w)
            self.fit(x, y - 0.125 * self.h, item["title"], 0.74 * self.w)
            self.fit(
                x,
                y - 0.055 * self.h,
                f"{name}  ·  {self.text('until')} {stamp(item['end'])}",
                0.74 * self.w,
            )
            y += 0.055 * self.h
        elif self.dialog == ("dismiss",):
            self.fit(x, y - 0.19 * self.h, self.text("tuner_busy"), 0.74 * self.w)
            self.fit(x, y - 0.125 * self.h, self.text("try_after_scan"), 0.74 * self.w)
            self.label((x, y - 0.055 * self.h), self.text(self.tv.status()), (25, "#71ddba"))
            y += 0.055 * self.h
        else:
            self.popup_heading(x, y)
        for i, key in enumerate(self.dialog):
            cx = x + (i - (len(self.dialog) - 1) / 2) * self.w * 0.38
            active = i == self.choice
            self.tile(
                (cx, y), (0.34 * self.w, 0.115 * self.h), ("#10583c" if active else "#192230", active)
            )
            label = self.text("dismiss" if key in ("busy", "conflict", "storage") else key)
            if key == "confirm_delete":
                label = self.text("delete")
            if key == "continue":
                minutes, seconds = divmod(self.tv.position_ms(self.item["id"]) // 1000, 60)
                label += f" {minutes} min {seconds:02d} s"
            self.fit(cx, y, label, 0.31 * self.w)
        self.back_button((x, y + 0.16 * self.h), (0.18 * self.w, 0.08 * self.h))

    def back_button(self, centre, size, tag=None):
        frame = self.tile(centre, size, ("#9f2438", False))
        text = self.label(centre, self.text("back"), (21, FG))
        if tag:
            self.canvas.addtag_withtag(tag, frame)
            self.canvas.addtag_withtag(tag, text)

    def popup_heading(self, x, y):
        station = self.item["channel"] if self.page == "recordings" else self.channel
        name = next((c["name"] for c in self.tv.channels if c["id"] == station), "")
        shown = self.logo(name, x, y - 0.19 * self.h, 0.22 * self.w, 0.11 * self.h)
        if not shown or self.page != "channels":
            heading = self.heading.removeprefix(name + "   ·   ") if shown else self.heading
            self.fit(x, y - (0.10 if shown else 0.15) * self.h, heading, 0.72 * self.w)

    def hd_badge(self, right, bottom):
        s = self.scale
        self.canvas.create_rectangle(
            right - 30 * s, bottom - 17 * s, right, bottom,
            fill="#284352", outline="#87b7c9", width=s,
        )
        self.label((right - 15 * s, bottom - 8.5 * s), "HD", (12, "#effaff"))

    def draw_tuning(self, station):
        now = time.time()
        listings = self.tv.guide.get(station["id"], {}).values()
        current = max((show for show in listings if show[0] <= now < show[1]), default=None)
        name = station["name"]
        x, y = self.w / 2, self.h * (0.43 if current else 0.5)
        artwork = self.logo(name, x, y, self.w * 0.32, self.h * 0.23)
        if not artwork:
            artwork = self.fit(x, y, name, self.w * 0.75)
        if artwork and is_hd_service(name):
            _, _, right, bottom = self.canvas.bbox(artwork)
            self.hd_badge(right, bottom + 19 * self.scale)
        if current:
            self.fit(x, self.h * 0.63, current[2], self.w * 0.84)

    def logo(self, name, x, y, width, height):
        if name not in self.tv.logos:
            return False
        if name not in self.logo_images:
            try:
                with Image.open(
                    BytesIO(b64decode(self.tv.logos[name], validate=True)), formats=["PNG"]
                ) as source:
                    if source.width * source.height > 2000000:
                        return False
                    artwork = source.convert("RGBA")
                    self.logo_images[name] = artwork.crop(artwork.getbbox())
            except (ValueError, OSError, Image.DecompressionBombError):
                return False
        artwork = self.logo_images[name]
        ratio = min(width / artwork.width, height / artwork.height)
        if ratio <= 0:
            return False
        return self.picture((x, y), artwork, (max(1, artwork.width * ratio), max(1, artwork.height * ratio)))

    def draw_header(self):
        x = 18
        if self.page == "guide":
            name = self.tv.station(self.channel)["name"]
            if self.logo(name, 73 * self.scale, 36 * self.scale, 110 * self.scale, 46 * self.scale):
                x = 152
            else:
                self.fit(106 * self.scale, 36 * self.scale, name, 176 * self.scale)
                x = 220
        self.app.scene.header(self.canvas, self.w, self.images, x)

    def label(self, point, title, style):
        size, color = style
        return self.canvas.create_text(
            *point, text=title, fill=color, font=("Segoe UI", -int(size * self.scale), "bold")
        )

    def picture(self, point, source, size):
        dimensions = tuple(map(int, size))
        key = (id(source), dimensions)
        photo = self.pictures.get(key)
        if photo is None:
            photo = ImageTk.PhotoImage(source.resize(dimensions))
            # Keep small row logos and badges, never a whole set of large tuning screens.
            if dimensions[0] * dimensions[1] <= 40000:
                if len(self.pictures) >= 64:
                    self.pictures.pop(next(iter(self.pictures)))
                self.pictures[key] = photo
        self.images.append(photo)
        return self.canvas.create_image(*point, image=photo)

    def home(self):
        w, h = self.w, self.h
        colours = ("#124579", "#502578", "#80382a", "#193a64")
        for i, item in enumerate(MENU):
            x = w * (0.14 + i * 0.24)
            width = min(0.215 * w, 0.49 * h)
            y = h * 0.55
            self.tile((x, y), (width, width * 1.12), (colours[i], i == self.index))
            self.cover((x, y - width * 0.226), self.art[item], (width, width * 2 / 3))
            self.label((x, y + width * 0.335), self.text(item), (23, FG))

    def cover(self, point, source, size):
        width, height = map(int, size)
        key = (id(source), width, height)
        if key in self.covers:
            self.canvas.create_image(*point, image=self.covers[key])
            return
        radius = round(20 * self.scale)
        mask = Image.new("L", (width * 3, height * 3))
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, width * 3 - 1, height * 3 + radius * 3), radius * 3, fill=255
        )
        artwork = source.resize((width, height))
        artwork.putalpha(mask.resize(artwork.size, Image.Resampling.LANCZOS))
        self.covers[key] = ImageTk.PhotoImage(artwork)
        self.canvas.create_image(*point, image=self.covers[key])

    def tile(self, centre, size, style):
        width, height = map(int, size)
        fill, active = style
        key = (width, height, fill, active)
        if key in self.frames:
            return self.canvas.create_image(*centre, image=self.frames[key], tags="card-frame")
        pad = round(9 * self.scale)
        radius = round(20 * self.scale)
        bounds = width + 2 * pad, height + 2 * pad
        frame = Image.new("RGBA", (bounds[0] * 3, bounds[1] * 3))
        pen = ImageDraw.Draw(frame)

        def rounded(inset, colour):
            edge = round(3 * inset)
            pen.rounded_rectangle(
                (edge, edge, frame.width - edge - 1, frame.height - edge - 1),
                round((radius + pad - inset) * 3),
                fill=colour,
            )

        if active:
            rounded(0, ACCENT)
            rounded(5 * self.scale * SELECTION_WEIGHT, NIGHT)
        rounded(pad, fill)
        photo = ImageTk.PhotoImage(frame.resize(bounds, Image.Resampling.LANCZOS))
        self.frames[key] = photo
        return self.canvas.create_image(*centre, image=photo, tags="card-frame")
