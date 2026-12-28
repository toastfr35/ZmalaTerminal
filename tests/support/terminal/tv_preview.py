"""Run with python -m tests.support.terminal.tv_preview from the repository root."""
from datetime import datetime
import time
import tkinter as tk
from PIL import ImageTk

from tests.support.terminal.settings_preview import MemoryConfiguration
from tests.support.terminal.tv_art import channel_logo, landscape, menu_art
from tests.support.terminal.tv_listings import CHANNELS, LOGOS, french_date, now_and_next, schedule
from tests.support.terminal.tv_navigation import MENU, Navigation, Page
from tests.support.terminal.ui_fixture import terminal_fixture
from zmala_terminal.common.carousel import carousel_contacts
from zmala_terminal.common.local_settings import FIELDS, SETTINGS_PAGES, SettingsDraft
from zmala_terminal.common.model import State
from zmala_terminal.common.theme import ACCENT, FG, GREEN, MUTED, PANEL, RED

KEYS = {'Left': 'left', 'Right': 'right', 'Up': 'left', 'Down': 'right', 'Return': 'green', 'Escape': 'red',
        'space': 'middle', 'F2': 'toggle', 'i': 'incoming'}
NIGHT = '#0c1120'


def preview_draft() -> SettingsDraft:
    draft = SettingsDraft(server_active=False)
    draft.fields_order = tuple(key for key in FIELDS if key not in SETTINGS_PAGES)
    return draft


