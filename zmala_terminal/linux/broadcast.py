"""Linux DVBv5 frontend and section filters for ARM64."""

import ctypes
import fcntl
import os
import select
import struct
import time
from contextlib import contextmanager
from pathlib import Path

ADAPTER = Path("/dev/dvb/adapter0")


@contextmanager
def tuned(frequency, delivery):
    with (ADAPTER / "frontend0").open("r+b", buffering=0) as frontend:
        properties = [(2, 0), (17, delivery), (3, frequency), (5, 8000000), (1, 0)]
        data = ctypes.create_string_buffer(b"".join(struct.pack("=I12xI56x", *p) for p in properties))
        fcntl.ioctl(frontend, 0x40106F52, struct.pack("@IP", len(properties), ctypes.addressof(data)))
        for _ in range(20):
            time.sleep(0.1)
            if fcntl.ioctl(frontend, 0x80046F45, bytes(4))[0] & 16:
                yield True
                return
        yield False


def sections(pid, table, mask, seconds):
    with (ADAPTER / "demux0").open("r+b", buffering=0) as demux:
        fcntl.ioctl(demux, 0x6F2D, 1024 * 1024)
        params = struct.pack("=HB15xB31x2xII", pid, table, mask, 0, 5)
        fcntl.ioctl(demux, 0x403C6F2B, params)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if select.select([demux], [], [], max(0, end - time.monotonic()))[0]:
                yield os.read(demux.fileno(), 4096)


def number(data):
    return int.from_bytes(data, "big")


def descriptors(data):
    while len(data) >= 2:
        size = data[1] + 2
        if size > len(data):
            break
        yield data[0], data[2:size]
        data = data[size:]


def services(section):
    data = section[11:-4]
    while len(data) >= 5:
        size = number(data[3:5]) & 4095
        for tag, value in descriptors(data[5 : 5 + size]):
            if tag == 72 and len(value) >= 3 and value[0] in (1, 17, 22, 25, 31):
                name = value[3 + value[1] :].decode("latin1").strip()
                if name and not data[3] & 16:
                    yield number(data[:2]), name
        data = data[5 + size :]


# @llr LLR-TERM-CONFIG-019
def channel_numbers():
    """Read the UK logical channel descriptor from the actual network table."""
    numbers = {}
    received = set()
    for section in sections(16, 0, 0, 10):
        if section[0] != 64:
            continue
        received.add(section[6])
        data = section[12 + (number(section[8:10]) & 4095) : -4]
        while len(data) >= 6:
            size = number(data[4:6]) & 4095
            for tag, value in descriptors(data[6 : 6 + size]):
                if tag == 131:
                    for offset in range(0, len(value) - 3, 4):
                        sid = number(value[offset : offset + 2])
                        numbers[sid] = number(value[offset + 2 : offset + 4]) & 1023
            data = data[6 + size :]
        if len(received) == section[7] + 1:
            break
    return numbers


def lineup(channels, numbers):
    for channel in channels:
        channel["number"] = numbers.get(channel["id"])
    return sorted(channels, key=lambda c: (c["number"] or 1024, c["name"]))


def scan(progress):
    found = {}
    numbers = {}
    for delivery in (3, 16):
        for channel in range(21, 49):
            progress((0 if delivery == 3 else 28) + channel - 21)
            freq = (306 + 8 * channel) * 1000000
            with tuned(freq, delivery) as locked:
                if not locked:
                    continue
                for section in sections(17, 0, 0, 5):
                    if section[0] != 66:
                        continue
                    for sid, name in services(section):
                        found.setdefault(sid, dict(id=sid, name=name, frequency=freq, delivery=delivery))
                    if section[6] == section[7] == 0:
                        break
                if found and not numbers:
                    numbers = channel_numbers()
    return lineup(list(found.values()), numbers)


def bcd(data):
    return sum((byte // 16 * 10 + byte % 16) * factor for byte, factor in zip(data, (3600, 60, 1)))


def programme_title(descriptor):
    if len(descriptor) < 5:
        return ""
    length = descriptor[3]
    title = descriptor[4 : 4 + length]
    if not title or title[0] == 31:
        return ""
    name = title.decode("latin1").strip()
    rest = descriptor[4 + length :]
    if name.endswith("...") and rest:
        summary = rest[1 : 1 + rest[0]].decode("latin1").strip()
        if summary.startswith("..."):
            # Freeview sometimes continues the title before the first sentence of the synopsis.
            continuation = summary[3:].lstrip()
            for pos, char in enumerate(continuation):
                if char in ".:!?" and (pos + 1 == len(continuation) or continuation[pos + 1].isspace()):
                    tail = continuation[:pos + (char in "!?")].strip()
                    if tail:
                        name = name[:-3].rstrip() + " " + tail
                    break
    return name


def events(section):
    if not 78 <= section[0] <= 111:
        return
    sid = number(section[3:5])
    data = section[14:-4]
    while len(data) >= 12:
        start = (number(data[2:4]) - 40587) * 86400 + bcd(data[4:7])
        end = start + bcd(data[7:10])
        size = number(data[10:12]) & 4095
        for tag, value in descriptors(data[12 : 12 + size]):
            if tag == 77 and (title := programme_title(value)):
                yield sid, start, end, title
        data = data[12 + size :]


def guide(station, seconds=50):
    with tuned(station["frequency"], station["delivery"]) as locked:
        if locked:
            for section in sections(18, 0, 0, seconds):
                yield from events(section)


def streams(station):
    for pat in sections(0, 0, 0, 4):
        for pos in range(8, len(pat) - 4, 4):
            if number(pat[pos : pos + 2]) == station["id"]:
                pid = number(pat[pos + 2 : pos + 4]) & 8191
                for pmt in sections(pid, 0, 0, 4):
                    if number(pmt[3:5]) != station["id"]:
                        continue
                    data = pmt[12 + (number(pmt[10:12]) & 4095) : -4]
                    pids = [0, pid, number(pmt[8:10]) & 8191]
                    while len(data) >= 5:
                        pids.append(number(data[1:3]) & 8191)
                        data = data[5 + (number(data[3:5]) & 4095) :]
                    return set(pids)
    raise OSError("No programme map")


@contextmanager
def transport(station):
    from contextlib import ExitStack

    with tuned(station["frequency"], station["delivery"]) as locked, ExitStack() as stack:
        if not locked:
            raise OSError("No signal")
        try:
            pids = streams(station)
        except OSError:
            pids = streams(station)
        dvr = stack.enter_context((ADAPTER / "dvr0").open("rb", buffering=0))
        fcntl.ioctl(dvr, 0x6F2D, 4 * 1024 * 1024)
        for pid in pids:
            demux = stack.enter_context((ADAPTER / "demux0").open("r+b", buffering=0))
            fcntl.ioctl(demux, 0x40146F2C, struct.pack("@HIIII", pid, 0, 2, 20, 4))

        class LiveStream:
            def read(self, size):
                if not select.select([dvr], [], [], 5)[0]:
                    raise OSError("Tuner timeout")
                return dvr.read(size)

        yield LiveStream()
