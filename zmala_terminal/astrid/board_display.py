"""Paint only changed pages, leaving Tk free to animate Astrid while a page is prepared."""

from concurrent.futures import Future
import logging
from threading import Thread
import time

from PIL import ImageTk

from .blackboard import Blackboard, Board
from .chalk import Slate


def prepare_page(size: tuple[int, int], state: Board, result: Future) -> None:
    try:
        slate = Slate(size)
        blank = slate.image.copy()
        cuts = slate.render(state)
        bands = [slate.image.crop((0, a, size[0], b)) for a, b in zip([0] + cuts[:-1], cuts)]
        result.set_result((blank, bands))
    except Exception as exc:
        result.set_exception(exc)


class BoardDisplay:
    def __init__(self, canvas, board: Blackboard, bounds: tuple[int, int, int, int]):
        self.canvas = canvas
        self.board = board
        self.left, self.top, width, height = bounds
        self.size = width, height
        self.state = None
        self.pending = None
        self.images = []
        self.lines = []
        self.next_line = 0

    def _image(self, image, top):
        photo = ImageTk.PhotoImage(image)
        self.images.append(photo)
        self.canvas.create_image(self.left, top, anchor='nw', image=photo, tags='blackboard')

    def _clear(self):
        self.canvas.delete('blackboard')
        self.images.clear()
        self.lines.clear()

    def _paint(self, now):
        if not self.pending.done():
            return
        self._clear()
        try:
            blank, self.lines = self.pending.result()
            self._image(blank, self.top)
            self.y = self.top
            self.next_line = now
        except Exception as exc:
            logging.warning('Astrid board unavailable (%s)', type(exc).__name__)
            self.board.hide()
        finally:
            self.pending = None

    def update(self) -> None:
        state = self.board.state
        now = time.monotonic()
        if self.state is not state:
            # Coalesce fast arrow presses instead of rendering every intermediate page.
            if self.pending and not self.pending.done():
                if not state.visible and self.images:
                    self._clear()
                return
            self.state = state
            self.lines.clear()
            self.pending = None
            if not state.visible:
                self._clear()
                return
            self.pending = Future()
            Thread(
                target=prepare_page,
                args=(self.size, state, self.pending),
                name='astrid-board',
                daemon=True,
            ).start()
        if self.pending:
            self._paint(now)
        if self.lines and now >= self.next_line:
            band = self.lines.pop(0)
            self._image(band, self.y)
            self.y += band.height
            self.next_line = now + 0.32
