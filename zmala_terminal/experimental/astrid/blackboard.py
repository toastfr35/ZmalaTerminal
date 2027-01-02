"""One conversation's blackboard. Only the UI renders the immutable snapshots."""

from dataclasses import dataclass, replace
import json
from threading import Lock

LAYOUTS = ('liste', 'etapes', 'chronologie', 'meteo')
ACTIONS = ('ecrire', 'suivante', 'precedente', 'page', 'masquer', 'revoir', 'effacer')
MAX_PAGES = 8
MAX_ROWS = 5


def fields(properties: dict) -> dict:
    return {
        'type': 'object',
        'properties': properties,
        'required': list(properties),
        'additionalProperties': False,
    }


PAGE = fields(
    {
        'format': {'type': 'string', 'enum': list(LAYOUTS)},
        'rubrique': {'type': 'string', 'description': 'Nom court de page, ex. Ingrédients.'},
        'lignes': {
            'type': 'array',
            'items': {'type': 'string'},
            'description': '1 à 5 lignes courtes. Liste : texte ou valeur|texte. Chronologie : date|fait. Météo : jour|temps|max|min.',
        },
    }
)
TOOL = {
    'type': 'function',
    'name': 'tableau',
    'description': 'Écrire et feuilleter le tableau illustré visible pendant cette conversation.',
    'parameters': fields(
        {
            'action': {'type': 'string', 'enum': list(ACTIONS)},
            'titre': {'type': 'string', 'description': 'Titre commun court, sinon vide.'},
            'precision': {'type': 'string', 'description': 'Sous-titre court, sinon vide.'},
            'pages': {
                'type': 'array',
                'items': PAGE,
                'description': 'Pour écrire uniquement, sinon [].',
            },
            'numero': {'type': 'integer', 'description': 'Page demandée à partir de 1, sinon 1.'},
        }
    ),
}


def configure_board(event: dict, *, language="fr") -> None:
    session = event['session']
    backend = session['delegation']['responses']
    backend['tools'].append(TOOL)
    backend['parallel_tool_calls'] = False
    if language == "en":
        session["instructions"] += (
            " Delegate requests to show, write, clear or navigate the blackboard, lists, "
            "recipes, step-by-step instructions and their follow-ups. Wait for confirmation "
            "before announcing any display change. Explain the useful parts in English."
        )
        backend["instructions"] += (
            " Use tableau on visual requests and where helpful for lists, recipes, timelines, "
            "comparisons, calculations, steps or forecasts. Avoid it for small talk, TV commands, "
            "private notes, secrets or speech-only requests. Check changing facts online first, "
            "keeping citations in the answer. Call ecrire once with all pages in English, no "
            "Markdown or links. Title at most 38 characters, detail 48, section 24. Up to 8 pages "
            "of 5 lines of at most 55 characters, or 3 lines for chronologie (date|event) and "
            "meteo (Monday|Rain|9°|4°). Separate ingredients (250 g|flour), method and cooking. "
            "Rewrite the whole board to correct it. Use suivante, precedente, page, revoir, "
            "masquer and effacer for next, previous, page, redisplay, hide and erase. Left and "
            "right change page, green hides it. Confirm changes only on success. Summarise aloud."
        )
        return
    session['instructions'] += (
        ' Tu disposes aussi d’un tableau noir à côté de toi. Délègue au modèle de raisonnement '
        'les demandes visuelles (« montre-moi », « écris », « efface le tableau », « page suivante », '
        '« remontre-moi »), les listes, recettes, explications par étapes et leurs suites. '
        'Attends sa confirmation avant de dire que le tableau est affiché. Explique oralement le contenu utile.'
    )
    backend['instructions'] += (
        ' Utilise tableau spontanément si utile pour retenir une réponse, notamment une recette, liste, '
        'chronologie, comparaison, opération, explication par étapes ou météo vérifiée. Toujours sur demande '
        'visuelle. Pas pour le bavardage, les commandes TV, les secrets, les notes privées ou une demande orale seule. '
        'Pour une information changeante, vérifie sur le web avant d’écrire. Garde tes citations dans la réponse. '
        'Appelle ecrire une fois avec toutes les pages en français, sans Markdown ni liens. '
        'Titre ≤ 38 caractères, précision ≤ 48, rubrique ≤ 24. Maximum 8 pages de 5 lignes '
        'de 55 caractères, ou 3 lignes par chronologie ou météo (ex. Lundi|Pluie|9°|4°). '
        'Pour une recette, sépare ingrédients (ex. « 250 g|de farine »), préparation et cuisson. '
        'Pour corriger, réécris le tableau actualisé en entier. Utilise suivante, precedente, page ou revoir '
        'pour naviguer, masquer pour le cacher, effacer pour le vider. N’annonce pas un changement non confirmé. '
        'Les boutons gauche et droite changent de page, le vert masque le tableau. '
        'Réponds aussi à voix haute, sans lire chaque ligne ni citer les outils.'
    )


