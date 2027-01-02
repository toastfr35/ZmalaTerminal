"""Windows headset selection, worker COM setup and exclusive microphone ownership."""

from contextlib import contextmanager
import ctypes
import threading

import sounddevice as sd

from zmala_terminal.experimental.astrid.settings import DEVICE_TIMEOUT

_microphone = threading.Lock()
# On this Logi headset the strongest measured echo was -44.6 dBFS per 32 ms.
# Apply this margin only while Astrid speaks and while buffered echo drains.
LOGI_INTERRUPT_RMS = 10 ** (-43 / 20)


@contextmanager
def audio_thread():
    """WASAPI requires COM on each worker opening a device."""
    ole32 = ctypes.windll.ole32
    result = ole32.CoInitializeEx(None, 0)
    try:
        yield
    finally:
        if result in (0, 1):
            ole32.CoUninitialize()


def endpoint(direction: str, playback_api: str = 'MME') -> int:
    api = 'Windows WASAPI' if direction == 'input' else playback_api
    hosts = sd.query_hostapis()
    for index, device in enumerate(sd.query_devices()):
        if (
            hosts[device['hostapi']]['name'] == api
            and 'Logi USB Headset' in device['name']
            and device['max_' + direction + '_channels']
        ):
            return index
    raise RuntimeError('Casque USB indisponible')


@contextmanager
def microphone_lease():
    # A retry may start while the previous session is closing its WASAPI stream.
    if not _microphone.acquire(timeout=DEVICE_TIMEOUT):
        raise TimeoutError('Previous microphone session did not close')
    try:
        yield
    finally:
        _microphone.release()
