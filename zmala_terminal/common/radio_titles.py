"""Read a short, on-demand radio snapshot without opening an audio device."""

import asyncio
import json
import time
from http.client import HTTPException

from .radio import PlaybackStop, RadioStream, open_stream

RADIO_FRANCE = {
    "franceinter": 1,
    "franceinfo": 2,
    "francemusique": 4,
    "franceculture": 5,
    "fip": 7,
}
UNKNOWN = "Programme non communiqué"


def current_title(schedule, now):
    steps = schedule.get("steps", {})
    current = [
        s for s in steps.values() if s["start"] <= now < s["end"] and s.get("title")
    ]
    current.sort(key=lambda s: s.get("embedType") == "song", reverse=True)
    for step in current:
        title = step["title"]
        if step.get("authors"):
            artist = str(step["authors"]).split(" & ")[0]
            title = artist[:48] + " – " + title
        return " ".join(title.split())[:140]
    return UNKNOWN


def lookup(station):
    try:
        number = RADIO_FRANCE.get(station.key)
        stop = PlaybackStop()
        if number:
            url = f"https://api.radiofrance.fr/livemeta/pull/{number}"
            with open_stream(url, stop, timeout=2) as response:
                return current_title(json.loads(response.read(128 * 1024)), time.time())
        with open_stream(station.url, stop, timeout=2) as response:
            titles = []
            reader = RadioStream(response, titles.append, stop)
            if not 0 < reader.interval <= 65536:
                return UNKNOWN
            # Only the first ICY block. Never wait for a song change.
            while reader.remaining:
                if not reader.read(8192):
                    return UNKNOWN
            reader.read(1)
            title = next(iter(titles), "")
            if title and title.casefold() not in (
                station.name.casefold(),
                "europe 1 - la radio libre",
            ):
                return title
    except (HTTPException, OSError, ValueError, KeyError, AttributeError, TypeError):
        pass
    return UNKNOWN


# @llr LLR-TERM-CONFIG-019
async def now_playing(stations):
    results = {}
    limit = asyncio.Semaphore(5)

    async def read(station):
        async with limit:
            results[station.key] = await asyncio.to_thread(lookup, station)

    try:
        async with asyncio.timeout(4):
            await asyncio.gather(*(read(station) for station in stations))
    except TimeoutError:
        pass
    return results
