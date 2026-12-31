#!/usr/bin/python3
# ZMALA_USB_POWER_CAPABILITY=hdmi-pcm-v1
"""Fixed Pi 4 USB power helper. Installed root-owned; no arbitrary commands/paths."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import stat
import sys

USB = Path('/sys/bus/usb/devices')


# @llr LLR-TERM-MAINT-028
def maintenance_active(path=Path('/run/zmalacall-updater/state.json'), root_uid=0):
    """Cleanup must retain a root maintenance fence even after producer failure."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, 'r', encoding='utf-8') as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != root_uid
                    or info.st_mode & 0o022 or info.st_size > 8192):
                return False
            state = json.loads(stream.read(8193))
        return (state.get('phase') in ('updating', 'checking', 'rollback', 'recovery_failed')
                and isinstance(state.get('nonce'), str)
                and re.fullmatch('[a-f0-9]{32}', state['nonce']) is not None)
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=12)


def devices():
    found = []
    for path in USB.iterdir():
        if not (path / 'idVendor').exists():
            continue
        identity = tuple((path / name).read_text().strip().lower() for name in ('idVendor', 'idProduct'))
        kind = (path / 'bDeviceClass').read_text().strip()
        onboard_hub = kind == '09' and (
            re.fullmatch(r'usb\d+', path.name) or path.name == '1-1'
        )
        if not onboard_hub:  # An attached hub can hide equipment that cannot safely lose power.
            found.append((path, identity))
    return found


def validate_board():
    if not Path('/proc/device-tree/model').read_bytes().startswith(b'Raspberry Pi 4 Model B'):
        raise RuntimeError('USB power experiment requires Raspberry Pi 4 Model B')
    for hub, identity in [('1-1', ('2109', '3431')), ('usb2', ('1d6b', '0003'))]:
        actual = tuple((USB / hub / name).read_text().strip() for name in ('idVendor', 'idProduct'))
        if actual != identity:
            raise RuntimeError('Unexpected USB hub topology')


def switch(action):
    # -e avoids implicitly switching the companion hub a second time.
    errors = []
    for hub, power_bit in (('1-1', 0x0100), ('2', 0x0200)):
        try:
            run('/usr/sbin/uhubctl', '-e', '-l', hub, '-a', action)
            # @llr LLR-TERM-POWER-017
            # USB 2 and USB 3 use different power bits. An unpowered USB 2
            # port with other status flags set need not print the word "off".
            result = run('/usr/sbin/uhubctl', '-e', '-l', hub)
            states = re.findall(r'^\s*Port ([1-4]): ([0-9a-fA-F]{4})(?:[ \t]|$)',
                                result.stdout, re.MULTILINE)
            if (sorted(port for port, _ in states) != list('1234')
                    or any(bool(int(state, 16) & power_bit) != (action == 'on')
                           for _, state in states)):
                raise RuntimeError('USB hub ' + hub + ' did not confirm power ' + action)
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            if action != 'on':
                raise
            # Either hub can restore the ganged supply. Try both even if one fails.
            errors.append(str(error))
    if errors:
        raise RuntimeError('; '.join(errors))


# @llr LLR-TERM-POWER-015
def onboard_hdmi_pcm(node, sound=Path('/sys/class/sound')):
    """Only exempt a playback node positively identified as onboard VC4 HDMI."""
    match = re.fullmatch(r'pcmC(\d+)D\d+p', node.name)
    if not match:
        return False
    card = sound / ('card' + match[1])
    try:
        return ((card / 'id').read_text().strip() in ('vc4hdmi0', 'vc4hdmi1')
                and (card / 'device/driver').readlink().parts[-4:] == ('bus', 'platform', 'drivers', 'vc4_hdmi'))
    except OSError:
        return False


CAMERAS = {('0525', 'a4ad'), ('0525', 'a4b0')}
SOLO_HD = ('2040', '8268')
RECORDINGS = Path('/mnt/zmalausb')
MOUNT_UNIT = 'mnt-zmalausb.mount'


