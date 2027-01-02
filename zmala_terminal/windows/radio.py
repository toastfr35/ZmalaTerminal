"""French starter stations for the offline configuration preview."""

from zmala_terminal.common.radio import Station

FR = "https://icecast.radiofrance.fr/"
STATIONS = (
    Station("franceinter", "France Inter", "Généraliste", FR + "franceinter-midfi.mp3"),
    Station("franceinfo", "franceinfo", "Actualités", FR + "franceinfo-midfi.mp3"),
    Station(
        "franceculture",
        "France Culture",
        "Culture et société",
        FR + "franceculture-midfi.mp3",
    ),
    Station(
        "francemusique",
        "France Musique",
        "Classique et jazz",
        FR + "francemusique-midfi.mp3",
    ),
    Station("fip", "FIP", "Musiques du monde", FR + "fip-midfi.mp3"),
    Station(
        "europe",
        "Europe 1",
        "Actualités et débats",
        "https://europe1.lmn.fm/europe1.mp3",
    ),
)
