"""Optional TV navigation for the interactive, offline Terminal fixture."""
from enum import Enum
from datetime import datetime, timedelta
from tests.support.terminal.tv_listings import CHANNELS, START, Programme, library, schedule
from zmala_terminal.common.model import State


class Page(Enum):
    HOME = 'Accueil'
    GUIDE = 'Chaînes TV'
    RECORDINGS = 'Enregistrements'
    FAMILY = 'Appels famille'
    PROGRAMMES = 'Programmes'
    LIVE = 'En direct'
    PLAYER = 'Lecture'
    POWER = 'Éteindre la TV'


MENU = (Page.GUIDE, Page.RECORDINGS, Page.FAMILY, Page.POWER)


class Navigation:
    def __init__(self, terminal_model):
        self.model = terminal_model
        self.moment = START
        self.enabled = False
        self.page = Page.FAMILY
        self.selection = self.channel = self.row = self.slot = self.recording = 0
        self.volume = 50
        self.adjusting = self.paused = False
        self.recordings = library()
        self.dialog = ()
        self.choice = 0

    @property
    def programme(self) -> Programme:
        if self.page in (Page.PLAYER, Page.RECORDINGS):
            return self.recordings[self.recording]
        if self.page == Page.GUIDE:
            return schedule(self.row, self.moment)[0]
        if self.page == Page.PROGRAMMES:
            return schedule(self.row, self.moment)[self.slot]
        return schedule(self.channel, self.moment)[0]

    def update_clock(self, moment: datetime) -> None:
        previous = self.moment
        self.moment = moment
        if self.page == Page.PROGRAMMES:
            selected = schedule(self.row, previous)[self.slot]
            shows = schedule(self.row, moment)
            self.slot = next((i for i, show in enumerate(shows) if show.start == selected.start), 0)
            if not self.slot:
                self.dialog = ()
        elif self.page == Page.RECORDINGS and self.dialog:
            show = self.programme
            if show.on_air(previous) != show.on_air(moment) or previous < show.start <= moment:
                self.dialog = ()

    def wake(self) -> None:
        self.page = Page.HOME
        self.selection = MENU.index(Page.GUIDE)

    def toggle_tv(self) -> None:
        if self.model.state != State.HOME:
            return
        self.enabled = not self.enabled
        self.page = Page.HOME if self.enabled else Page.FAMILY
        self.adjusting = False
        self.dialog = ()

    def navigate(self, key: str) -> None:
        if self.page == Page.LIVE and key in ('green', 'red'):
            self.adjusting = False
            self.page = Page.HOME
        elif self.adjusting:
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
        elif key == 'middle' and self.page in (Page.LIVE, Page.PLAYER):
            self.adjusting = True

    def back(self) -> None:
        if self.dialog:
            self.dialog = ()
        elif self.enabled:
            self.page = {Page.PLAYER: Page.RECORDINGS,
                         Page.PROGRAMMES: Page.GUIDE}.get(self.page, Page.HOME)

    def move(self, step: int) -> None:
        if self.dialog:
            self.choice = (self.choice + step) % len(self.dialog)
        elif self.page == Page.HOME:
            self.selection = (self.selection + step) % len(MENU)
        elif self.page == Page.GUIDE:
            self.row = (self.row + step) % len(CHANNELS)
        elif self.page == Page.PROGRAMMES:
            self.slot = max(0, min(len(schedule(self.row, self.moment))-1, self.slot + step))
        elif self.page == Page.LIVE:
            self.channel = (self.channel + step) % len(CHANNELS)
        elif self.page == Page.RECORDINGS and self.recordings:
            self.recording = (self.recording + step) % len(self.recordings)

    def jump_day(self, direction: int) -> None:
        shows = schedule(self.row, self.moment)
        target = shows[self.slot].start + timedelta(days=direction)
        self.slot = next((i for i, show in enumerate(shows) if show.end > target), len(shows)-1)

    def open(self) -> None:
        if self.dialog:
            self.manage()
        elif self.page == Page.HOME:
            self.page = MENU[self.selection]
            self.row = self.channel
        elif self.page == Page.GUIDE:
            self.offer(('Watch', 'See guide'))
        elif self.page == Page.PROGRAMMES and self.slot:
            if self.programme in self.recordings:
                self.offer_booking_change()
            else:
                self.offer(('Record', 'Skip'))
        elif self.page == Page.PROGRAMMES:
            self.channel = self.row
            self.page = Page.LIVE
        elif self.page == Page.LIVE:
            self.page = Page.HOME
        elif self.page == Page.RECORDINGS and self.recordings:
            if self.programme.on_air(self.moment):
                self.offer(('Stop',))
            elif self.programme.start > self.moment:
                self.offer_booking_change()
            else:
                self.offer(('Play', 'Delete'))
        elif self.page == Page.PLAYER:
            self.paused = not self.paused

    def offer_booking_change(self) -> None:
        self.offer(('Cancel recording', 'Keep recording'))
        self.choice = 1

    def offer(self, actions: tuple[str, ...]) -> None:
        self.dialog = actions
        self.choice = 0

    def manage(self) -> None:
        action = self.dialog[self.choice]
        self.dialog = ()
        if action == 'Watch':
            self.channel = self.row
            self.page = Page.LIVE
        elif action == 'See guide':
            self.page = Page.PROGRAMMES
            self.slot = 0
        elif action == 'Play':
            self.page = Page.PLAYER
            self.paused = False
        elif action == 'Record':
            self.recordings.append(self.programme)
            self.recordings.sort(key=lambda item: item.start, reverse=True)
            self.recording = self.recordings.index(self.programme)
        elif action in ('Delete', 'Stop'):
            self.offer(('Keep', 'Confirm'))
        elif action in ('Confirm', 'Cancel recording'):
            self.recordings.remove(self.programme)
            self.recording = max(0, min(self.recording, len(self.recordings)-1))
