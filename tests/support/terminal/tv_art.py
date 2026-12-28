"""Original sample programme artwork for the offline Terminal TV fixture."""
from pathlib import Path
from PIL import Image, ImageDraw


def landscape(channel: int) -> Image.Image:
    sky, horizon, ridge, water, shore = (
        ('#246eb0', '#ffe6ae', '#437498', '#24959e', '#103e50'),
        ('#693e94', '#ffb777', '#974969', '#c65b60', '#341d4b'),
        ('#111b54', '#83efce', '#307a87', '#215583', '#0c1b3d'),
        ('#399c96', '#ffefab', '#438859', '#7faa64', '#144742'),
        ('#f46759', '#ffcb73', '#ac5654', '#a74961', '#422852'),
        ('#5469db', '#baf6ed', '#487dce', '#359df2', '#123e76'),
        ('#4d2792', '#f994c5', '#9e4dac', '#783698', '#35205a'),
        ('#8c5544', '#ffe288', '#b47544', '#e4a44f', '#552f26'),
        ('#376694', '#e4f5ff', '#4f819e', '#598eb5', '#182d49'),
    )[channel % 9]
    frame = Image.new('RGB', (1280, 720))
    pen = ImageDraw.Draw(frame)
    top, bottom = Image.new("RGB", (1, 1), sky), Image.new("RGB", (1, 1), horizon)
    for y in range(445):
        pen.line((0, y, 1280, y), Image.blend(top, bottom, y / 445).getpixel((0, 0)))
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


ASSETS = Path(__file__).with_name('tv_assets')


def menu_art() -> list[Image.Image]:
    return [Image.open(ASSETS/f'{key}.png').convert('RGB')
            for key in ('channels', 'guide', 'recordings', 'family', 'power')]


def channel_logo(key: str) -> Image.Image:
    image = Image.open(ASSETS/'logos'/f'{key}-fr.png').convert('RGBA')
    return image.crop(image.getbbox())
