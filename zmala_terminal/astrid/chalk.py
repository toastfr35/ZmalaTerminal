"""Render plain text and local chalk illustrations once per page, without a browser."""

from functools import lru_cache
from pathlib import Path
import unicodedata

from PIL import Image, ImageDraw, ImageFont

from .blackboard import Board, Page

ART = Path(__file__).with_name('chalk')
WHITE = '#fbf9ed'
GOLD = '#ffdc8b'
BLUE = '#abe5da'
MUTED = '#77948a'


@lru_cache(maxsize=32)
def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(ART / 'Kalam-Bold.ttf'), size, layout_engine=ImageFont.Layout.BASIC)


@lru_cache(maxsize=12)
def artwork(name: str) -> Image.Image:
    with Image.open(ART / (name + '.png')) as image:
        return image.convert('RGBA')


def letters(value: str) -> str:
    return unicodedata.normalize('NFKD', value.casefold()).encode('ascii', 'ignore').decode()


def weather_icon(condition: str) -> str:
    words = letters(condition)
    for icon, keys in (
        ('bolt', ('orage', 'tonnerre', 'thunder', 'storm')),
        ('snow', ('neige', 'grele', 'snow', 'sleet', 'hail')),
        ('rain', ('pluie', 'averse', 'bruine', 'pluv', 'rain', 'shower', 'drizzle')),
        ('showers', ('eclairc', 'partiel', 'variable', 'voile', 'mitige', 'partly cloudy', 'sunny intervals')),
        ('cloud', ('nuag', 'couvert', 'brume', 'gris', 'brouillard', 'cloud', 'fog', 'overcast', 'mist')),
        ('sun', ('soleil', 'ensoleill', 'clair', 'degage', 'beau temps', 'sun', 'clear')),
    ):
        if any(key in words for key in keys):
            return icon
    return ''


def wrap(value: str, face: ImageFont.FreeTypeFont, width: int) -> list[str]:
    if face.getlength(value) <= width:
        return [value]
    lines = []
    line = ''
    for word in value.split():
        joined = f'{line} {word}'.strip()
        if line and face.getlength(joined) > width:
            lines.append(line)
            line = word
        else:
            line = joined
    return lines + [line]


