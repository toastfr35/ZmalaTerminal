"""Per-conversation counters and a bounded retry queue for the enrolled Pi."""

import json
import logging
import math
from pathlib import Path
import threading
import time
from uuid import uuid4
from urllib.error import HTTPError

from .storage import enrollment, store_private

_LOCK = threading.Lock()


class SessionUsage:
    def __init__(self):
        self.started = time.monotonic()
        self.stopped = None
        self.seconds = None
        self.partial = False
        self.responses = set()
        self.pending = set()
        self.searches = set()
        self.short = [0, 0, 0]
        self.long = [0, 0, 0]

    def observe(self, event):
        kind = event.get("type")
        if kind in ("session.usage.updated", "session.closed"):
            seconds = (event.get("usage") or {}).get("seconds")
            if type(seconds) in (int, float) and 0 <= seconds <= 86400:
                self.seconds = math.ceil(seconds)
            return
        if kind != "response.event":
            return
        nested = event.get("event") or {}
        response = nested.get("response") or {}
        identity = response.get("id")
        if nested.get("type") == "response.created" and identity:
            self.pending.add(identity)
        if nested.get("type") == "response.output_item.done":
            self.search(nested.get("item") or {})
        if nested.get("type") not in (
            "response.completed",
            "response.incomplete",
            "response.cancelled",
            "response.failed",
        ):
            return
        if not identity or identity in self.responses:
            return
        self.responses.add(identity)
        self.pending.discard(identity)
        for item in response.get("output") or []:
            self.search(item)
        usage = response.get("usage") or {}
        incoming = usage.get("input_tokens")
        outgoing = usage.get("output_tokens")
        cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
        if (
            not all(type(n) is int and n >= 0 for n in (incoming, cached, outgoing))
            or cached > incoming
        ):
            self.partial = True
            return
        counts = self.long if incoming > 272000 else self.short
        counts[0] += incoming - cached
        counts[1] += cached
        counts[2] += outgoing

    def search(self, item):
        if (
            item.get("type") == "web_search_call"
            and item.get("id")
            and item.get("status") == "completed"
        ):
            self.searches.add(item["id"])

    def receipt(self, final):
        if final:
            self.observe({"type": "session.closed", "usage": final})
        seconds = self.seconds
        confirmed = (
            final
            and type(final.get("seconds")) in (int, float)
            and 0 <= final["seconds"] <= 86400
        )
        if not confirmed:
            seconds = max(
                seconds or 0,
                math.ceil((self.stopped or time.monotonic()) - self.started),
            )
        return dict(
            version=1,
            id=str(uuid4()),
            ended=int(time.time()),
            seconds=seconds,
            short=self.short,
            long=self.long,
            searches=len(self.searches),
            partial=bool(self.partial or self.pending or not confirmed),
        )


def _save(config, path, items):
    store_private(config, path, {"pending": items} if items else None)


def submit(config, receipt=None):
    """Retry unacknowledged receipts on launch and after each call, off the Tk thread."""
    with _LOCK:
        if config.cancelled:
            return
        path = Path(config.cache).with_name("astrid-usage.json")
        items = []
        try:
            saved = json.loads(path.read_text(encoding="utf8"))
            if saved.get("enrollment") == enrollment(config):
                items = [
                    item
                    for item in saved["pending"][-128:]
                    if item["ended"] > time.time() - 31 * 86400
                ]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        if receipt:
            items = items[-127:] + [receipt]
            try:
                _save(config, path, items)
            except OSError:
                logging.warning("Could not persist pending Astrid usage")
        remaining = items.copy()
        for item in items:
            if config.cancelled:
                return
            try:
                response = config.request("/api/device/astrid/usage", item)
                if json.loads(response).get("accepted") is not True:
                    break
            except HTTPError as exc:
                if exc.code != 400:
                    break
            except (OSError, ValueError, AttributeError):
                break
            remaining.pop(0)
        if len(remaining) != len(items) or (not items and path.is_file()):
            try:
                _save(config, path, remaining)
            except OSError:
                logging.warning("Could not update pending Astrid usage")
        if remaining:
            logging.warning("Astrid usage pending delivery")
