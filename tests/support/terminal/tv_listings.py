"""French TNT sample listings anchored to the start of the preview."""
from dataclasses import dataclass
from functools import lru_cache
from math import ceil
from datetime import datetime, timedelta

START = datetime.now()
NOW = START.replace(minute=30 if START.minute >= 30 else 0, second=0, microsecond=0)
CHANNELS = (
    ('TF1', 'Le défi du soir', 'Le journal'),
    ('France 2', 'À vous de jouer', 'La météo'),
    ('France 3', 'Nos régions', 'Ici Bretagne'),
    ('France 4', 'Le petit cirque', 'En scène'),
    ('France 5', 'Terres de France', 'Le grand débat'),
    ('M6', 'À table !', 'Les chefs'),
    ('ARTE', 'Les Alpes', 'Sur le Rhin'),
    ('LCP', 'En séance', 'Paroles de ville'),
    ('W9', 'Le hit du jour', 'Jeu de piste'),
    ('TMC', 'En coulisses', 'Le plateau'),
    ('TFX', 'Entre amis', 'Un air de fête'),
    ('Gulli', 'Les explorateurs', 'Le club'),
    ('BFMTV', 'Le direct', 'Éco du soir'),
    ('CNEWS', 'Le point info', 'Face à face'),
    ('LCI', 'Grand format', 'Le monde'),
    ('franceinfo', 'Le fil info', 'Le décryptage'),
    ('CStar', 'Le concert', 'Les clips'),
    ('T18', 'Portraits', 'Nos histoires'),
    ('NOVO19', 'Près de chez vous', 'En balade'),
    ('TF1 Séries Films', 'Les voisins', 'Une enquête'),
    ('L’Équipe', 'Le match', 'Les résultats'),
)
LOGOS = ('tf1 france-2 france-3 france-4 france-5 m6 arte lcp w9 tmc tfx gulli bfm-tv '
         'c-news lci franceinfo c-star t18 novo19 tf1-series-films lequipe').split()
LATER = ('Grand large', 'Au fil de l’eau', 'Ciel d’été', 'Bouquinistes', 'En musique',
         'Train de nuit', 'Horizons', 'Le phare', 'Dernière édition')
FULL_DAYS = 'lundi mardi mercredi jeudi vendredi samedi dimanche'.split()
FULL_MONTHS = 'janvier février mars avril mai juin juillet août septembre octobre novembre décembre'.split()
DAYS = ('lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.', 'dim.')
MONTHS = 'janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.'.split()


def french_day(moment: datetime) -> str:
    return f'{DAYS[moment.weekday()]} {moment.day} {MONTHS[moment.month-1]}'


def header_date(moment: datetime) -> str:
    return f'{FULL_DAYS[moment.weekday()]} {moment.day} {FULL_MONTHS[moment.month-1]}   {moment:%H:%M}'


def french_date(moment: datetime) -> str:
    return f'{french_day(moment)}   {moment:%H:%M}'



@dataclass(frozen=True)
class Programme:
    channel: int
    start: datetime
    title: str
    minutes: int = 30

    @property
    def end(self) -> datetime:
        return self.start + timedelta(minutes=self.minutes)

    @property
    def station(self) -> str:
        return CHANNELS[self.channel][0]

    def on_air(self, moment: datetime) -> bool:
        return self.start <= moment < self.end

    def duration_label(self, moment: datetime) -> str:
        if self.on_air(moment):
            remaining = ceil((self.end-moment).total_seconds()/60)
            return f'Reste {remaining} min'
        return f'{self.minutes} min'


DURATIONS = (30, 30, 60, 90, 30)
CYCLE = timedelta(minutes=sum(DURATIONS))


def schedule(channel: int, moment: datetime = START) -> tuple[Programme, ...]:
    cycle, elapsed = divmod(moment-NOW, CYCLE)
    offset = cycle*len(DURATIONS)
    for minutes in DURATIONS:
        if elapsed < timedelta(minutes=minutes):
            break
        elapsed -= timedelta(minutes=minutes)
        offset += 1
    return week(channel, moment-elapsed, offset)


@lru_cache(maxsize=2*len(CHANNELS))
def week(channel: int, start: datetime, offset: int) -> tuple[Programme, ...]:
    shows = []
    stop = start + timedelta(days=7)
    titles = (*CHANNELS[channel][1:], *LATER[channel % len(LATER):], *LATER[:channel % len(LATER)])
    while start < stop:
        i = offset + len(shows)
        show = Programme(channel, start, titles[i % len(titles)], DURATIONS[i % len(DURATIONS)])
        shows.append(show)
        start = show.end
    return tuple(shows)


def library() -> list[Programme]:
    return [schedule(2)[2], schedule(1)[0], Programme(5, NOW-timedelta(hours=2), 'Au fil du Rhône, de la source à la mer'),
            Programme(0, NOW-timedelta(days=1), 'Les sommets'),
            Programme(1, NOW-timedelta(days=2), 'Plages secrètes')]
