"""Run with python -m tests.support.terminal.tv_preview from the repository root."""
import argparse
from itertools import groupby
from contextlib import nullcontext
from datetime import datetime
import sys
import time
import tkinter as tk
from PIL import Image, ImageDraw, ImageOps, ImageTk

from tests.support.terminal.settings_preview import MemoryConfiguration
from tests.support.terminal.tv_art import ASSETS, channel_logo, landscape, menu_art
from tests.support.terminal.tv_listings import CHANNELS, LOGOS, french_date, french_day, header_date, schedule
from tests.support.terminal.tv_navigation import MENU, Navigation, Page
from tests.support.terminal.tv_power import hdmi_commands
from tests.support.terminal.ui_fixture import terminal_fixture
from zmala_terminal.common.local_settings import FIELDS, SETTINGS_PAGES, SettingsDraft
from zmala_terminal.common.model import State
from zmala_terminal.common.theme import ACCENT, FG, GREEN, MUTED, PANEL, RED

KEYS = {'Left': 'left', 'Right': 'right', 'Up': 'left', 'Down': 'right', 'Return': 'green', 'Escape': 'red',
        'space': 'middle', 'F2': 'toggle', 'i': 'incoming'}
SLIDE_KEYS = {'Prior': 'left', 'Next': 'right', 'Left': 'left', 'Right': 'right'}
SLIDE_HOLD_SECONDS = .65
NIGHT = '#0c1120'
SELECTED_ACTION = '#10583c'
GUIDE_GREYS = ('#202226', '#2c2e32')


def preview_draft() -> SettingsDraft:
    draft = SettingsDraft(server_active=False)
    draft.fields_order = tuple(key for key in FIELDS if key not in SETTINGS_PAGES)
    return draft