class Slate:
    def __init__(self, size: tuple[int, int]):
        self.sx, self.sy = size[0] / 750, size[1] / 568
        self.scale = min(self.sx, self.sy)
        self.image = artwork('slate').resize(size, Image.Resampling.BILINEAR)
        self.draw = ImageDraw.Draw(self.image)

    def point(self, x, y):
        return round(self.sx * x), round(self.sy * y)

    def line(self, points, color=BLUE, weight=2):
        self.draw.line([self.point(*p) for p in points], color, max(1, round(weight * self.scale)))

    def icon(self, name, centre, width):
        if not name:
            return
        pic = artwork(name)
        ratio = width * self.scale / pic.width
        x, y = self.point(*centre)
        w, h = max(1, round(pic.width * ratio)), max(1, round(pic.height * ratio))
        self.image.alpha_composite(
            pic.resize((w, h), Image.Resampling.BILINEAR), (x - w // 2, y - h // 2)
        )

    def write(self, value, box, size, color=WHITE, align='left'):
        x, y, width, height = box
        pixels, limit = self.point(width, height)
        for px in range(max(8, round(size * self.scale)), 6, -2):
            face = font(px)
            lines = wrap(value, face, pixels)
            widths = [face.getlength(line) for line in lines]
            if max(widths) <= pixels and len(lines) * px <= limit:
                break
        left, top = self.point(x, y)
        middle = top + (limit - (len(lines) - 1) * px) / 2
        for i, (line, length) in enumerate(zip(lines, widths)):
            offset = {'left': 0, 'right': pixels - length, 'center': (pixels - length) / 2}[align]
            self.draw.text((left + offset, middle + i * px), line, color, font=face, anchor='lm')
        return max(widths) / self.sx

    def heading(self, board: Board):
        title = letters(board.title)
        icon = ''
        if 'crepe' in title:
            icon = 'crepes'
        elif 'revolution francaise' in title or 'french revolution' in title:
            icon = 'flag'
        self.icon(icon, (620, 89), 158 if icon == 'crepes' else 102)
        available = 478 if icon else 650
        length = self.write(board.title, (48, 31, available, 56), 42)
        end = 48 + length
        self.line([(48, 94), (48 + length * 0.48, 90), (end, 92)], GOLD)
        self.line([(65, 98), (48 + length * 0.65, 94)], GOLD, 1)
        if board.detail:
            self.write(board.detail, (50, 103, available, 43), 26, BLUE)

    def footer(self, board: Board):
        self.line([(46, 483), (311, 481), (701, 483)], MUTED, 1)
        page = board.pages[board.index]
        self.write(page.section, (49, 489, 302, 45), 25, GOLD)
        self.draw.ellipse([self.point(375, 504), self.point(388, 517)], '#74e4a4')
        self.write('Masquer', (398, 490, 130, 44), 23, WHITE)
        count = len(board.pages)
        if count > 1:
            self.write(f'{board.index + 1} / {count}', (579, 490, 95, 44), 24, WHITE, 'center')
            self.line([(568, 501), (558, 512), (568, 523)], BLUE if board.index else MUTED, 3)
            self.line(
                [(684, 501), (695, 512), (684, 523)], BLUE if board.index + 1 < count else MUTED, 3
            )

    def forecast(self, rows, top):
        width = 670 / len(rows)
        for i, row in enumerate(rows):
            day, sky, high, low = (row.split('|') + [''] * 3)[:4]
            x = 40 + i * width
            if i:
                self.line([(x, top + 10), (x - 2, 299), (x, 446)], MUTED, 1)
            self.write(day, (x + 5, top, width - 10, 49), 29, WHITE, 'center')
            self.icon(weather_icon(sky), (x + width / 2, 270), 137)
            self.write(sky, (x + 5, 335, width - 10, 48), 27, WHITE, 'center')
            self.write(high, (x + 5, 393, width / 2 - 12, 60), 44, GOLD, 'right')
            self.write(low, (x + width / 2 + 7, 393, width / 2 - 12, 60), 34, BLUE)

    def rows(self, page: Page, top: int):
        timeline = page.layout == 'chronologie'
        height = min(107, (470 - top) / len(page.rows))
        if timeline:
            self.line([(238, top + 16), (239, top + height * len(page.rows) - 10)])
        for i, row in enumerate(page.rows):
            y = top + i * height
            mid = y + height / 2
            key, separator, body = row.partition('|')
            if timeline or page.layout == 'liste':
                x = 238 if timeline else 71
                r = 7 if timeline else 5
                self.draw.ellipse(
                    [self.point(x - r, mid - r), self.point(x + r, mid + r)], GOLD if timeline else WHITE
                )
            else:
                self.write(str(i + 1) + '.', (53, y, 47, height), 32, GOLD)
            start = 266 if timeline else 101
            if separator and body.strip():
                end = 214 if timeline else 316
                left = 44 if timeline else start
                self.write(
                    key.strip() or '•',
                    (left, y, end - left, height - 4),
                    30,
                    GOLD,
                    'right' if timeline else 'left',
                )
                start = end + 34 if not timeline else start
            else:
                body = row
            self.write(body.strip(), (start, y, 705 - start, height - 4), 31 if timeline else 34)
            yield round(self.sy * (y + height))

    def render(self, board: Board):
        self.heading(board)
        self.footer(board)
        top = 151 if board.detail else 117
        page = board.pages[board.index]
        if page.layout == 'meteo' and all(row.count('|') == 3 for row in page.rows):
            self.forecast(page.rows, top)
            return [self.image.height]
        cuts = list(self.rows(page, top))
        return cuts[:-1] + [self.image.height]