class Preview:
    def __init__(self, app):
        self.app = app
        contacts = app.model.config['contacts']
        extra = [dict(contacts[0], id=name, name=name.title(), sip_uri=f'sip:{name}@family.test')
                 for name in ('david', 'emma')]
        app.apply_config(dict(app.model.config, contacts=contacts+extra, language='fr', configuration_version=2))
        app.render()
        self.clock = tk.Label(app.top, fg=FG, bg='black', font=('Segoe UI', -23, 'bold'))
        self.clock_text = ''
        self.logos = [channel_logo(key) for key in LOGOS]
        self.nav = Navigation(app.model)
        self.nav.toggle_tv()
        self.canvas = tk.Canvas(app.root, highlightthickness=0, bg=NIGHT)
        self.art = dict(zip(MENU, menu_art(), strict=True))
        self.scenes = [landscape(i) for i in range(9)]
        self.images = []
        self.positions = {(page, i): 0.0 for page in (Page.LIVE, Page.PLAYER)
                          for i in range(len(CHANNELS))}
        tk.Label(app.video, text='Appel simulé   ·   Échap pour raccrocher', bg=NIGHT, fg=FG,
                 font=('Segoe UI', 23)).place(relx=.5, rely=.5, anchor='center')
        self.last_frame = time.monotonic()
        self.banner_until = 0
        app.configuration = MemoryConfiguration(app.model.config, app.test_directory/'ringtones')
        app.new_settings_draft = preview_draft
        self.app.action = self.simulate
        self.escape_down = False
        self.enter_down = False
        app.root.bind('<KeyRelease-Return>', self.release_enter)
        app.root.bind('<KeyRelease-Escape>', self.release_escape)
        app.root.bind('<FocusOut>', self.focus_lost)
        app.root.protocol('WM_DELETE_WINDOW', app.root.quit)
        app.root.bind('<KeyPress>', self.key)
        app.root.bind('<Configure>', self.resize)
        self.draw()
        self.tick()

    def key(self, event):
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
        if event.keysym == 'F11':
            root = self.app.root
            root.attributes('-fullscreen', not root.attributes('-fullscreen'))
        elif event.keysym in KEYS:
            self.press(KEYS[event.keysym])

    def release_escape(self, event):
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
        self.enter_down = False

    def focus_lost(self, event):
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

    def press(self, key: str) -> None:
        model = self.app.model
        self.app.cancel_settings_hold()
        if self.app.settings_open and key != 'incoming':
            if key in ('left', 'right', 'green', 'red'):
                self.app.press(key)
        elif key == 'toggle':
            self.nav.toggle_tv()
        elif key == 'incoming':
            if model.incoming('alice', 'family.test'):
                self.nav.adjusting = False
        elif model.state != State.HOME or (
                self.nav.page == Page.FAMILY and (key != 'red' or not self.nav.enabled)):
            if key != 'middle':
                self.app.press(key)
        else:
            self.nav.navigate(key)
        self.draw()

    def draw(self) -> None:
        root = self.app.root
        mode = 'activée' if self.nav.enabled else 'désactivée'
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
        self.w, self.h = root.winfo_width(), root.winfo_height()
        self.scale = min(self.w/1280, self.h/720)
        self.app.draw_connectivity(True)
        self.app.top.lift()
        self.clock.place(x=0, y=0, width=self.app.status_width, height=60)
        self.clock.lift()
        if self.nav.page == Page.HOME:
            self.home()
        elif self.nav.page == Page.CHANNELS:
            self.channels()
        elif self.nav.page == Page.PROGRAMMES:
            self.programmes()
        elif self.nav.page in (Page.GUIDE, Page.RECORDINGS):
            self.listings()
        else:
            self.playback()
        if self.nav.dialog:
            self.dialog()
        self.canvas.create_rectangle(0, 0, self.w, 72, fill='black', outline='', tags='status-strip')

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
        colours = ('#124579', '#12524f', '#502578', '#80382a')
        for i, item in enumerate(MENU):
            x = w*(.1475+i*.235)
            width = .213*w
            y = h*.49
            self.tile((x, y), (width, width*1.025), (colours[i], i == self.nav.selection))
            self.picture((x, y-width*.179), self.art[item], (width, width*2/3))
            self.label((x, y+width*.332), item.value, (28, FG))
        self.footer('Ouvrir', 'Maintenir Échap   Réglages')

    def tile(self, centre, size, style):
        x, y = centre
        width, height = size
        fill, active = style
        left, top = x-width/2, y-height/2
        if active:
            pad = 7*self.scale
            self.canvas.create_rectangle(left-pad, top-pad, left+width+pad, top+height+pad,
                                         outline=ACCENT, width=5*self.scale)
        self.canvas.create_rectangle(left, top, left+width, top+height, fill=fill, outline='')

    def logo(self, index, point, bounds):
        image = self.logos[index]
        ratio = min(bounds[0]/image.width, bounds[1]/image.height)
        self.picture(point, image, (image.width*ratio, image.height*ratio))

    def footer(self, action, back='Échap   Retour'):
        y = self.h*.9
        self.label((self.w*.18, y), '‹   ›   Choisir', (25, FG))
        if action:
            self.label((self.w*.48, y), 'Entrée   '+action, (25, GREEN))
        self.label((self.w*.80, y), back, (24, RED))

    def channels(self):
        w, h = self.w, self.h
        row = self.nav.row
        centre = h*.342
        for i, channel in enumerate(carousel_contacts(range(len(CHANNELS)), row, 7)):
            x = w*(.08+.14*i)
            self.tile((x, centre), (w*.12, w*.145), (PANEL, i == 3))
            self.logo(channel, (x, centre-w*.017), (w*.096, w*.068))
            name = CHANNELS[channel][0]
            self.label((x, centre+w*.037), name, (17 if len(name)>11 else 21, FG))
        current, following = now_and_next(row)
        self.label((w*.5, h*.605), current, (38, FG))
        self.label((w*.5, h*.713), following, (33, MUTED))
        self.footer('Regarder')

    def programmes(self):
        w, h = self.w, self.h
        row, slot = self.nav.row, self.nav.slot
        self.label((w*.5, h*.18), CHANNELS[row][0], (40, FG))
        shows = schedule(row)
        start = max(0, min(slot-2, len(shows)-5))
        for i in range(start, start+5):
            show = shows[i]
            x = w*(.12+.19*(i-start))
            colour = FG if i == slot else MUTED
            self.label((x, h*.293), show.start.strftime('%H:%M') if i else 'En cours', (26, colour))
            self.tile((x, h*.496), (w*.165, w*.145), (PANEL, i == slot))
            self.picture((x, h*.496-w*.026), self.scenes[(row+i) % len(self.scenes)], (w*.165, w*.093))
            self.label((x, h*.496+w*.046), show.title, (21, FG))
            if show in self.nav.recordings:
                self.label((x, h*.69), '●  Programmé', (20, RED))
        show = self.nav.programme
        self.label((w*.5, h*.78), f'{show.start:%H:%M}    ·    {show.title}', (32, FG))
        self.footer('Regarder' if not slot else 'Gérer' if show in self.nav.recordings else 'Enregistrer')

    def listings(self):
        guide = self.nav.page == Page.GUIDE
        selected = self.nav.row if guide else self.nav.recording
        rows = (CHANNELS if guide else [(french_date(show.start), show.title,
                                      'Programmé' if show.future else 'Enregistré') for show in self.nav.recordings])
        titles = ('Chaîne', 'En ce moment', 'Ensuite') if guide else ('Date et heure', 'Programme', 'État')
        self.label((self.w*.5, self.h*.163), self.nav.page.value, (40, FG))
        if not rows:
            self.label((self.w*.5, self.h*.48), 'Aucun enregistrement', (34, MUTED))
            self.footer('')
            return
        self.table_row(.252, titles, (23, MUTED))
        start = max(0, min(selected-2, len(rows)-5))
        for i in range(start, min(start+5, len(rows))):
            y = .335+(i-start)*.109
            self.canvas.create_rectangle(.045*self.w, (y-.045)*self.h, .955*self.w, (y+.045)*self.h,
                                         fill=PANEL, outline=ACCENT if selected == i else PANEL, width=4)
            if guide:
                self.logo(i, (.097*self.w, y*self.h), (.075*self.w, .06*self.h))
            self.table_row(y, rows[i], (25, FG if selected == i else MUTED))
        self.footer('Programmes' if guide else 'Gérer')

    def table_row(self, y, values, style):
        for x, text in zip((.24, .52, .81), values):
            self.label((x*self.w, y*self.h), text, style)


    def dialog(self):
        w, h = self.w, self.h
        labels = {'Keep': 'Conserver', 'Confirm': 'Confirmer', 'Record': 'Enregistrer',
                  'Play': 'Lire', 'Delete': 'Supprimer', 'Cancel recording': 'Déprogrammer'}
        show = self.nav.programme
        prompt = 'Programmer cet enregistrement ?' if self.nav.dialog == ('Record',) else 'Gérer l’enregistrement'
        if 'Confirm' in self.nav.dialog:
            prompt = 'Annuler cet enregistrement ?' if show.future else 'Supprimer cet enregistrement ?'
        self.canvas.create_rectangle(0, 72, w, h, fill='black', stipple='gray75')
        self.canvas.create_rectangle(w*.16, h*.17, w*.84, h*.83, fill=NIGHT, outline=ACCENT, width=3)
        self.label((w*.5, h*.275), prompt, (40, FG))
        self.label((w*.5, h*.39), show.title, (34, FG))
        self.label((w*.5, h*.47), f'{show.station}    ·    {french_date(show.start)}', (26, MUTED))
        for i, action in enumerate(self.nav.dialog):
            x = w*(.5 if len(self.nav.dialog)==1 else .365+.27*i)
            self.canvas.create_rectangle(x-w*.12, h*.56, x+w*.12, h*.68, fill=PANEL,
                                         outline=ACCENT if i == self.nav.choice else PANEL, width=4)
            self.label((x, h*.62), labels[action], (28, FG))
        self.label((w*.5, h*.755), 'Entrée   Valider       ·       Échap   Retour', (23, GREEN))


    def playback(self):
        w, h = self.w, self.h
        recording = self.nav.page == Page.PLAYER
        index = self.nav.programme.channel
        self.picture((w/2, h/2), self.scenes[index % len(self.scenes)], (w, h))
        self.logo(index, (w*.91, 72+h*.075), (w*.1, h*.09))
        self.canvas.create_polygon(0, 0, 0, 0, 0, 0, fill='#fff4de', tags='sail')
        name, _, following = CHANNELS[index]
        title = self.nav.programme.title
        self.canvas.create_rectangle(0, h*.74, w, h, fill=NIGHT, outline='', tags='banner')
        first = 'En pause' if recording and self.nav.paused else 'Enregistrement' if recording else name
        detail = 'Entrée   Lecture / pause' if recording else f'Ensuite   {following}      ·      Entrée   Chaînes'
        if self.nav.adjusting:
            first, detail = 'Volume', f'‹   {self.nav.volume}%   ›'
        self.canvas.create_text(w/2, h*.82, text=f'{first}    ·    {title}', fill=FG,
                                font=('Segoe UI', -int(37*self.scale), 'bold'), tags='banner')
        self.canvas.create_text(w/2, h*.93, text=f'{detail}      ·      Échap   Retour', fill=GREEN,
                                font=('Segoe UI', -int(25*self.scale)), tags='banner')
        self.banner_until = time.monotonic()+5
        self.advance(0)

    def advance(self, elapsed):
        recording = self.nav.page == Page.PLAYER
        index = self.nav.programme.channel
        source = self.nav.page, index
        if not (recording and self.nav.paused):
            self.positions[source] += elapsed
        x = self.w*(.18 + self.positions[source] % 32 / 50)
        y = .695*self.h
        self.canvas.coords('sail', x, y, x, y-.14*self.h, x+.042*self.w, y)
        if not self.nav.adjusting and not (recording and self.nav.paused) and time.monotonic() > self.banner_until:
            self.canvas.itemconfigure('banner', state='hidden')

    def tick(self):
        now = time.monotonic()
        self.app.server_seen = now
        stamp = french_date(datetime.now())
        if stamp != self.clock_text:
            self.clock_text = stamp
            self.clock.configure(text=stamp, anchor='w')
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
    with terminal_fixture() as (terminal, _):
        Preview(terminal)
        terminal.run()
