"""In-memory listings for a fixed preview evening."""
from dataclasses import dataclass
from datetime import datetime, timedelta

NOW = datetime.now().replace(hour=19, minute=0, second=0, microsecond=0)
CHANNELS = (
    ('Lakeside', 'The Lake District', 'Evening news'),
    ('Coast TV', 'Sunset coast', 'The quiz'),
    ('North Star', 'Northern lights', 'Wild Britain'),
    ('Garden TV', 'Green spaces', 'Garden rescue'),
    ('City One', 'London life', 'Food market'),
    ('Voyage', 'Island hopping', 'Across Spain'),
    ('The Arts', 'Jazz night', 'The gallery'),
    ('Heritage', 'Old railways', 'Castle secrets'),
    ('Atlas', 'Mountain trails', 'The blue planet'),
)
LATER = ('Open road', 'Waterways', 'Summer skies', 'Book club', 'Chamber music',
         'Night trains', 'New horizons', 'The lighthouse', 'Late edition')


@dataclass(frozen=True)
class Programme:
    channel: int
    start: datetime
    title: str

    @property
    def station(self) -> str:
        return CHANNELS[self.channel][0]

    @property
    def future(self) -> bool:
        return self.start > NOW


def schedule(channel: int) -> tuple[Programme, ...]:
    titles = (*CHANNELS[channel][1:], *(LATER[(channel+i) % len(LATER)] for i in range(6)))
    return tuple(Programme(channel, NOW + timedelta(minutes=30*i), title)
                 for i, title in enumerate(titles))


def library() -> list[Programme]:
    return [schedule(2)[2], Programme(5, NOW-timedelta(hours=2), 'River journey'),
            Programme(0, NOW-timedelta(days=1), 'The highlands'),
            Programme(1, NOW-timedelta(days=2), 'Secret beaches')]
