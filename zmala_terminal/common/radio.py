"""Decode direct French radio streams without passing network URLs to FFmpeg."""

from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass
from http.client import HTTPSConnection, HTTPException
from ipaddress import ip_address
import re
import socket
import threading
from urllib.parse import urljoin, urlsplit


@dataclass(frozen=True)
class Station:
    key: str
    name: str
    genre: str
    url: str
    codec: str = "MP3"


def stations_from(config):
    rows = (config or {}).get("radio_stations")
    if not isinstance(rows, list):
        return ()
    result = {}
    for row in rows[:12]:
        if not isinstance(row, dict):
            continue
        try:
            station = Station(**row)
        except TypeError:
            continue
        if not isinstance(station.name, str) or not station.name.strip():
            continue
        if (
            all(
                isinstance(value, str) and 0 < len(value) <= 1024
                for value in vars(station).values()
            )
            and station.codec in ("MP3", "AAC")
            and station.url.startswith("https://")
        ):
            result[station.key] = station
    return tuple(result.values())


def public_connect(address, timeout, source_address):
    # Check the exact numeric destination of each connection, including redirects.
    for family, kind, proto, _, endpoint in socket.getaddrinfo(
        *address, type=socket.SOCK_STREAM
    ):
        ip = ip_address(endpoint[0])
        if not ip.is_global or ip.is_multicast:
            continue
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(timeout)
            sock.connect(endpoint)
            return sock
        except OSError:
            sock.close()
    raise OSError("No reachable public stream address")


class PlaybackStop(threading.Event):
    stream = None

    def set(self):
        super().set()
        sock = self.stream
        if sock is not None:
            with suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)


@contextmanager
def open_stream(url, stopped, timeout=6):
    for _ in range(5):
        dest = urlsplit(url)
        if (
            stopped.is_set()
            or dest.scheme != "https"
            or not dest.hostname
            or dest.username is not None
            or dest.port not in (None, 443)
        ):
            raise OSError("Unsupported stream")
        with closing(HTTPSConnection(dest.hostname, timeout=timeout)) as client:
            client._create_connection = public_connect
            client.connect()
            stopped.stream = client.sock
            try:
                path = dest.path or "/"
                if dest.query:
                    path += "?" + dest.query
                client.request(
                    "GET",
                    path,
                    headers={"User-Agent": "ZmalaRadio/1.0", "Icy-MetaData": "1"},
                )
                with client.getresponse() as response:
                    if response.status in (301, 302, 303, 307, 308):
                        url = urljoin(url, response.getheader("Location", ""))
                        continue
                    if response.status != 200:
                        raise OSError("Stream unavailable")
                    yield response
                    return
            finally:
                stopped.stream = None
    raise OSError("Too many redirects")


class HdmiOutput:
    def __init__(self, **options):
        from zmala_terminal.linux.tv_media import open_audio

        self.process = open_audio()

    def __enter__(self):
        return self

    def write(self, block):
        self.process.stdin.write((block.clip(-1, 1) * 32767).astype("<i2").tobytes())

    def __exit__(self, *args):
        from zmala_terminal.linux.tv_media import finish_audio

        finish_audio(self.process, True)


class RadioStream:
    """Strip optional Icecast track metadata at the advertised byte interval."""

    def __init__(self, response, changed, stopped):
        self.source = response
        self.interval = int(response.headers.get("icy-metaint", 0))
        if self.interval < 0:
            raise ValueError("Invalid metadata interval")
        self.remaining = self.interval
        self.changed = changed
        self.stopped = stopped

    def read(self, size):
        if self.stopped.is_set():
            return b""
        if self.interval and not self.remaining:
            length = self.source.read(1)
            if not length:
                return b""
            data = self.source.read(length[0] * 16)
            match = re.search(rb"StreamTitle='(.*?)';", data)
            if match:
                title = match[1].decode("utf8", errors="replace")
                self.changed(" ".join(title.split())[:140])
            self.remaining = self.interval
        block = self.source.read1(min(size, self.remaining or 8192, 8192))
        if self.interval:
            self.remaining -= len(block)
        return block


def samples(station, stopped, changed):
    import av

    with open_stream(station.url, stopped) as response:
        stream = RadioStream(response, changed, stopped)
        options = {"analyzeduration": "100000", "probesize": "16384"}
        with av.open(stream, format=station.codec.lower(), options=options) as src:
            resample = av.AudioResampler(format="flt", layout="stereo", rate=48000)
            for frame in src.decode(audio=0):
                if stopped.is_set():
                    return
                for part in resample.resample(frame):
                    yield part.to_ndarray().reshape(-1, 2)


# @llr LLR-TERM-CONFIG-019
class Player:
    def __init__(self, output=HdmiOutput):
        self.output = output
        self.cancel = PlaybackStop()
        self.volume = 25
        self.overlay = False
        self.status = ""
        self.title = ""
        self.lock = threading.Lock()
        self.audio_lock = threading.Lock()

    def set_volume(self, percent, visible=True):
        self.volume = max(0, min(100, percent))
        self.overlay = visible

    def stop(self):
        with self.lock:
            self.cancel.set()
            self.status = self.title = ""
            self.overlay = False

    def play(self, station):
        with self.lock:
            self.cancel.set()
            self.cancel = PlaybackStop()
            self.status = "Connexion…"
            self.title = ""
        threading.Thread(
            target=self._play, args=(station, self.cancel), daemon=True
        ).start()

    def _play(self, station, cancel):
        def update(**fields):
            with self.lock:
                if not cancel.is_set():
                    for name, value in fields.items():
                        setattr(self, name, value)

        for attempt in range(2):
            if cancel.is_set():
                return
            try:
                with closing(
                    samples(station, cancel, lambda t: update(title=t))
                ) as data:
                    first = next(data)
                    with self.audio_lock:
                        if cancel.is_set():
                            return
                        with self.output(
                            samplerate=48000, channels=2, dtype="float32", latency="low"
                        ) as audio:
                            audio.write(first * (self.volume / 100))
                            update(status="En direct")
                            for block in data:
                                if cancel.is_set():
                                    return
                                audio.write(block * (self.volume / 100))
            except ImportError:
                update(status="Décodeur radio indisponible")
                return
            except RuntimeError:
                update(status="Sortie audio indisponible")
                return
            except (HTTPException, OSError, ValueError, StopIteration, EOFError):
                pass
            if cancel.is_set():
                return
            if not attempt:
                update(status="Reconnexion…", title="")
                cancel.wait(1)
        update(status="Station indisponible", title="")