@dataclass(frozen=True)
class Page:
    layout: str
    section: str
    rows: tuple[str, ...]


@dataclass(frozen=True)
class Board:
    title: str = ''
    detail: str = ''
    pages: tuple[Page, ...] = ()
    index: int = 0
    visible: bool = False


def text(value: str, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError
    cleaned = ' '.join(value.split())
    if len(cleaned) > limit or any(not c.isprintable() for c in cleaned):
        raise ValueError
    return cleaned


def parse_pages(data: dict) -> Board:
    title = text(data['titre'], 48)
    pages = data['pages']
    if not title or not isinstance(pages, list) or not 1 <= len(pages) <= MAX_PAGES:
        raise ValueError
    result = []
    for page in pages:
        layout = page['format']
        rows = page['lignes']
        if layout not in LAYOUTS or not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
            raise ValueError
        lines = tuple(text(row, 75) for row in rows)
        if not all(lines):
            raise ValueError
        count = 3 if layout in ('chronologie', 'meteo') else MAX_ROWS
        for i in range(0, len(lines), count):
            result.append(Page(layout, text(page['rubrique'], 30), lines[i : i + count]))
    if len(result) > MAX_PAGES:
        raise ValueError
    return Board(title, text(data.get('precision', ''), 60), tuple(result), visible=True)


class Blackboard:
    def __init__(self):
        self.state = Board()
        self._lock = Lock()

    def dispatch(self, arguments: str) -> dict:
        try:
            if not isinstance(arguments, str) or len(arguments) > 16000:
                raise ValueError
            data = json.loads(arguments)
            action = data['action']
            if action not in ACTIONS:
                raise ValueError
            with self._lock:
                return self._apply(action, data)
        except (KeyError, ValueError, TypeError, RecursionError):
            return {'statut': 'Tableau inchangé. Réessayez avec des pages plus courtes et valides.'}

    def _apply(self, action: str, data: dict) -> dict:
        if action == 'effacer':
            self.state = Board()
            return {'statut': 'Tableau effacé'}
        board = parse_pages(data) if action == 'ecrire' else self.state
        if not board.pages:
            return {'statut': 'Tableau vide'}
        if action == 'masquer':
            self.state = replace(board, visible=False)
            return {'statut': 'Tableau masqué'}
        index = board.index + {'suivante': 1, 'precedente': -1}.get(action, 0)
        if action in ('page', 'ecrire'):
            number = data.get('numero', 1)
            if type(number) is not int:
                raise ValueError
            index = number - 1
        if not 0 <= index < len(board.pages):
            return {'statut': 'Page indisponible', 'total': len(board.pages)}
        self.state = replace(board, index=index, visible=True)
        return {
            'statut': 'Affiché',
            'page': index + 1,
            'total': len(board.pages),
            'rubrique': board.pages[index].section,
            'lignes': board.pages[index].rows,
        }

    def hide(self) -> None:
        with self._lock:
            if self.state.visible:
                self.state = replace(self.state, visible=False)

    def input(self, button: str) -> bool:
        action = {'green': 'masquer', 'left': 'precedente', 'right': 'suivante'}.get(button)
        with self._lock:
            if not action or not self.state.visible:
                return False
            self._apply(action, {})
            return True
