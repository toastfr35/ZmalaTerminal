"""Bake Kei's model parameters on the development PC. No Live2D runtime on the terminal."""

import argparse
from pathlib import Path
from PIL import Image
import glfw
import live2d
from OpenGL import GL
import numpy as np
from zipfile import ZipFile, ZIP_DEFLATED
from zmala_terminal.experimental.astrid.atlas import ATLAS, EYES, JAW, BORDER, PORTRAIT_SIZE, Atlas, sized
from zmala_terminal.experimental.astrid.motion import STEPS

HERE = Path(__file__).resolve().parent
OUT = HERE / 'zmala_terminal/data/kei-frames'
# Horizontal turn, chin, roll, gaze, brow, smile, smiling eyes, cheeks.
TARGETS = {
    'welcome': (3, -8, 5, -0.08, 0.10, 0.25, 0.95, 0.68, 0.35),
    'listen': (-3, -7, -4, 0.08, 0.12, 0.39, 0.42, 0.08, 0.05),
    'think': (5, 8, -9, 0, 0, 0.54, -0.45, 0, 0.05),
    'speak': (-5, 4, 5, 0.11, -0.04, 0.40, 0.57, 0.24, 0.12),
}


def draw(model, target, amount, jaw=0, eyelid=1, gaze=0):
    x, y, z, gx, gy, brow, smile, eyes, blush = target
    thinking = target == TARGETS['think']
    params = dict(
        AngleX=x,
        AngleY=y,
        AngleZ=z,
        BrowLY=brow,
        BrowRY=-0.26 if thinking else brow * 0.85,
        EyeLSmile=eyes,
        EyeRSmile=eyes,
        Cheek=blush,
        BodyAngleZ=z * 0.24,
        BodyAngleX=x * 0.3,
    )
    live2d.clearBuffer(0, 0, 0, 0)
    model.Update(0)
    for name, value in params.items():
        model.SetParamById('Param' + name, float(value * amount))
    for name, value in dict(
        EyeBallX=gx * amount + 0.24 * gaze,
        EyeBallY=gy * amount + 0.18 * abs(gaze),
        MouthForm=0.22 + (smile - 0.22) * amount,
        MouthOpenY=jaw / 12,
        EyeLOpen=eyelid,
        EyeROpen=eyelid * (1 - 0.13 * amount) if thinking else eyelid,
    ).items():
        model.SetParamById('Param' + name, float(value))
    model.Draw()
    return (
        np.frombuffer(GL.glReadPixels(0, 0, 720, 720, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE), dtype=np.uint8)
        .reshape(720, 720, 4)[::-1]
        .copy()
    )


def strip(frame, base, bounds, overlay=False):
    x, y, r, b = bounds
    delta = np.max(np.abs(frame.astype('i2') - base), axis=2)
    rows, cols = np.where(delta > 4)
    if len(rows) and (cols.min() < x or cols.max() >= r or rows.min() < y or rows.max() >= b):
        raise ValueError(f'Model movement outside {bounds}')
    if overlay:
        frame[delta == 0] = 0
    return frame[y - BORDER : b + BORDER, x - BORDER : r + BORDER].tobytes()


def bake(model):
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / ATLAS
    temporary = target.with_suffix('.tmp')
    with ZipFile(temporary, 'w', ZIP_DEFLATED, compresslevel=1) as archive:
        for name, target_params in TARGETS.items():
            for step in range(0 if name == 'welcome' else 1, STEPS + 1):
                prefix = (f'{name}{step}' if step else 'rest') + '/'
                amount = step / STEPS
                base = draw(model, target_params, amount)
                archive.writestr(prefix + 'base', base.tobytes())
                for level in range(13):
                    frame = draw(model, target_params, amount, level) if level else base
                    if not step:
                        Image.fromarray(frame).save(OUT / f'0-{level}.png')
                        blink = draw(model, target_params, amount, level, eyelid=0)
                        Image.fromarray(blink).save(OUT / f'1-{level}.png')
                    archive.writestr(prefix + f'jaw{level}', strip(frame, base, JAW))
                for i, open_fraction in enumerate((0.5, 0), 1):
                    blink = draw(model, target_params, amount, eyelid=open_fraction)
                    archive.writestr(prefix + f'eyes{i}', strip(blink, base, EYES, True))
                # The glance can lead the tilt, linger and return independently.
                if not step or name == 'think':
                    for gaze in (-4, -3, -2, -1, 1, 2, 3, 4):
                        glance = draw(model, target_params, amount, gaze=gaze)
                        archive.writestr(prefix + f'eyes-look{gaze}', strip(glance, base, EYES, True))
                    for gaze in (-4, 4):
                        closing = draw(model, target_params, amount, eyelid=0.5, gaze=gaze)
                        archive.writestr(prefix + f'eyes-half{gaze}', strip(closing, base, EYES, True))
    temporary.replace(target)
    print(target, target.stat().st_size)


def prepare(size):
    """Pre-scale the layers so Tk only copies pixels on the target device."""
    target = sized(OUT, size)
    temporary = target.with_suffix('.tmp')
    atlas = Atlas(OUT, size, source=True)
    try:
        with ZipFile(temporary, 'w') as archive:
            for name in atlas.archive.namelist():
                pose, layer = name.split('/')
                archive.writestr(name, atlas.image(pose, layer).tobytes())
        temporary.replace(target)
    finally:
        atlas.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path, help='Path to the local .model3.json file')
    args = parser.parse_args()
    if not args.model.is_file():
        parser.error('Model not found')
    if not glfw.init():
        raise RuntimeError('GLFW unavailable')
    glfw.window_hint(glfw.VISIBLE, 0)
    window = glfw.create_window(720, 720, 'Astrid', None, None)
    try:
        glfw.make_context_current(window)
        live2d.init()
        live2d.glInit()
        model = live2d.Model()
        model.LoadModelJson(str(args.model.resolve()))
        model.Resize(720, 720)
        model.SetAutoBlink(False)
        model.SetAutoBreath(False)
        bake(model)
        for size in (429, 440, PORTRAIT_SIZE, 594):
            prepare(size)
    finally:
        glfw.destroy_window(window)
        glfw.terminate()


if __name__ == '__main__':
    main()