class Preview:
    def __init__(self, app, send_power=None, *, presenter=False):
        self.presenter = presenter
        self.slide_started = {}
        self.send_power = send_power
        self.pending_power = None
        self.wake_after = 0
        self.blocked_keys = set()
        self.power_error = None
        self.app = app
        contacts = app.model.config['contacts']
        extra = [dict(contacts[0], id=name, name=name.title(), sip_uri=f'sip:{name}@family.test')
                 for name in ('david', 'emma')]
        app.apply_config(dict(app.model.config, contacts=contacts+extra, language='fr', configuration_version=2))
        app.render()
        self.clock = tk.Label(app.top, fg=FG, bg='black', font=('Segoe UI', -23, 'bold'))
        self.clock_text = ''
        self.logos = [channel_logo(key) for key in LOGOS]
        self.station_marks = [ImageTk.PhotoImage(ImageOps.contain(logo, (100, 46))) for logo in self.logos]
        self.nav = Navigation(app.model)
        self.nav.toggle_tv()
        self.canvas = tk.Canvas(app.root, highlightthickness=0, bg=NIGHT)
        self.linen = Image.open(ASSETS/'linen.png').convert('RGB')
        self.backdrop = None
        self.art = dict(zip(MENU, menu_art(), strict=True))
        self.scenes = [landscape(i) for i in range(9)]
        self.images = []
        self.positions = {(page, i): 0.0 for page in (Page.LIVE, Page.PLAYER)
                          for i in range(len(CHANNELS))}
        tk.Label(app.video, text='Appel simulé   ·   Échap pour raccrocher', bg=NIGHT, fg=FG,
                 font=('Segoe UI', 23)).place(relx=.5, rely=.5, anchor='center')
        self.last_frame = time.monotonic()
        self.banner_until = 0
        self.restore_window = False
        app.configuration = MemoryConfiguration(app.model.config, app.test_directory/'ringtones')
        app.new_settings_draft = preview_draft
        self.app.action = self.simulate
        self.escape_down = False
        self.enter_down = False
        app.root.bind('<KeyRelease>', self.release_blocked, add='+')
        app.root.bind('<KeyRelease-Return>', self.release_enter)
        app.root.bind('<KeyRelease-space>', self.release_volume)
        app.root.bind('<KeyRelease-Escape>', self.release_escape)
        app.root.bind('<FocusOut>', self.focus_lost)
        app.root.protocol('WM_DELETE_WINDOW', app.root.quit)
        app.root.bind('<KeyPress>', self.key)
        app.root.bind('<Configure>', self.resize)
        self.draw()
        self.tick()

    def release_blocked(self, event):
        self.blocked_keys.discard(event.keysym)
        started = self.slide_started.pop(event.keysym, None)
        if started is not None:
            direction = SLIDE_KEYS[event.keysym]
            if time.monotonic()-started >= SLIDE_HOLD_SECONDS:
                self.press('green' if direction == 'right' else 'red')
            else:
                self.press(direction)

    def key(self, event):
        if event.keysym in self.blocked_keys:
            return
        if self.presenter and event.keysym in SLIDE_KEYS:
            if self.nav.page == Page.POWER:
                self.blocked_keys.add(event.keysym)
                self.press(SLIDE_KEYS[event.keysym])
            else:
                self.slide_started.setdefault(event.keysym, time.monotonic())
            return
        if self.nav.page == Page.POWER and event.keysym in KEYS:
            if event.keysym == 'Return' and self.enter_down:
                return
            self.blocked_keys.add(event.keysym)
            self.press(KEYS[event.keysym])
            return
        if event.keysym == 'Return':
            if self.enter_down:
                return
            self.enter_down = True
        if event.keysym == 'Escape':
            if self.escape_down:
                return
            self.escape_down = True
            if (self.nav.page in (Page.HOME, Page.FAMILY) and
                    self.app.model.state == State.HOME and not self.app.settings_open):
                self.app.settings_hold.start(time.monotonic())
                return
        if self.nav.page == Page.LIVE and event.keysym == 'space' and self.nav.adjusting:
            return
        if event.keysym == 'F11':
            if self.nav.page in (Page.LIVE, Page.POWER):
                return
            root = self.app.root
            root.attributes('-fullscreen', not root.attributes('-fullscreen'))
        elif (event.keysym in ('Prior', 'Next') and self.nav.page == Page.PROGRAMMES
              and self.app.model.state == State.HOME and not self.nav.dialog):
            self.nav.jump_day(1 if event.keysym == 'Next' else -1)
            self.draw()
        elif event.keysym in KEYS:
            self.press(KEYS[event.keysym])

    def release_escape(self, event):
        self.release_blocked(event)
        self.escape_down = False
        hold = self.app.settings_hold
        if hold.started is None:
            return
        now = time.monotonic()
        if now - hold.started >= hold.HOLD_SECONDS:
            self.app.tick_settings_access(now)
            return
        short = now - hold.started < hold.PROGRESS_AFTER_SECONDS
        self.app.cancel_settings_hold()
        if short:
            self.press('red')
        else:
            self.draw()

    def release_enter(self, event):
        self.release_blocked(event)
        self.enter_down = False

    def release_volume(self, event):
        self.release_blocked(event)
        if self.nav.page == Page.LIVE:
            self.nav.adjusting = False

    def focus_lost(self, event):
        self.slide_started.clear()
        self.blocked_keys.clear()
        if self.nav.page == Page.LIVE:
            self.nav.adjusting = False
        self.enter_down = False
        self.escape_down = False
        if self.app.settings_hold.started is not None:
            self.app.cancel_settings_hold()
            self.draw()

    def resize(self, event):
        if event.widget == self.app.root and self.canvas.winfo_ismapped():
            self.draw()

    def simulate(self, action):
        if action in ('dial', 'answer'):
            self.app.model.connected()
        elif action in ('decline', 'end'):
            self.app.model.ended()

    def power(self, action: str) -> None:
        if self.send_power:
            self.pending_power = self.send_power(action)
        if action == 'standby':
            self.wake_after = time.monotonic()+2
        else:
            self.nav.wake()

    def poll_power(self) -> None:
        if not self.pending_power or not self.pending_power.done():
            return
        error = self.pending_power.exception()
        self.pending_power = None
        if error:
            self.nav.wake()
            self.power_error = 'Erreur HDMI-CEC · Appuyez pour réessayer'
            self.draw()

    def press(self, key: str) -> None:
        if self.power_error:
            self.power_error = None
            if key != 'incoming':
                self.power('wake')
                self.draw()
                return
        if self.nav.page == Page.POWER:
            if key == 'incoming':
                self.power('wake')
            elif time.monotonic() < self.wake_after:
                return
            else:
                self.power('wake')
                self.draw()
                return
        if self.pending_power and key != 'incoming' and self.app.model.state == State.HOME:
            return
        model = self.app.model
        self.app.cancel_settings_hold()
        if self.app.settings_open and key != 'incoming':
            if key in ('left', 'right', 'green', 'red'):
                self.app.press(key)
        elif key == 'toggle':
            self.nav.toggle_tv()
        elif key == 'incoming':
            self.slide_started.clear()
            if model.incoming('alice', 'family.test'):
                self.nav.adjusting = False
        elif model.state != State.HOME or (
                self.nav.page == Page.FAMILY and (key != 'red' or not self.nav.enabled)):
            if key != 'middle':
                self.app.press(key)
        else:
            self.nav.navigate(key)
            if self.nav.page == Page.POWER:
                self.power('standby')
        self.draw()

    def draw(self) -> None:
        root = self.app.root
        if self.nav.page in (Page.LIVE, Page.POWER):
            if not root.attributes('-fullscreen'):
                self.restore_window = True
                root.attributes('-fullscreen', True)
        elif self.restore_window:
            self.restore_window = False
            root.attributes('-fullscreen', False)
        mode = 'activée' if self.nav.enabled else 'désactivée'
        if self.presenter:
            mode += '   ·   Presenter+'
        root.title(f'Zmala Terminal   ·   TV {mode}   ·   Entrée   Échap   Espace = volume   I = appel   F2 = TV   F11 = plein écran')
        if (self.app.settings_open or self.app.settings_hold.capturing or
                self.app.model.state != State.HOME or self.nav.page == Page.FAMILY):
            self.clock.place_forget()
            self.canvas.place_forget()
            self.app.render()
            return
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.canvas.tk.call('raise', self.canvas._w)
        self.canvas.delete('all')
        self.images.clear()
        self.frames = {}
        self.w, self.h = root.winfo_width(), root.winfo_height()
        self.scale = min(self.w/1280, self.h/720)
        if self.nav.page == Page.POWER:
            self.clock.place_forget()
            self.canvas.create_rectangle(0, 0, self.w, self.h, fill='black', outline='')
            return
        if self.nav.page == Page.LIVE:
            self.clock.place_forget()
            self.playback()
            return
        if self.nav.page != Page.PLAYER:
            self.draw_background()
        self.app.draw_connectivity(True)
        self.app.top.lift()
        mark = self.station_marks[self.nav.row] if self.nav.page == Page.PROGRAMMES else ''
        self.clock.configure(image=mark, compound='left', padx=24 if mark else 6)
        self.clock.place(x=0, y=0, height=60)
        self.clock.lift()
        if self.nav.page == Page.HOME:
            self.home()
        elif self.nav.page == Page.PROGRAMMES:
            self.programmes()
        elif self.nav.page == Page.GUIDE:
            self.guide()
        elif self.nav.page == Page.RECORDINGS:
            self.recordings()
        else:
            self.playback()
        if self.nav.dialog:
            self.dialog()
        self.canvas.create_rectangle(0, 0, self.w, 72, fill='black', outline='', tags='status-strip')

    def draw_background(self) -> None:
        size = self.w, self.h-72
        if self.backdrop is None or (self.backdrop.width(), self.backdrop.height()) != size:
            self.backdrop = ImageTk.PhotoImage(ImageOps.fit(self.linen, size))
        self.canvas.create_image(0, 72, image=self.backdrop, anchor='nw', tags='linen')

    def label(self, point, title, style):
        size, color = style
        self.canvas.create_text(*point, text=title, fill=color,
                                font=('Segoe UI', -int(size*self.scale), 'bold'))

    def picture(self, point, source, size):
        photo = ImageTk.PhotoImage(source.resize(tuple(map(int, size))))
        self.images.append(photo)
        self.canvas.create_image(*point, image=photo)

    def home(self):
        w, h = self.w, self.h
        colours = ('#124579', '#502578', '#80382a', '#193a64')
        for i, item in enumerate(MENU):
            x = w*(.14+i*.24)
            width = min(.215*w, .49*h)
            y = h*.55
            self.tile((x, y), (width, width*1.12), (colours[i], i == self.nav.selection))
            self.cover((x, y-width*.226), self.art[item], (width, width*2/3))
            self.label((x, y+width*.335), item.value, (23, FG))
        if self.power_error:
            self.label((w*.5, h*.84), self.power_error, (26, RED))

    def cover(self, point, source, size):
        width, height = map(int, size)
        radius = round(20*self.scale)
        mask = Image.new('L', (width*3, height*3))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, width*3-1, height*3+radius*3), radius*3, fill=255)
        artwork = source.resize((width, height))
        artwork.putalpha(mask.resize(artwork.size, Image.Resampling.LANCZOS))
        self.picture(point, artwork, artwork.size)

    def tile(self, centre, size, style):
        width, height = map(int, size)
        fill, active = style
        key = (width, height, fill, active)
        if key in self.frames:
            self.canvas.create_image(*centre, image=self.frames[key], tags='card-frame')
            return
        pad = round(9*self.scale)
        radius = round(20*self.scale)
        bounds = width+2*pad, height+2*pad
        frame = Image.new('RGBA', (bounds[0]*3, bounds[1]*3))
        pen = ImageDraw.Draw(frame)

        def rounded(inset, colour):
            edge = 3*inset
            pen.rounded_rectangle((edge, edge, frame.width-edge-1, frame.height-edge-1),
                                  (radius+pad-inset)*3, fill=colour)
        if active:
            rounded(0, ACCENT)
            rounded(round(5*self.scale), NIGHT)
        rounded(pad, fill)
        photo = ImageTk.PhotoImage(frame.resize(bounds, Image.Resampling.LANCZOS))
        self.frames[key] = photo
        self.canvas.create_image(*centre, image=photo, tags='card-frame')

    def logo(self, index, point, bounds):
        image = self.logos[index]
        ratio = min(bounds[0]/image.width, bounds[1]/image.height)
        self.picture(point, image, (image.width*ratio, image.height*ratio))

    def programmes(self):
        shows = schedule(self.nav.row, self.nav.moment)
        columns = (.115, .269, .392, .679)
        self.guide_headings(columns, ('Jour', 'Début', 'Durée', 'Titre'))
        rows = self.guide_rows(len(shows), self.nav.slot)
        for day, group in groupby(rows, key=lambda row: shows[row[0]].start.date()):
            visible = list(group)
            colour = '#25394a' if (day-shows[0].start.date()).days % 2 else PANEL
            for index, y, pitch in visible:
                show = shows[index]
                current = show.on_air(self.nav.moment)
                fill = '#16483f' if current else colour
                self.guide_band((y, pitch), (.327, .457), (fill, index == self.nav.slot))
                values = (f'{show.start:%H:%M}', show.duration_label(self.nav.moment), show.title)
                self.guide_cells((y, pitch), columns[1:], values)
                if show in self.nav.recordings:
                    self.recording_marker(y, pitch)
            top = visible[0][1]-pitch/2+2
            bottom = visible[-1][1]+pitch/2-2
            self.canvas.create_rectangle(.021*self.w, top, .209*self.w, bottom,
                                         fill=colour, outline='', tags='day-cell')
            self.canvas.create_text(columns[0]*self.w, (top+bottom)/2, text=french_day(day),
                                    fill=FG, font=('Segoe UI', -min(25, round(self.w*.022)), 'bold'),
                                    tags='day-label')

    def recording_marker(self, y, pitch):
        unit = min(self.w*.0026, (pitch-13)/10)
        x = self.w*.924
        self.canvas.create_rectangle(x-9*unit, y-5*unit, x+9*unit, y+5*unit,
                                     fill='#ffcc67', outline='', tags='recording-marker')
        self.canvas.create_rectangle(x-8*unit, y-4*unit, x+8*unit, y+1.5*unit, fill=NIGHT, outline='')
        for reel in (x-5*unit, x+5*unit):
            self.canvas.create_oval(reel-2*unit, y-3.25*unit, reel+2*unit, y+.75*unit,
                                    fill=FG, outline='')
            self.canvas.create_oval(reel-unit, y-2.25*unit, reel+unit, y-.25*unit, fill=NIGHT, outline='')
        self.canvas.create_rectangle(x-2*unit, y-3*unit, x+2*unit, y+.5*unit, fill=FG, outline='')
        self.canvas.create_polygon(x-7*unit, y+5*unit, x-6*unit, y+2.5*unit,
                                   x+6*unit, y+2.5*unit, x+7*unit, y+5*unit, fill=NIGHT)

    def guide(self):
        columns = (.376, .762)
        self.guide_headings(columns, ('En ce moment', 'Ensuite'))
        for index, y, pitch in self.guide_rows(len(CHANNELS), self.nav.row):
            self.guide_band((y, pitch), (.085, .195, .557), (GUIDE_GREYS[index % 2], index == self.nav.row))
            self.logo(index, (.14*self.w, y), (.091*self.w, pitch-12))
            current, following = schedule(index, self.nav.moment)[:2]
            self.guide_cells((y, pitch), (.053, *columns), (str(index+1), current.title, following.title))

    def guide_headings(self, columns, titles):
        for x, title in zip(columns, titles, strict=True):
            self.canvas.create_text(x*self.w, 94, text=title, fill=MUTED, tags='guide-heading',
                                    font=('Segoe UI', -min(27, round(23*self.scale)), 'bold'))

    def guide_rows(self, count, selected):
        top = 116
        available = self.h-top-12
        visible = min(count, 8 if self.nav.page == Page.GUIDE else max(1, available//45))
        pitch = available/visible
        start = max(0, min(selected-visible//2, count-visible))
        self.scroll_indicator((top, available), (start, visible, count))
        for offset in range(visible):
            yield start+offset, top+(offset+.5)*pitch, pitch

    def guide_band(self, geometry, dividers, style):
        y, pitch = geometry
        colour, active = style
        left = .211 if self.nav.page == Page.PROGRAMMES else .021
        self.canvas.create_rectangle(left*self.w, y-pitch/2+2, .956*self.w, y+pitch/2-2,
                                     fill=colour, outline=ACCENT if active else '',
                                     width=3, tags='guide-row')
        for x in dividers:
            self.canvas.create_line(x*self.w, y-pitch/2+4, x*self.w, y+pitch/2-4, fill=NIGHT,
                                    width=1, tags='guide-divider')

    def guide_cells(self, geometry, columns, values):
        y, pitch = geometry
        size = min(27, round(pitch*.51), round(self.w*.023))
        for x, text in zip(columns, values, strict=True):
            self.canvas.create_text(x*self.w, y, text=text, fill=FG, font=('Segoe UI', -size, 'bold'))

    def scroll_indicator(self, bounds, window):
        top, height = bounds
        start, visible, count = window
        x = self.w*.978
        first, last = top+5, top+height-5
        length = max(12, (last-first)*visible/count)
        position = start/max(1, count-visible)
        thumb = first+(last-first-length)*position
        self.canvas.create_line(x, first, x, last, width=10, capstyle='round', fill=PANEL, tags='guide-track')
        self.canvas.create_line(x, thumb, x, thumb+length, width=10, capstyle='round',
                                fill=ACCENT, tags='guide-thumb')


    def recordings(self):
        selected = self.nav.recording
        rows = self.nav.recordings
        self.label((self.w*.5, self.h*.163), self.nav.page.value, (40, FG))
        if not rows:
            self.label((self.w*.5, self.h*.48), 'Aucun enregistrement', (34, MUTED))
            return
        dividers = (.135, .285, .815)
        columns = (.21, .55, .885)
        for x, title in zip(columns, ('Date et heure', 'Programme', 'État'), strict=True):
            self.label((x*self.w, self.h*.255), title, (23, MUTED))
        start = max(0, min(selected-2, len(rows)-5))
        if len(rows) > 5:
            self.scroll_indicator((self.h*.288, self.h*.54), (start, 5, len(rows)))
        for i in range(start, min(start+5, len(rows))):
            show = rows[i]
            y = self.h*(.337+(i-start)*.109)
            status, colour = ('Enregistré', '#113f32')
            if show.start > self.nav.moment:
                status, colour = 'Programmé', '#594610'
            elif show.on_air(self.nav.moment):
                status, colour = 'En cours', '#621f2c'
            self.canvas.create_rectangle(.025*self.w, y-.047*self.h, .955*self.w, y+.047*self.h,
                                         fill=colour, outline=ACCENT if selected == i else '',
                                         width=4, tags='recording-row')
            self.logo(show.channel, (.08*self.w, y), (.088*self.w, .066*self.h))
            for x in dividers:
                self.canvas.create_line(x*self.w, y-.043*self.h, x*self.w, y+.043*self.h, fill=NIGHT)
            date_x, title_x, status_x = columns
            self.label((date_x*self.w, y-.018*self.h), french_day(show.start), (20, FG))
            self.label((date_x*self.w, y+.018*self.h), f'{show.start:%H:%M}', (21, FG))
            self.canvas.create_text(title_x*self.w, y, text=show.title, fill=FG,
                                    font=('Segoe UI', -round(25*self.scale), 'bold'), tags='recording-title')
            self.label((status_x*self.w, y), status, (22, FG))

    def dialog(self):
        w, h = self.w, self.h
        labels = {'Watch': 'Regarder', 'See guide': 'Voir le guide', 'Skip': 'Ne pas enregistrer',
                  'Stop': 'Arrêter', 'Keep': 'Conserver', 'Confirm': 'Confirmer', 'Record': 'Enregistrer',
                  'Play': 'Lire', 'Delete': 'Supprimer', 'Cancel recording': 'Annuler\nl’enregistrement',
                  'Keep recording': 'Maintenir\nl’enregistrement'}
        show = self.nav.programme
        self.canvas.create_rectangle(0, 72, w, h, fill='black', stipple='gray75')
        self.tile((w*.5, h*.5), (w*.68, h*.66), (NIGHT, True))
        channel_dialog = self.nav.page == Page.GUIDE
        self.logo(show.channel, (w*.5, h*(.272 if channel_dialog else .237)), (w*.16, h*(.125 if channel_dialog else .095)))
        if not channel_dialog:
            self.label((w*.5, h*.335), self.recording_prompt(show), (34, FG))
        self.label((w*.5, h*(.39 if channel_dialog else .414)), show.title, (31, FG))
        detail = (f'Chaîne {show.channel+1}    ·    {show.start:%H:%M} – {show.end:%H:%M}' if channel_dialog
                  else french_date(show.start))
        self.label((w*.5, h*.483), detail, (26, MUTED))
        for i, action in enumerate(self.nav.dialog):
            active = i == self.nav.choice
            x = w*(.5 if len(self.nav.dialog) == 1 else .35+.30*i)
            centre = (x, h*.62)
            self.tile(centre, (w*.27, h*.12), (SELECTED_ACTION if active else PANEL, active))
            self.canvas.create_text(*centre, text=labels[action], fill=FG, justify='center',
                                    font=('Segoe UI', -int(26*self.scale), 'bold'))
        self.tile((w*.5, h*.758), (w*.15, h*.077), ('#a32436', False))
        self.label((w*.5, h*.758), 'Retour', (22, FG))

    def recording_prompt(self, show):
        if 'Cancel recording' in self.nav.dialog:
            return 'Enregistrement programmé'
        if 'Confirm' in self.nav.dialog:
            if show.on_air(self.nav.moment):
                return 'Arrêter et supprimer cet enregistrement ?'
            return 'Supprimer cet enregistrement ?'
        return 'Programmer cet enregistrement ?' if 'Record' in self.nav.dialog else 'Gérer l’enregistrement'

    def playback(self):
        w, h = self.w, self.h
        recording = self.nav.page == Page.PLAYER
        index = self.nav.programme.channel
        scene = self.scenes[index % len(self.scenes)]
        self.picture((w/2, h/2), ImageOps.fit(scene, (w, h)), (w, h))
        self.canvas.create_polygon(0, 0, 0, 0, 0, 0, fill='#fff4de', tags='sail')
        self.advance(0)
        if not recording:
            return
        self.logo(index, (w*.91, 72+h*.075), (w*.1, h*.09))
        title = self.nav.programme.title
        self.canvas.create_rectangle(0, h*.74, w, h, fill=NIGHT, outline='', tags='banner')
        first = 'En pause' if self.nav.paused else 'Enregistrement'
        detail = 'Entrée   Lecture / pause'
        if self.nav.adjusting:
            first, detail = 'Volume', f'‹   {self.nav.volume}%   ›'
        self.canvas.create_text(w/2, h*.82, text=f'{first}    ·    {title}', fill=FG,
                                font=('Segoe UI', -int(37*self.scale), 'bold'), tags='banner')
        self.canvas.create_text(w/2, h*.93, text=f'{detail}      ·      Échap   Retour', fill=GREEN,
                                font=('Segoe UI', -int(25*self.scale)), tags='banner')
        self.banner_until = time.monotonic()+5

    def advance(self, elapsed):
        recording = self.nav.page == Page.PLAYER
        index = self.nav.programme.channel
        source = self.nav.page, index
        if not (recording and self.nav.paused):
            self.positions[source] += elapsed
        x = self.w*(.18 + self.positions[source] % 32 / 50)
        y = .695*self.h
        self.canvas.coords('sail', x, y, x, y-.14*self.h, x+.042*self.w, y)
        if recording and not self.nav.adjusting and not self.nav.paused and time.monotonic() > self.banner_until:
            self.canvas.itemconfigure('banner', state='hidden')

    def tick(self):
        now = time.monotonic()
        self.poll_power()
        self.app.server_seen = now
        moment = datetime.now()
        stamp = header_date(moment)
        if stamp != self.clock_text:
            self.clock_text = stamp
            self.clock.configure(text=stamp, anchor='w')
            self.nav.update_clock(moment)
            if self.nav.page in (Page.GUIDE, Page.PROGRAMMES, Page.RECORDINGS):
                self.draw()
        self.app.drain_messages()
        self.app.tick_settings_access(now)
        if self.app.carousel_motion:
            if self.app.carousel_motion.progress(now) >= 1:
                self.app.carousel_motion = None
            self.app.draw_avatar(self.app.model.selected)
        if self.app.model.state == State.RINGING:
            self.app.animate_ringing(now)
        elif self.app.model.state == State.HOME and self.nav.page in (Page.LIVE, Page.PLAYER):
            self.advance(now-self.last_frame)
        self.last_frame = now
        self.app.root.after(33, self.tick)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--hdmi-cec', action='store_true', help='Send TV power commands on Linux')
    parser.add_argument('--presenter', action='store_true', help='Use slide key taps and holds for remote testing')
    options = parser.parse_args()
    if options.hdmi_cec and sys.platform != 'linux':
        parser.error('--hdmi-cec requires Linux')
    with terminal_fixture() as (terminal, _), (hdmi_commands() if options.hdmi_cec else nullcontext()) as send:
        Preview(terminal, send, presenter=options.presenter)
        buttons = None
        if options.presenter and sys.platform == 'win32':
            from tests.support.terminal.tv_presenter import PresenterButtons
            buttons = PresenterButtons(terminal.root)
        try:
            terminal.run()
        finally:
            if buttons:
                buttons.close()
