"""Original sample programme artwork for the offline Terminal TV fixture."""
from math import cos, sin, radians
from PIL import Image, ImageDraw, ImageOps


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
    )[channel]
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


def backdrop(light: str, dark: str) -> Image.Image:
    gradient = Image.radial_gradient('L').resize((800, 800)).crop((0, 160, 800, 648))
    image = ImageOps.colorize(gradient, light, dark)
    pen = ImageDraw.Draw(image, 'RGBA')
    pen.ellipse((145, 401, 655, 457), (7, 12, 31, 62))
    for x, y, size in ((96, 152, 18), (690, 296, 14), (655, 65, 21), (137, 354, 9)):
        pen.polygon([(x-size, y), (x-3, y-3), (x, y-size), (x+3, y-3),
                     (x+size, y), (x+3, y+3), (x, y+size), (x-3, y+3)], '#fff1ca')
    return image


def television() -> Image.Image:
    image = backdrop('#75d5e6', '#194482')
    pen = ImageDraw.Draw(image)
    for x in (245, 555):
        pen.line((x, 424, 400, 242), '#11213b', 25)
    pen.line((315, 41, 400, 127, 501, 29), '#fff5d2', 10)
    pen.rounded_rectangle((142, 99, 658, 403), 49, '#602d2b')
    pen.rounded_rectangle((142, 90, 658, 385), 49, '#ffad49', '#ffe5a0', 9)
    pen.rounded_rectangle((163, 113, 548, 362), 40, '#232a46')
    mask = Image.new('L', (356, 221))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 355, 220), 32, 255)
    image.paste(landscape(1).resize(mask.size), (178, 127), mask)
    for y in (165, 245):
        pen.ellipse((568, y-31, 630, y+31), '#283252', '#fff2be', 6)
        pen.line((587, y+13, 611, y-13), '#fff2be', 7)
    for y in range(302, 348, 14):
        pen.rounded_rectangle((565, y, 633, y+6), 3, '#863e2d')
    return image


def guide() -> Image.Image:
    image = backdrop('#59ceb5', '#104c59')
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((182, 91, 592, 419), 32, '#203d56')
    pen.rounded_rectangle((182, 75, 592, 398), 32, '#fff2d4')
    pen.rounded_rectangle((182, 75, 592, 172), 30, '#eb5b52')
    pen.rectangle((182, 130, 592, 172), '#eb5b52')
    for x in (254, 517):
        pen.rounded_rectangle((x-12, 44, x+12, 122), 12, '#203d56')
    for i, colour in enumerate(('#208274', '#eb9a46', '#597cc0')):
        y = 199 + 60*i
        pen.rounded_rectangle((214, y, 253, y+39), 8, colour)
        pen.rounded_rectangle((274, y+10, 482-31*i, y+27), 7, '#577285')
    pen.ellipse((424, 218, 646, 440), '#ffdc84', '#754736', 9)
    pen.ellipse((445, 239, 625, 419), '#fff9e7')
    pen.line((535, 260, 535, 329, 586, 357), '#223350', 13)
    pen.ellipse((521, 315, 549, 343), '#e44b48')
    return image


def cassette() -> Image.Image:
    image = backdrop('#c08af0', '#47257a')
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((146, 93, 654, 405), 34, '#101329')
    pen.rounded_rectangle((146, 76, 654, 382), 34, '#343753', '#8681ac', 8)
    pen.rounded_rectangle((172, 105, 628, 269), 17, '#161b32')
    for x in (257, 543):
        for r, colour in ((71, '#f6e6c9'), (48, '#697796'), (23, '#181e36')):
            pen.ellipse((x-r, 187-r, x+r, 187+r), colour)
        for i in range(6):
            a = radians(i*60)
            u, v = x+35*cos(a), 187+35*sin(a)
            pen.ellipse((u-7, v-7, u+7, v+7), '#181e36')
    pen.polygon([(373, 144), (373, 230), (443, 187)], '#fff2ca')
    for y, colour in enumerate(('#ff7568', '#ffc463', '#66d1c9')):
        pen.rectangle((185, 294+y*19, 515, 312+y*19), colour)
    pen.ellipse((554, 286, 616, 348), '#ff4f61', '#ffb9b4', 6)
    return image


def telephone() -> Image.Image:
    image = backdrop('#ffbb6d', '#ac4145')
    pen = ImageDraw.Draw(image)
    for i in range(16):
        y = 188 + i*13
        pen.ellipse((129, y, 175, y+30), outline='#431e30', width=7)
    pen.arc((130, 351, 301, 445), 0, 180, '#431e30', 9)
    pen.rounded_rectangle((202, 346, 598, 435), 36, '#4a1830')
    pen.polygon([(210, 372), (299, 153), (501, 153), (590, 372)], '#ba263c')
    pen.rounded_rectangle((208, 318, 592, 410), 33, '#db3340')
    pen.rounded_rectangle((278, 127, 522, 232), 26, '#db3340')
    pen.rounded_rectangle((242, 372, 558, 382), 5, '#fa7564')
    for r, colour in ((111, '#8c2033'), (101, '#fff2ce'), (48, '#e54a43'), (33, '#ffbf76')):
        pen.ellipse((400-r, 261-r, 400+r, 261+r), colour)
    for i in range(10):
        angle = radians(68+i*31)
        x, y = 400+74*cos(angle), 261+74*sin(angle)
        pen.ellipse((x-15, y-15, x+15, y+15), '#502038')
    pen.arc((164, 53, 636, 267), 179, 361, '#691c32', 70)
    pen.arc((164, 42, 636, 252), 179, 361, '#e83940', 61)
    pen.arc((181, 53, 619, 233), 202, 338, '#ff9580', 9)
    for x in (202, 598):
        pen.rounded_rectangle((x-57, 117, x+57, 201), 24, '#72132f')
        pen.rounded_rectangle((x-57, 104, x+57, 182), 24, '#f34543')
        pen.rounded_rectangle((x-38, 117, x+18, 128), 5, '#ffa693')
    return image


def menu_art() -> list[Image.Image]:
    return [television(), guide(), cassette(), telephone()]
