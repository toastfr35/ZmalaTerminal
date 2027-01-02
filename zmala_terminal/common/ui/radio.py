"""Radio card, favourite selection and hands-free audio-only screen."""

from pathlib import Path
import time
import tkinter as tk
from PIL import Image, ImageOps
from zmala_terminal.common.model import State
from zmala_terminal.common.theme import FG, MUTED
from zmala_terminal.common.ui.television import TelevisionView, MENU
from zmala_terminal.common.radio import Player, stations_from

HERE = Path(__file__).resolve().parents[1] / "assets" / "radio"
BLANK_AFTER = 30
CARDS = (MENU[0], "radio", *MENU[1:])
TEAL = "#74e7ce"


# @llr LLR-TERM-CONFIG-019
class RadioHub(TelevisionView):
    def __init__(self, app):
        super().__init__(app)
        self.presets = ()
        self.blank = False
        self.playing_since = None
        self.radio = Player()
        self.canvas.tag_bind(
            "radio-back", "<Button-1>", lambda event: app.physical_press("red")
        )
        self.last_station = 0
        self.radio_stamp = None
        self.paused = False
        self.logos = {}
        self.receiver = None

    def load_art(self):
        if self.receiver is not None:
            return
        for key in (
            "franceinter",
            "franceinfo",
            "franceculture",
            "francemusique",
            "europe",
            "fip",
        ):
            extension = "jpg" if key == "europe" else "png"
            with Image.open(HERE / f"{key}.{extension}") as image:
                self.logos[key] = image.convert("RGBA")
        with Image.open(HERE / "receiver.png") as image:
            self.receiver = ImageOps.fit(image.convert("RGBA"), (720, 480), bleed=0.07)

    def configured_stations(self):
        return stations_from(self.app.model.config)

    def update_stations(self, stations):
        previous = self.presets
        if previous == stations:
            return False
        self.presets = stations
        if bool(previous) != bool(stations):
            old = CARDS if previous else MENU
            new = CARDS if stations else MENU

            def remap(index):
                item = old[index]
                return new.index(item) if item in new else 0

            self.card = remap(self.card)
            if self.page == "home":
                self.index = remap(self.index)
        if self.page in ("radio", "listen"):
            current = previous[self.index]
            if not stations:
                self.go("home")
            else:
                index = next(
                    (i for i, item in enumerate(stations) if item.key == current.key),
                    None,
                )
                self.index = self.last_station = index or 0
                if self.page == "listen" and (
                    index is None or stations[index].url != current.url
                ):
                    self.go("radio")
        else:
            self.last_station = 0
        return True

    def rows(self):
        if self.page == "home" and self.presets:
            return CARDS
        if self.page == "radio":
            return self.presets
        return super().rows()

    def clickable(self, x, y, width, height, index):
        def choose(event):
            self.index = index
            self.app.physical_press("green")

        item = self.canvas.create_rectangle(
            x - width / 2,
            y - height / 2,
            x + width / 2,
            y + height / 2,
            outline="",
            fill="",
        )
        self.canvas.tag_bind(item, "<Button-1>", choose)

    def home(self):
        if not self.presets:
            return super().home()
        self.load_art()
        colors = ("#124579", "#08655e", "#502578", "#80382a", "#193a64")
        width = min(0.17 * self.w, 0.43 * self.h)
        for i, item in enumerate(CARDS):
            x, y = self.w * (0.118 + 0.191 * i), self.h * 0.54
            self.tile((x, y), (width, width * 1.12), (colors[i], i == self.index))
            self.cover(
                (x, y - width * 0.226),
                self.receiver if item == "radio" else self.art[item],
                (width, width * 2 / 3),
            )
            self.label(
                (x, y + width * 0.335),
                "Radio" if item == "radio" else self.text(item),
                (22, FG),
            )
            self.clickable(x, y, width, width * 1.12, i)

    def go(self, page, index=0):
        if self.page == "listen" and page != "listen":
            self.blank = False
            self.playing_since = None
            self.radio.stop()
            self.paused = False
        if page == "radio":
            index = self.last_station
        super().go(page, index)

    def select(self):
        if self.page == "radio" and not self.dialog:
            self.open_station(self.index)
        else:
            super().select()

    def open_station(self, index):
        self.card = CARDS.index("radio")
        self.last_station = index
        self.go("listen", index)
        self.start_station()

    def press(self, button):
        if self.page != "listen" or self.app.model.state != State.HOME:
            return super().press(button)
        if button in ("red", "green"):
            self.go("radio")
        elif button in ("left", "right"):
            self.index = (self.index + (1 if button == "right" else -1)) % len(
                self.presets
            )
            self.last_station = self.index
            self.start_station()
        self.tick(force=True)
        return True

    def start_station(self):
        self.blank = False
        self.playing_since = None
        self.app.action_sounds.cancel()
        self.radio.play(self.presets[self.index])

    def wake_radio(self):
        if self.page != "listen":
            return False
        self.playing_since = time.monotonic()
        if not self.blank:
            return False
        self.blank = False
        self.tick(force=True)
        return True

    def update_screen(self, now):
        if self.radio.status != "En direct":
            self.playing_since = None
            self.blank = False
        elif self.playing_since is None:
            self.playing_since = now
        elif not self.blank and now - self.playing_since >= BLANK_AFTER:
            if self.radio.overlay:
                self.app.volume_control.dismiss()
            self.blank = True

    def draw(self):
        if self.page == "listen" and self.blank:
            self.canvas.delete("all")
            self.images.clear()
            self.canvas.configure(bg="black")
            self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
            tk.Misc.lift(self.canvas)
            return
        super().draw()

    def tick(self, force=False):
        if not force and time.monotonic() < self.due:
            return
        force = self.update_stations(self.configured_stations()) or force
        if self.page == "listen":
            available = (
                self.app.model.state == State.HOME
                and self.configured()
                and not self.app.settings_open
                and not self.app.settings_hold.capturing
            )
            if not available and not self.paused:
                self.radio.stop()
                self.paused = True
            elif available and self.paused:
                self.paused = False
                self.start_station()
            self.update_screen(time.monotonic())
            stamp = (
                self.blank,
                self.radio.status,
                self.radio.title,
                self.radio.overlay,
                self.radio.volume,
            )
            if stamp != self.radio_stamp:
                force = True
                self.radio_stamp = stamp
        super().tick(force)

    def logo_tile(self, station, x, y, size):
        self.load_art()
        if station.key in self.logos:
            self.picture(
                (x, y), self.logos[station.key], (size * self.scale, size * self.scale)
            )
            return
        initials = "".join(word[0] for word in station.name.split()[:3]).upper()
        self.label((x, y), initials, (int(size * 0.42), TEAL))

    def table(self):
        if self.page == "radio":
            self.stations()
        elif self.page == "listen":
            self.listening()
        else:
            super().table()

    def stations(self):
        w, h, s = self.w, self.h, self.scale
        self.label((w * 0.5, h * 0.165), "Radio", (38, FG))
        for i, station in enumerate(self.presets):
            row, col = divmod(i, 6)
            columns = min(6, len(self.presets) - 6 * row)
            x = w * (0.5 + (col - (columns - 1) / 2) * 0.158)
            y = h * (0.515 if len(self.presets) <= 6 else 0.38 + 0.30 * row)
            active = i == self.index
            self.tile(
                (x, y),
                (w * 0.138, 168 * s),
                ("#135354" if active else "#1b2a40", active),
            )
            self.logo_tile(station, x, y - 19 * s, 94)
            self.fit(x, y + 53 * s, station.name, w * 0.127)
            self.clickable(x, y, w * 0.138, 168 * s, i)
        station = self.presets[self.index]
        caption = (
            station.name
            if station.genre == "France"
            else station.genre + "   ·   France"
        )
        self.fit(w * 0.5, h * 0.882, caption, w * 0.62)
        self.back_button((w - 115 * s, h * 0.91), (185 * s, 48 * s), "radio-back")

    def listening(self):
        w, h, s = self.w, self.h, self.scale
        station = self.presets[self.index]
        active = self.radio.status == "En direct"
        self.label(
            (w * 0.5, h * 0.184),
            "●   " + self.radio.status,
            (25, TEAL if active else "#ffd476"),
        )
        self.tile(
            (w * 0.5, h * 0.414),
            (242 * s, 242 * s),
            ("#17263b", False),
        )
        self.logo_tile(station, w * 0.5, h * 0.414, 202)
        if len(station.name) > 34:
            self.fit(w * 0.5, h * 0.671, station.name, w * 0.9, truncate=True)
        else:
            self.label((w * 0.5, h * 0.671), station.name, (46, FG))
        title = self.radio.title or station.genre
        self.canvas.create_text(
            w * 0.5,
            h * 0.777,
            text=title[:85] + ("…" if len(title) > 85 else ""),
            width=0.86 * w,
            justify="center",
            fill=MUTED,
            font=("Segoe UI", -round(24 * s), "bold"),
        )
        if self.radio.overlay:
            x, y = w * 0.5, h * 0.918
            self.label((x - 183 * s, y), "Volume", (20, FG))
            self.canvas.create_line(
                x - 120 * s,
                y,
                x + 120 * s,
                y,
                fill="#364966",
                width=11 * s,
                capstyle="round",
            )
            self.canvas.create_line(
                x - 120 * s,
                y,
                x + (-120 + 2.4 * self.radio.volume) * s,
                y,
                fill=TEAL,
                width=11 * s,
                capstyle="round",
            )
            self.label((x + 175 * s, y), f"{self.radio.volume} %", (20, FG))
        else:
            self.label(
                (w * 0.5, h * 0.918), "‹     Changer de station     ›", (21, TEAL)
            )
        self.back_button((w - 115 * s, h * 0.918), (185 * s, 48 * s), "radio-back")
