"""Track hosted searches and the sources actually cited in a Live delegation."""

from collections import deque
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Source:
    domain: str
    url: str


@dataclass(frozen=True)
class ResearchView:
    searching: bool = False
    sources: tuple[Source, ...] = ()
    note: str = ''


def citation(annotation: dict) -> Source | None:
    if annotation.get('type') != 'url_citation':
        return None
    url = annotation.get('url')
    if (
        not isinstance(url, str)
        or len(url) > 4096
        or any(c.isspace() or ord(c) < 32 or c == '\\' for c in url)
    ):
        return None
    try:
        parsed = urlsplit(url)
        # Validate the port too, even though only the host is drawn.
        if parsed.port == 0:
            return None
        domain = parsed.hostname
        if parsed.scheme not in ('https', 'http') or not domain or parsed.username is not None:
            return None
        domain = domain.encode('idna').decode('ascii').removeprefix('www.')
    except (ValueError, UnicodeError):
        return None
    if '.' not in domain or not all(c.isalnum() or c in '.-' for c in domain):
        return None
    return Source(domain, url)


class Research:
    """Late results from interrupted requests must never attach to a new answer."""

    def __init__(self):
        self._retired = deque(maxlen=32)
        self.delegation = None
        self.reset()

    def reset(self, delegation: str | None = None) -> None:
        if self.delegation and self.delegation != delegation:
            self._retired.append(self.delegation)
        self.delegation = delegation
        self.busy = delegation is not None
        self.searched = False
        self.failed = False
        self._tool_failed = False
        self.sources = ()

    @property
    def searching(self):
        return self.busy and self.searched

    @property
    def note(self):
        if self.failed:
            return 'Recherche impossible · réessayez'
        if self.searched and not self.busy and not self.sources:
            return 'Recherche web · aucun lien fourni'
        return ''

    def snapshot(self) -> ResearchView:
        return ResearchView(self.searching, self.sources, self.note)

    def begin(self, delegation: str) -> None:
        if delegation not in self._retired:
            self.reset(delegation)

    def add(self, annotation: dict) -> None:
        link = citation(annotation)
        if link and link not in self.sources:
            self.sources += (link,)

    def handle(self, envelope: dict) -> None:
        kind = envelope['type']
        if kind == 'session.delegation.created':
            self.begin(envelope['delegation']['id'])
        elif kind == 'session.delegation.cancelled':
            cancelled = envelope.get('delegation_id') or envelope.get('delegation', {}).get('id')
            if cancelled and cancelled == self.delegation:
                self.reset()
        elif kind == 'response.event':
            self._response(envelope)

    def _response(self, envelope: dict) -> None:
        delegation = envelope.get('delegation_id', '')
        event = envelope['event']
        kind = event['type']
        if kind == 'response.created':
            self.begin(delegation)
            return
        if not self.busy or delegation != self.delegation:
            return

        item = event.get('item', {})
        if kind.startswith('response.web_search_call.') or item.get('type') == 'web_search_call':
            self.searched = True
            if kind.endswith('.failed') or item.get('status') == 'failed':
                self._tool_failed = True
        elif kind == 'response.output_text.annotation.added':
            self.add(event['annotation'])
        elif kind == 'response.output_item.done' and item.get('type') == 'message':
            for part in item.get('content', []):
                for annotation in part.get('annotations', []):
                    self.add(annotation)
        elif kind in (
            'response.failed',
            'response.incomplete',
            'response.cancelled',
            'response.completed',
        ):
            self.busy = False
            if kind == 'response.completed' and self._tool_failed and not self.sources:
                self.failed = True
            elif kind != 'response.completed':
                self.failed = self.searched and kind != 'response.cancelled'
                self.searched = False
                self.sources = ()
