"""Optional TV navigation for the interactive, offline Terminal fixture."""
from enum import Enum
from zmala_terminal.common.model import State


class Page(Enum):
    HOME = 'Home'
    CHANNELS = 'TV channels'
    GUIDE = 'TV guide'
    RECORDINGS = 'Recordings'
    FAMILY = 'Family calls'
    LIST = 'Choose a channel'
    PLAYER = 'Playback'


MENU = (Page.CHANNELS, Page.GUIDE, Page.RECORDINGS, Page.FAMILY)
PROGRAMMES = (
    ('Lakeside', 'The Lake District', 'Evening news'),
    ('Coast TV', 'Sunset coast', 'The quiz'),
    ('North Star', 'Northern lights', 'Wild Britain'),
)


class Navigation:
    def __init__(self, terminal_model):
        self.model = terminal_model
        self.enabled = False
        self.page = Page.FAMILY
        self.selection = 0
        self.channel = self.guide = self.recording = 0
        self.volume = 50
        self.adjusting = self.paused = False
        self.previous = Page.HOME

    def toggle_tv(self) -> None:
        if self.model.state != State.HOME:
            return
        self.enabled = not self.enabled
        self.page = Page.HOME if self.enabled else Page.FAMILY
        self.adjusting = False

    def navigate(self, key: str) -> None:
        if self.adjusting:
            if key in ('left', 'right'):
                self.volume = max(0, min(100, self.volume + (-5 if key == 'left' else 5)))
            else:
                self.adjusting = False
        elif key == 'red':
            self.back()
        elif key in ('left', 'right'):
            self.move(-1 if key == 'left' else 1)
        elif key == 'green':
            self.open()
        elif key == 'middle' and self.page in (Page.CHANNELS, Page.PLAYER):
            self.adjusting = True

    def back(self) -> None:
        if not self.enabled:
            return
        if self.page == Page.PLAYER:
            self.page = Page.RECORDINGS
        elif self.page == Page.LIST:
            self.page = Page.CHANNELS
        elif self.page == Page.CHANNELS:
            self.page = self.previous
        else:
            self.page = Page.HOME

    def move(self, step: int) -> None:
        count = len(PROGRAMMES)
        if self.page == Page.HOME:
            self.selection = (self.selection + step) % len(MENU)
        elif self.page == Page.CHANNELS:
            self.channel = (self.channel + step) % count
        elif self.page in (Page.GUIDE, Page.LIST):
            self.guide = (self.guide + step) % count
        elif self.page == Page.RECORDINGS:
            self.recording = (self.recording + step) % count

    def open(self) -> None:
        if self.page == Page.HOME:
            self.page = MENU[self.selection]
            self.guide = self.channel
            self.previous = Page.HOME
        elif self.page == Page.CHANNELS:
            self.guide = self.channel
            self.page = Page.LIST
        elif self.page in (Page.GUIDE, Page.LIST):
            self.channel = self.guide
            if self.page == Page.GUIDE:
                self.previous = Page.GUIDE
            self.page = Page.CHANNELS
        elif self.page == Page.RECORDINGS:
            self.page = Page.PLAYER
            self.paused = False
        elif self.page == Page.PLAYER:
            self.paused = not self.paused