def recording_disk():
    """Only the single-partition recording stick selected by the host is eligible."""
    unit = Path('/etc/systemd/system') / MOUNT_UNIT
    match = re.search(r'^What=/dev/disk/by-uuid/([0-9A-F]{4}-[0-9A-F]{4})$', unit.read_text(), re.M)
    if not match or not RECORDINGS.is_mount():
        raise RuntimeError('Recording drive not mounted or not configured')
    device = (Path('/dev/disk/by-uuid') / match[1]).resolve(strict=True)
    partition = (Path('/sys/class/block') / device.name).resolve(strict=True)
    disk = partition.parent
    if not (partition/'partition').exists() or list(disk.glob('*/partition')) != [partition/'partition']:
        raise RuntimeError('Unexpected recording disk layout')
    if device.stat().st_rdev != RECORDINGS.stat().st_dev:
        raise RuntimeError('Wrong recording drive')
    return disk, device


def check_unused(nodes):
    if nodes:
        opened = subprocess.run(['/usr/bin/fuser', *map(str, nodes)], capture_output=True, timeout=5)
        if opened.returncode != 1:
            raise RuntimeError('Camera or audio still open; leaving USB power on')


def prepare_drive(disk, partition):
    if any((disk/'holders').iterdir()) or any((disk/partition.name/'holders').iterdir()):
        raise RuntimeError('Recording drive has other users')
    run('/usr/bin/systemctl', 'stop', MOUNT_UNIT)
    numbers = {(path/'dev').read_text().strip() for path in (disk, disk/partition.name)}
    if RECORDINGS.is_mount() or any(line.split()[2] in numbers
                                    for line in Path('/proc/self/mountinfo').read_text().splitlines()):
        raise RuntimeError('Recording drive is still mounted')
    check_unused([partition, Path('/dev') / disk.name])


def equipment(attached):
    cameras, tuners, disks = [], [], []
    for path, identity in attached:
        if identity in CAMERAS:
            cameras.append(path)
        elif identity == SOLO_HD:
            tuners.append(path)
        elif (path/'bDeviceClass').exists() and any(path.glob('*:*/host*')):
            disks.append(path)
        else:
            raise RuntimeError('Other USB peripherals present; leaving power on')
    if len(cameras) != 1:
        raise RuntimeError('Expected exactly one C10 or C20 before powering down')
    if len(tuners) > 1 or len(disks) > 1 or (disks and not tuners):
        raise RuntimeError('Unexpected TV USB configuration')
    drive = recording_disk() if disks else None
    if drive and disks[0].resolve() not in drive[0].parents:
        raise RuntimeError('Other USB storage present')
    return cameras + tuners, drive


def power(action):
    # @llr LLR-TERM-MAINT-028
    if action == 'restore':
        if os.geteuid() != 0:
            raise PermissionError('Cleanup restoration requires root')
        if maintenance_active():
            return  # No USB enumeration or control transfer during maintenance.
        action = 'on'
    validate_board()
    if action == 'on':
        # @llr LLR-TERM-POWER-016
        switch('on')
        return
    attached = devices()
    media, drive = equipment(attached)
    nodes = list(Path('/dev').glob('video*'))
    nodes.extend(node for node in Path('/dev/snd').glob('pcm*') if not onboard_hdmi_pcm(node))
    if len(media) > 1:
        nodes.extend(Path('/dev/dvb').glob('adapter*/*'))
    check_unused(nodes)
    controls = [device/'authorized' for device in media]
    if any(node.read_text().strip() != '1' for node in controls):
        raise RuntimeError('Camera is not authorized; leaving USB power on')
    try:
        if drive:
            prepare_drive(*drive)
        if len(media) > 1:
            if sorted(devices()) != sorted(attached):
                raise RuntimeError('USB topology changed')
            check_unused(nodes)
        for node in controls:
            node.write_text('0')
        switch('off')
    except Exception:
        print('USB power-off failed; restoring power', file=sys.stderr, flush=True)
        try:
            switch('on')
        finally:
            for node in controls:
                if node.exists():
                    node.write_text('1')
            if drive and not RECORDINGS.is_mount():
                run('/usr/bin/systemctl', '--no-block', 'start', MOUNT_UNIT)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('on', 'off', 'restore'))
    try:
        power(parser.parse_args().action)
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
