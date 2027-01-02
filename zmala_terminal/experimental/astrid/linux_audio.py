"""Nuroum ALSA adapter for the optional native Astrid contact."""

import ctypes as C
from contextlib import contextmanager
import errno
import threading
import time

import numpy as np

from zmala_terminal.experimental.astrid.audio import BLOCK, LiveAudio
from zmala_terminal.experimental.astrid.settings import MIC_RATE
from zmala_terminal.linux.nuroum import audio_card

PLAYBACK, CAPTURE = 0, 1
NONBLOCK, S16_LE, INTERLEAVED = 1, 2, 3


def alsa():
    lib = C.CDLL('libasound.so.2')
    ptr, integer, frames = C.c_void_p, C.c_int, C.c_ulong
    for name, args in {
        'open': [C.POINTER(ptr), C.c_char_p, integer, integer],
        'set_params': [ptr, integer, integer, integer, integer, integer, integer],
        'close': [ptr],
        'delay': [ptr, C.POINTER(C.c_long)],
        'recover': [ptr, integer, integer],
        'readi': [ptr, ptr, frames],
        'writei': [ptr, ptr, frames],
        'wait': [ptr, integer],
    }.items():
        fn = getattr(lib, 'snd_pcm_' + name)
        fn.argtypes = args
        fn.restype = C.c_long if name in ('readi', 'writei') else integer
    return lib


def check(code):
    if code < 0:
        raise OSError(-code, 'ALSA stream unavailable')
    return code


@contextmanager
def stream(lib, name, direction, channels):
    handle = C.c_void_p()
    check(lib.snd_pcm_open(C.byref(handle), name.encode(), direction, NONBLOCK))
    try:
        check(lib.snd_pcm_set_params(handle, S16_LE, INTERLEAVED, channels, MIC_RATE, 1, 80000))
        yield handle
    finally:
        lib.snd_pcm_close(handle)


def transfer(lib, handle, operation, block, stopped):
    """Handle partial periods, interruptible waits and recoverable ALSA overruns."""
    offset = 0
    recovered = False
    while offset < len(block) and not stopped.is_set():
        n = operation(handle, block.ctypes.data + offset * block.strides[0], len(block) - offset)
        if n > 0:
            offset += n
            continue
        if n in (0, -errno.EAGAIN):
            n = lib.snd_pcm_wait(handle, 40)
            if n >= 0:
                continue
        check(lib.snd_pcm_recover(handle, n, 1))
        recovered = True
    return recovered


class NuroumAudio(LiveAudio):
    def __init__(self, power):
        # Room-speaker interruption tuning requires an acoustic test on the device.
        super().__init__(interrupt_rms=0.025)
        self.power = power
        self.stopped = threading.Event()

    def open(self, stack):
        if self.power:
            self.power.require(urgent=True)
            deadline = time.monotonic() + 10
            while not self.power.ready:
                if time.monotonic() >= deadline or self._silent:
                    raise TimeoutError('USB audio did not wake')
                time.sleep(0.05)
        device = f'plughw:CARD={audio_card()},DEV=0'
        lib = alsa()
        speaker = stack.enter_context(stream(lib, device, PLAYBACK, 2))
        mic = stack.enter_context(stream(lib, device, CAPTURE, 1))
        threads = []

        def shutdown():
            self.stopped.set()
            for thread in threads:
                thread.join()

        stack.callback(shutdown)
        for target, handle in ((self.capture_input, mic), (self.play_output, speaker)):
            thread = threading.Thread(target=self.pump, args=(target, lib, handle), daemon=True)
            thread.start()
            threads.append(thread)

    def pump(self, target, lib, handle):
        try:
            target(lib, handle)
        except OSError:
            # The shared session checks freshness of both streams and reports failure.
            self.stopped.set()

    def capture_input(self, lib, handle):
        data = np.empty(BLOCK, dtype='<i2')
        while not self.stopped.is_set():
            overflow = transfer(lib, handle, lib.snd_pcm_readi, data, self.stopped)
            if not self.stopped.is_set():
                self.push_input(data, overflow=overflow)

    def play_output(self, lib, handle):
        out = np.empty((BLOCK, 2), dtype='f')
        delay = C.c_long()
        underflow = False
        while not self.stopped.is_set():
            if lib.snd_pcm_delay(handle, C.byref(delay)) < 0:
                delay.value = 0
            self.pull_output(out, delay=max(0, delay.value) / MIC_RATE, underflow=underflow)
            pcm = (np.clip(out, -1.0, 1.0) * 32767).astype('<i2')
            underflow = transfer(lib, handle, lib.snd_pcm_writei, pcm, self.stopped)
