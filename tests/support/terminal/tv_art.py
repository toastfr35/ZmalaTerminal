"""Original sample programme artwork for the offline Terminal TV fixture."""
from PIL import Image, ImageDraw


def landscape(channel: int) -> Image.Image:
    sky, horizon, ridge, water, shore = (
        ('#246eb0', '#ffe6ae', '#437498', '#24959e', '#103e50'),
        ('#693e94', '#ffb777', '#974969', '#c65b60', '#341d4b'),
        ('#111b54', '#83efce', '#307a87', '#215583', '#0c1b3d'),
    )[channel]
    frame = Image.new('RGB', (1280, 720))
    pen = ImageDraw.Draw(frame)
    for y in range(445):
        pen.line((0, y, 1280, y), Image.blend(Image.new('RGB', (1, 1), sky),
                 Image.new('RGB', (1, 1), horizon), y / 445).getpixel((0, 0)))
    pen.ellipse((795, 106, 971, 282), '#fff5ce')
    pen.polygon([(0, 335), (195, 210), (370, 312), (491, 256), (780, 389),
                 (1140, 236), (1280, 300), (1280, 450), (0, 450)], ridge)
    pen.polygon([(0, 220), (120, 270), (297, 390), (615, 445),
                 (980, 396), (1280, 290), (1280, 470), (0, 470)], shore)
    pen.rectangle((0, 440, 1280, 720), water)
    for i in range(34):
        x, y = 880 + i * 43 % 127 - 63, 446 + i * 7
        pen.line((x - 14 - i, y, x + 20 + i, y), horizon, 3)
    for x in (32, 96, 155, 202, 1176, 1220, 1270):
        for y in (165, 210, 255, 300):
            top = y + (x * 9 % 120)
            pen.polygon([(x, top), (x - 53, top + 149), (x + 53, top + 149)], shore)
    pen.polygon([(0, 365), (248, 480), (430, 511), (0, 560)], shore)
    pen.polygon([(1280, 350), (1100, 460), (1035, 480), (1280, 501)], shore)
    return frame


def people() -> Image.Image:
    image = Image.new('RGB', (360, 220), '#363156')
    pen = ImageDraw.Draw(image)
    for x, y, skin, hair, shirt in (
        (83, 111, '#ae674d', '#261f3c', '#ffc16d'),
        (277, 111, '#ffe3bd', '#e3dfef', '#81ded1'),
        (180, 83, '#f4ac84', '#4c2739', '#aa94fa'),
    ):
        pen.ellipse((x-80, y+55, x+80, y+225), shirt)
        pen.ellipse((x-53, y-55, x+53, y+54), hair)
        pen.ellipse((x-43, y-33, x+43, y+56), skin)
        for eye in (x-16, x+16):
            pen.ellipse((eye-3, y+4, eye+3, y+12), '#291d33')
        pen.arc((x-15, y+9, x+15, y+35), 15, 165, '#572d3b', 4)
    return image


def menu_art() -> list[Image.Image]:
    guide = Image.new('RGB', (360, 220), '#153e4a')
    pen = ImageDraw.Draw(guide)
    for y, split in ((34, 130), (91, 220), (148, 161)):
        pen.rounded_rectangle((26, y, split, y+38), 8, '#85e3cb')
        pen.rounded_rectangle((split+10, y, 334, y+38), 8, '#458781')
    pen.line((187, 15, 187, 205), '#ffdb91', 5)
    recordings = Image.new('RGB', (360, 220), '#54253c')
    pen = ImageDraw.Draw(recordings)
    for i, colour in enumerate(('#a94c61', '#d86874', '#ffac98')):
        x, y = 104-18*i, 22+19*i
        pen.rounded_rectangle((x, y, x+195, y+128), 14, colour, '#54253c', 4)
    pen.polygon([(149, 91), (149, 157), (202, 124)], '#54253c')
    return [landscape(0), guide, recordings, people()]
