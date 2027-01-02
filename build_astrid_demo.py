"""Stage a private development bundle, with no credentials or microphone recordings."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import zipfile

from zmala_terminal.experimental.astrid.atlas import PORTRAIT_SIZE, sized

ROOT = Path(__file__).resolve().parent
ART = ROOT / 'zmala_terminal/data/kei-frames'


def files():
    tracked = subprocess.check_output(
        ['git', 'ls-files', '-z', 'zmala_terminal/common', 'zmala_terminal/linux'], cwd=ROOT
    )
    for entry in tracked.decode().split(chr(0)):
        if entry:
            yield ROOT / entry
    yield from (ROOT / 'zmala_terminal/experimental').rglob('*.py')
    yield ROOT / 'run_astrid_demo.py'
    for name in ('test_astrid_linux', 'test_astrid_motion', 'test_kei_live', 'test_astrid_portable'):
        yield ROOT / f'tests/{name}.py'
    yield ART / 'demo.json'
    yield ROOT / 'zmala_terminal/experimental/astrid/halo.png'
    yield from (ROOT / 'zmala_terminal/experimental/astrid/chalk').glob('*.*')
    yield ROOT / 'tests/test_astrid_board.py'
    yield sized(ART, PORTRAIT_SIZE)
    yield from ART.glob('[01]-*.png')


def build(out, wheels):
    track = json.loads((ART / 'demo.json').read_text(encoding='utf-8'))
    if set(track) != {'levels', 'cues'}:
        raise ValueError('Unexpected demo metadata')
    with tarfile.open(out, 'w:gz', compresslevel=2) as bundle:
        for path in sorted(set(files())):
            if path.is_symlink() or not path.is_file():
                raise ValueError(path)
            bundle.add(path, path.relative_to(ROOT).as_posix(), recursive=False)
        for name in ('websockets', 'scipy'):
            (wheel,) = wheels.glob(name + '-*-cp313-*-*aarch64.whl')
            with zipfile.ZipFile(wheel) as z:
                if z.testzip() is not None:
                    raise ValueError(wheel)
            bundle.add(wheel, 'wheels/' + wheel.name)
    with out.open('rb') as f:
        print(out.name, out.stat().st_size, hashlib.file_digest(f, 'sha256').hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('wheels', type=Path)
    args = parser.parse_args()
    build(args.output, args.wheels)
