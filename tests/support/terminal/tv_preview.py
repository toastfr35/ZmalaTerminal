"""Run with python -m tests.support.terminal.tv_preview from the repository root."""
import time
import tkinter as tk
from PIL import ImageTk

from tests.support.terminal.settings_preview import MemoryConfiguration
from tests.support.terminal.tv_art import landscape, menu_art
from tests.support.terminal.tv_navigation import MENU, PROGRAMMES, Navigation, Page
from tests.support.terminal.ui_fixture import terminal_fixture
from zmala_terminal.common.carousel import carousel_contacts
from zmala_terminal.common.local_settings import FIELDS, SETTINGS_PAGES, SettingsDraft
from zmala_terminal.common.model import State
from zmala_terminal.common.theme import ACCENT, FG, GREEN, MUTED, PANEL, RED

KEYS = {'Left': 'left', 'Right': 'right', 'Return': 'green', 'Escape': 'red',
        'space': 'middle', 'F2': 'toggle', 'i': 'incoming'}
NIGHT = '#0c1120'


def preview_draft() -> SettingsDraft:
    draft = SettingsDraft(server_active=False)
    draft.fields_order = tuple(key for key in FIELDS if key not in SETTINGS_PAGES)
    return draft


class Preview:
    def __init__(self, app):
        self.app = app
        self.nav = Navigation(app.model)
        self.nav.toggle_tv()
        self.canvas = tk.Canvas(app.root, highlightthickness=0, bg=NIGHT)
        self.art = dict(zip(MENU, menu_art(), strict=True))
        self.scenes = [landscape(i) for i in range(len(PROGRAMMES))]
        self.images = []
        self.positions = {(page, i): 0.0 for page in (Page.CHANNELS, Page.PLAYER)
                          for i in range(len(PROGRAMMES))}
        tk.Label(app.video, text='Simulated family call   ·   Esc to end', bg=NIGHT, fg=FG,
                 font=('Segoe UI', 23)).place(relx=.5, rely=.5, anchor='center')
        self.last_frame = time.monotonic()
        self.banner_until = 0
        app.configuration = MemoryConfiguration(app.model.config, app.test_directory/'ringtones')
        app.new_settings_draft = preview_draft
        self.app.action = self.simulate
        self.escape_down = False
        app.root.bind('<KeyRelease-Escape>', self.release_escape)
        app.root.bind('<FocusOut>', self.focus_lost)
        app.root.protocol('WM_DELETE_WINDOW', app.root.quit)
        app.root.bind('<KeyPress>', self.key)
        app.root.bind('<Configure>', self.resize)
        self.draw()
        self.tick()

    def key(self, event):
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

    def focus_lost(self, event):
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
        mode = 'on' if self.nav.enabled else 'off'
        root.title(f'Zmala Terminal   ·   TV preview {mode}   ·   ← →   Enter   Esc   Hold Esc = settings   I = call   F2 = toggle TV   F11 = full screen')
        if (self.app.settings_open or self.app.settings_hold.capturing or
                self.app.model.state != State.HOME or self.nav.page == Page.FAMILY):
            self.canvas.place_forget()
            self.app.render()
            return
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.canvas.tk.call('raise', self.canvas._w)
        self.canvas.delete('all')
        self.images.clear()
        self.w, self.h = root.winfo_width(), root.winfo_height()
        self.scale = min(self.w/1280, self.h/720)
        if self.nav.page == Page.HOME:
            self.home()
        elif self.nav.page in (Page.GUIDE, Page.RECORDINGS, Page.LIST):
            self.listings()
        else:
            self.playback()

    def label(self, point, title, style):
        size, color = style
        self.canvas.create_text(*point, text=title, fill=color,
                                font=('Segoe UI', -int(size*self.scale), 'bold'))

    def picture(self, point, source, size):
        photo = ImageTk.PhotoImage(source.resize(tuple(map(int, size))))
        self.images.append(photo)
        self.canvas.create_image(*point, image=photo)

    def home(self):
        w, h, s = self.w, self.h, self.scale
        self.label((w/2, h*.15), 'Zmala', (52, FG))
        slots = SettingsDraft.value(self.app.model.config, 'carousel_portraits')
        cards = carousel_contacts(MENU, self.nav.selection, slots)
        centres = (.18, .50, .82) if slots == 3 else (.08, .205, .50, .735, .91)
        widths = (428, 292) if slots == 3 else (300, 188)
        for offset, item in enumerate(cards):
            if item is None:
                continue
            distance = offset - slots//2
            x, y = w*centres[offset], h*.45
            active = distance == 0
            width = (widths[0] if active else widths[1])*s
            height = width*.61
            if active:
                self.canvas.create_rectangle(x-width/2-9, y-height/2-9, x+width/2+9, y+height/2+9,
                                             outline=ACCENT, width=5*s)
            self.picture((x, y), self.art[item], (width, height))
            self.label((x, y + widths[0]*s*.305 + 59*s), item.value, (38, FG) if active else (26, MUTED))
        for i in range(len(MENU)):
            x, y = w/2+(i-1.5)*26*s, h*.82
            self.canvas.create_oval(x-6*s, y-6*s, x+6*s, y+6*s, outline='',
                                    fill=ACCENT if i == self.nav.selection else '#51617b')
        self.label((w*.24, h*.92), '‹   ›   Choose', (26, FG))
        self.label((w*.46, h*.92), 'Enter   Open', (26, GREEN))
        self.label((w*.74, h*.92), 'Hold Esc   Settings', (26, RED))

    def listings(self):
        w, h = self.w, self.h
        guide = self.nav.page != Page.RECORDINGS
        selected = self.nav.guide if guide else self.nav.recording
        self.label((w*.5, h*.12), self.nav.page.value, (48, FG))
        if self.nav.page == Page.LIST:
            for i, (name, programme, _) in enumerate(PROGRAMMES):
                x = w*(.19+i*.31)
                self.picture((x, h*.43), self.scenes[i], (w*.28, w*.1575))
                self.label((x, h*.65), f'{i+1}   {name}', (34, ACCENT if i == selected else FG))
                self.label((x, h*.73), programme, (24, MUTED))
                if i == selected:
                    self.canvas.create_rectangle(x-w*.145, h*.43-w*.084, x+w*.145, h*.43+w*.084,
                                                 outline=ACCENT, width=5)
        else:
            self.rows(guide, selected)
        self.label((w*.24, h*.9), '‹   ›   Choose', (26, FG))
        self.label((w*.5, h*.9), 'Enter   Watch' if guide else 'Enter   Play', (26, GREEN))
        self.label((w*.76, h*.9), 'Esc   Back', (26, RED))

    def rows(self, guide, selected):
        w, h = self.w, self.h
        titles = ('Channel', 'Now', 'Next') if guide else ('Channel', 'Programme', 'Recorded')
        for x, title in zip((.2, .5, .8), titles):
            self.label((x*w, h*.26), title, (25, MUTED))
        for i, (name, programme, following) in enumerate(PROGRAMMES):
            y = h*(.39+i*.16)
            self.canvas.create_rectangle(.05*w, y-.069*h, .95*w, y+.069*h,
                                         fill=PANEL, outline=ACCENT if i == selected else PANEL, width=4)
            row = (f'{i+1}   {name}', programme, following if guide else ('Yesterday', 'Monday', 'Sunday')[i])
            for x, text in zip((.2, .5, .8), row):
                self.label((x*w, y), text, (30, FG if i == selected else MUTED))

    def playback(self):
        w, h = self.w, self.h
        recording = self.nav.page == Page.PLAYER
        index = self.nav.recording if recording else self.nav.channel
        self.picture((w/2, h/2), self.scenes[index], (w, h))
        self.canvas.create_polygon(0, 0, 0, 0, 0, 0, fill='#fff4de', tags='sail')
        name, title, following = PROGRAMMES[index]
        self.canvas.create_rectangle(0, h*.74, w, h, fill=NIGHT, outline='', tags='banner')
        first = 'Paused' if recording and self.nav.paused else 'Recording' if recording else f'{index+1}   {name}'
        detail = 'Enter   Play / pause' if recording else f'Next   {following}      ·      Enter   Channels'
        if self.nav.adjusting:
            first, detail = 'Volume', f'‹   {self.nav.volume}%   ›'
        self.canvas.create_text(w/2, h*.82, text=f'{first}    ·    {title}', fill=FG,
                                font=('Segoe UI', -int(37*self.scale), 'bold'), tags='banner')
        self.canvas.create_text(w/2, h*.93, text=f'{detail}      ·      Esc   Back', fill=GREEN,
                                font=('Segoe UI', -int(25*self.scale)), tags='banner')
        self.banner_until = time.monotonic()+5
        self.advance(0)

    def advance(self, elapsed):
        recording = self.nav.page == Page.PLAYER
        index = self.nav.recording if recording else self.nav.channel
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
        self.app.drain_messages()
        self.app.tick_settings_access(now)
        if self.app.carousel_motion:
            if self.app.carousel_motion.progress(now) >= 1:
                self.app.carousel_motion = None
            self.app.draw_avatar(self.app.model.selected)
        if self.app.model.state == State.RINGING:
            self.app.animate_ringing(now)
        elif self.app.model.state == State.HOME and self.nav.page in (Page.CHANNELS, Page.PLAYER):
            self.advance(now-self.last_frame)
        self.last_frame = now
        self.app.root.after(33, self.tick)


if __name__ == '__main__':
    with terminal_fixture() as (terminal, _):
        Preview(terminal)
        terminal.run()
