"""Native footer links for one spoken answer. Only explicit selection opens a URL."""

import math
import time
import webbrowser
from tkinter.font import Font
from .labels import label as local_label


class ResearchDisplay:
    def __init__(self, scene, width, height):
        self.canvas = scene.canvas
        self.language = scene.language
        self.width = width
        self.y = round(height * 0.97)
        self.font = Font(
            root=self.canvas, family=scene.app.font_family, size=-round(height * 0.023), weight='bold'
        )
        self.link_font = self.font.copy()
        self.link_font.configure(underline=True)
        self.lens = self.canvas.create_oval(0, 0, 0, 0, outline='#99ead4', width=3, state='hidden')
        self.handle = self.canvas.create_line(
            0, 0, 0, 0, fill='#99ead4', width=3, capstyle='round', state='hidden'
        )
        self.sources = ()
        self.note = None
        self.index = None
        self.targets = {}
        self.active = False

    def update(self, research, state):
        bounds = self.canvas.bbox(state) if research.searching else None
        if bounds:
            x, y, _, b = bounds
            cx = x - 22 + math.sin(time.monotonic() * 5) * 4
            cy = (y + b) / 2 - 3 + math.cos(time.monotonic() * 5) * 3
            self.canvas.coords(self.lens, cx - 7, cy - 7, cx + 7, cy + 7)
            self.canvas.coords(self.handle, cx + 5, cy + 5, cx + 12, cy + 12)
        if self.active != bool(bounds):
            self.active = bool(bounds)
            for item in (self.lens, self.handle):
                self.canvas.itemconfigure(item, state='normal' if self.active else 'hidden')
        if (self.sources, self.note) != (research.sources, research.note):
            self.sources, self.note = research.sources, research.note
            self.index = None
            self.draw()

    def input(self, button):
        if not self.sources:
            return
        if button in ('right', 'left'):
            delta = 1 if button == 'right' else -1
            if self.index is None:
                self.index = 0 if delta == 1 else len(self.sources) - 1
            else:
                self.index = (self.index + delta) % len(self.sources)
            self.draw()
        elif button == 'green' and self.index is not None:
            webbrowser.open(self.sources[self.index].url)

    def unbind(self):
        for item, handler in self.targets.items():
            self.canvas.tag_unbind(item, '<Button-1>', handler)
        self.targets.clear()

    def draw(self):
        c = self.canvas
        self.unbind()
        c.delete('research-footer')
        x = round(self.width * 0.05)

        def label(text, colour, font):
            nonlocal x
            item = c.create_text(
                x, self.y, text=text, fill=colour, font=font, anchor='w', tags='research-footer'
            )
            x = c.bbox(item)[2] + 18
            return item

        if not self.sources:
            if self.note:
                label(local_label(self.language, self.note), '#b9cde5', self.font)
            return
        slots = min(3, len(self.sources))
        first = (self.index or 0) // slots * slots
        label('Sources' if self.index is None else '‹   Sources   ›', '#c5d8ea', self.font)
        links = self.sources[first : first + slots]
        page_width = self.font.measure('12–14/18   ›') if len(self.sources) > slots else 0
        space = (self.width * 0.81 - x - page_width) // len(links) - 20
        for i, source in enumerate(links, first):
            domain = source.domain
            while domain and self.link_font.measure(domain + '… ↗') > space:
                domain = domain[1:]
            prefix = '…' if domain != source.domain else ''
            colour = '#ffe484' if i == self.index else '#83e7fc'
            item = label(prefix + domain + ' ↗', colour, self.link_font)
            self.targets[item] = c.tag_bind(
                item, '<Button-1>', lambda e, url=source.url: webbrowser.open(url)
            )
        if len(self.sources) > slots:
            label(f'{first + 1}–{first + len(links)}/{len(self.sources)}   ›', '#d5e8ff', self.font)
