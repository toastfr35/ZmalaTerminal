"""Shared native Astrid screen. Platform adapters supply the session and remote."""

import logging
import queue
import threading
import time
import tkinter as tk

from zmala_terminal.experimental.astrid.motion import Motion
from .labels import label as local_label
from .language import conversation_language
from .assistant_portrait import PortraitView
from .atlas import PORTRAIT_SIZE
from zmala_terminal.common.paths import ROOT
from zmala_terminal.experimental.astrid.contact import AssistantContact
from zmala_terminal.experimental.astrid.settings import DEFAULT_MODEL, Phase, DEFAULT_PAUSE, PAUSES_MS


def captions_enabled(app):
    return (app.model.config or {}).get('astrid_captions') is True


class AssistantView(AssistantContact):
    def __init__(self, app):
        self.comparison = False
        self.demo = False
        self.automatic = False
        self.enter_hint = ''
        self.live = False
        self.language = 'fr'
        self.research_display = None
        self.tv_display = None
        self.board_display = None
        self.diagnostic = False
        self.recognition = False
        self.reply_model = DEFAULT_MODEL
        self.pause_ms = DEFAULT_PAUSE
        super().__init__(app)
        self.session = None
        self.start_failed = False
        self.canvas = tk.Canvas(app.root, highlightthickness=0, bg='#0d1723')
        self.folder = ROOT / 'data/kei-frames'
        self.portrait = None
        self.base_photo = None
        self.geometry = None
        self.status = ''
        self.caption = ''
        self.last_pose = None
        self.job = app.root.after(30, self.tick)

    @property
    def label(self):
        return 'Assistante IA' if self.app.language == 'fr' else 'AI assistant'

    def input(self, button):
        if not self.available():
            return False
        if self.start_failed:
            if button == 'red':
                self.leave()
            elif button == 'green':
                self.enter()
            return True
        if self.session:
            if button == 'red':
                self.leave()
            elif self.comparison or self.demo:
                if self.demo and button == 'green' and self.session.replay:
                    self.motion = Motion(seed=7)
                self.session.input(button)
            elif not self.comparison and self.session.phase is Phase.FAILED and button == 'green':
                self.enter()
            elif self.tv_display and self.tv_display.input(button):
                return True
            elif self.board_display and self.board_display.board.input(button):
                return True
            elif self.live and self.research_display:
                self.research_display.input(button)
            elif self.diagnostic:
                session = self.session
                if button in ('left', 'right'):
                    index = PAUSES_MS.index(self.pause_ms) + (1 if button == 'right' else -1)
                    self.pause_ms = PAUSES_MS[max(0, min(index, len(PAUSES_MS) - 1))]
                    session.detector.pause_ms = self.pause_ms
                elif (
                    button == 'green'
                    and session.last_clip
                    and not session.playing.is_set()
                    and not session.detector.frames
                ):
                    session.replay.set()
            return True
        return False

    def enter(self):
        self._release_session()
        if self.live:
            self.language = conversation_language(self.app.language)
        self.motion = Motion(seed=7 if self.demo else None)
        self.transcript = ''
        self.status = Phase.STARTING.value
        self.caption = ''
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.lift(self.canvas)
        self.geometry = None
        try:
            self.session = self.create_session()
            if self.demo or self.comparison:
                self.start_failed = False
                return
            if self.live:
                self.status = 'Connexion à GPT-Live…'
        except Exception as exc:
            logging.warning('Assistant initialization failed (%s)', type(exc).__name__)
            self.start_failed = True
            self.status = 'Assistant indisponible'
            return
        self.start_failed = False
        threading.Thread(target=self.session.capture, daemon=not self.live).start()

    def _release_session(self) -> None:
        self.board_display = None
        self.tv_display = None
        if self.session:
            self.session.stop()
            self.session = None
        if self.research_display:
            self.research_display.unbind()
            self.research_display = None
        self.last_pose = None
        self.check = None

    def leave(self) -> None:
        self.dismiss()
        self.app.render()

    def dismiss(self) -> None:
        self.follow_default = True
        self._release_session()
        self.start_failed = False
        self.canvas.place_forget()
        self.canvas.delete('all')
        self.geometry = None
        if self.portrait:
            self.portrait.close()
            self.portrait = None
        self.base_photo = None
        self.captions = {}
        self.transcript = self.caption = self.status = ''

    def create_session(self):
        raise NotImplementedError

    def poll_remote(self):
        """Linux receives input directly through the normal terminal dispatcher."""

    def diagnostic_view(self, w, h):
        raise NotImplementedError

    def refresh_header(self, width):
        key = self.app.scene.next_header
        if key == self.header_key:
            return
        self.canvas.delete('assistant-header')
        self.header = []
        previous = set(self.canvas.find_all())
        self.app.scene.header(self.canvas, width, self.header)
        for item in set(self.canvas.find_all()) - previous:
            self.canvas.addtag_withtag('assistant-header', item)
        self.header_key = key

    def layout(self, w, h):
        captions = captions_enabled(self.app)
        self.geometry = (w, h, captions)
        self.portrait_offset = 0
        if self.research_display:
            self.research_display.unbind()
        self.canvas.delete('all')
        self.app.scene.background(self.canvas, w, h)
        self.header_key = object()
        self.refresh_header(w)
        x = w // 2
        self.captions = {}
        if self.start_failed:
            self.canvas.create_text(
                x,
                h * 0.43,
                text=local_label(self.language, self.status),
                fill='#ff999f',
                font=(self.app.font_family, -round(h * 0.04), 'bold'),
            )
            self.canvas.create_text(
                x,
                h * 0.56,
                text=local_label(self.language, 'Bouton vert pour réessayer  ·  Rouge pour revenir'),
                fill='white',
                font=(self.app.font_family, -round(h * 0.03)),
            )
            return
        if self.comparison:
            self.session.layout(self, w, h)
            return
        if self.demo:
            self.canvas.create_text(
                x,
                h * 0.046,
                text='Astrid   ·   Démonstration',
                fill='#c1d9ef',
                font=(self.app.font_family, -round(h * 0.025), 'bold'),
            )
            self.demo_button = self.canvas.create_text(
                34,
                h * 0.972,
                anchor='w',
                fill='#99ead4',
                font=(self.app.font_family, -round(h * 0.025), 'bold'),
            )
        else:
            self.canvas.create_oval(x - 15, 20, x - 4, 40, fill='#b8c8d8', outline='')
            self.canvas.create_arc(
                x - 20, 28, x + 1, 47, start=180, extent=180, style='arc', outline='#b8c8d8', width=2
            )
            self.canvas.create_line(x - 10, 47, x - 10, 51, fill='#b8c8d8', width=2)
            self.meter = [
                self.canvas.create_rectangle(x + 6 + i * 7, 43 - i * 4, x + 10 + i * 7, 48, outline='')
                for i in range(4)
            ]
        if self.diagnostic:
            self.check = self.diagnostic_view(w, h)
            return
        size = min(720, round(h * PORTRAIT_SIZE / 1080), round(w * 0.8))
        if self.portrait is None or size != self.portrait.size:
            if self.portrait:
                self.portrait.close()
            self.portrait = PortraitView(self.canvas, self.folder, size)
        if self.live:
            from .research_display import ResearchDisplay
            from .board_display import BoardDisplay

            self.research_display = ResearchDisplay(self, w, h)
            if getattr(self.session, 'board', None):
                bounds = (round(w * .385), round(h * (.087 if captions else .106)),
                          round(w * .586), round(h * (.60 if captions else .789)))
                self.board_display = BoardDisplay(self.canvas, self.session.board, bounds)
            if getattr(self.session, 'tv_tools', None):
                from .tv_display import TVDisplay
                self.tv_display = TVDisplay(self, self.session.tv_tools, w, h)
        centre = 0.37 if captions or self.demo else 0.5
        self.base_photo = self.portrait.place(x, round(h * centre))
        self.displayed_status = None
        family = self.app.font_family
        self.state_item = self.canvas.create_text(
            w / 2,
            h * 0.68,
            state='normal' if captions or self.demo else 'hidden',
            font=(family, -min(round(w * 0.045), round(h * 0.035)), 'bold'),
            fill='#99ead4',
        )
        self.heard_item = self.canvas.create_text(
            w / 2,
            h * 0.77,
            font=(family, -round(h * 0.034), 'bold'),
            width=w * 0.90,
            justify='center',
            fill='#ffdf88',
        )
        self.caption_item = self.canvas.create_text(
            w / 2,
            h * 0.89,
            font=(family, -round(h * 0.029)),
            width=w * 0.85,
            justify='center',
            fill='white',
        )
        self.canvas.create_text(
            w - 34,
            h * 0.972,
            text='' if self.automatic else local_label(self.language, '●  Retour'),
            font=(family, -round(h * 0.025), 'bold'),
            anchor='e',
            fill='#ff999f',
        )
        self.last_pose = None

    def show_conversation(self, height):
        visible = captions_enabled(self.app)
        heard = local_label(self.language, 'Vous · ') + self.transcript if visible and self.transcript else ''
        self.show_caption(self.heard_item, heard, height, 0.034, 'bold')
        self.show_caption(self.caption_item, self.caption if visible else '', height, 0.029, 'normal')

    def show_caption(self, item, text, height, scale, weight):
        """Use readable text and page very long sentences inside their own band."""
        now = time.monotonic()
        previous, offset, deadline = self.captions.get(item, (None, 0, 0))
        if previous != text:
            offset = 0
        elif now < deadline:
            return
        # Bound text layout work on the Tk thread even for a multi-minute transcript.
        remaining = text[offset : offset + 256]
        prefix = '… ' if offset else ''
        maximum = round(height * scale)
        minimum = min(maximum, max(13, round(maximum * 0.7)))

        def fits(value):
            self.canvas.itemconfigure(item, text=prefix + value)
            bounds = self.canvas.bbox(item)
            return not bounds or bounds[3] - bounds[1] <= height * 0.105

        if offset + len(remaining) == len(text):
            for size in range(maximum, minimum - 1, -1):
                self.canvas.itemconfigure(item, font=(self.app.font_family, -size, weight))
                if fits(remaining):
                    self.captions[item] = (text, 0, now + 6 if offset else float('inf'))
                    return
        else:
            self.canvas.itemconfigure(item, font=(self.app.font_family, -minimum, weight))
        low, high = 0, len(remaining)
        while low + 1 < high:
            mid = (low + high) // 2
            if fits(remaining[:mid] + '…'):
                low = mid
            else:
                high = mid
        space = remaining.rfind(' ', low // 2, low)
        end = space + 1 if space >= 0 else max(low, 1)
        self.canvas.itemconfigure(item, text=prefix + remaining[:end].rstrip() + '…')
        self.captions[item] = (text, offset + end, now + 6)

    def animate(self, now, phase, jaw, level=0.0, *, reply_pending=False):
        pose = self.motion.sample(now, phase, jaw, level, reply_pending=reply_pending)
        if pose != self.last_pose:
            self.portrait.draw(pose)
            self.last_pose = pose

    def show_status(self, status):
        if self.displayed_status != status:
            self.canvas.itemconfigure(self.state_item, text=local_label(self.language, status))
            self.displayed_status = status

    def update_panels(self, width: int) -> None:
        display = self.board_display
        tv = self.tv_display
        if display and display.board.state.visible and tv:
            if tv.tools.pending:
                display.board.hide()
            else:
                tv.tools.panel = None
        if tv:
            tv.update()
            if not self.session:
                return
        if display:
            display.update()
        visible = (display and display.board.state.visible) or (tv and tv.tools.panel)
        offset = round(-width * 0.30) if visible else 0
        if offset != self.portrait_offset:
            for item in ('astrid-portrait', self.state_item):
                self.canvas.move(item, offset - self.portrait_offset, 0)
            self.portrait_offset = offset

    def tick(self):
        try:
            self.poll_remote()
            s = self.session
            if not s and not self.start_failed:
                return
            if not self.available():
                self.leave()
                return
            w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
            if min(w, h) < 50:
                return
            if self.geometry != (w, h, captions_enabled(self.app)):
                self.layout(w, h)
            self.refresh_header(w)
            if self.start_failed:
                return
            if self.comparison:
                s.update()
                return
            if self.demo:
                s.update(self, h)
                return
            while True:
                try:
                    turn, label, text = s.events.get_nowait()
                except queue.Empty:
                    break
                if not s.valid(turn):
                    continue
                if label == 'transcript':
                    self.transcript = text
                    continue
                if label == 'exit':
                    self.leave()
                    return
                self.status, self.caption = label, text
            fresh = s.mic_active
            for bar, threshold in zip(self.meter, (0.0015, 0.004, 0.012, 0.035)):
                self.canvas.itemconfigure(
                    bar,
                    fill=('#65e4af' if s.input_level >= threshold else '#465969')
                    if fresh
                    else '#333942',
                )
            if self.diagnostic:
                self.check.update(self, s, fresh)
                return
            pending = self.live and self.motion.mode == 'think' and s.audio.speech_queued()
            self.animate(
                time.monotonic(),
                s.phase,
                s.mouth(),
                s.input_level if fresh else 0.0,
                reply_pending=pending,
            )
            if not fresh and self.status in (Phase.LISTENING.value, Phase.RECORDING.value):
                self.status = 'Microphone inactif'
            elif fresh and self.status == 'Microphone inactif':
                self.status = s.phase.value
            research = s.research_view if self.live else None
            self.show_status(
                'Je fais une recherche…' if research and research.searching else self.status
            )
            if research:
                self.research_display.update(research, self.state_item)
            self.show_conversation(h)
            if self.live:
                self.update_panels(w)
        finally:
            if not self.app.closed:
                animating = self.comparison and self.session and self.session.player.stream is not None
                self.job = self.app.root.after(8 if animating else 25, self.tick)

    def close(self):
        self.app.root.after_cancel(self.job)
        self.dismiss()
