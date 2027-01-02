"""Local assistant selection stays separate from SIP identities and permissions."""

from zmala_terminal.common.model import State


class AssistantContact:
    def __init__(self, app):
        self.app = app
        self.card = {'id': 'local:astrid', 'name': 'Astrid', 'photo': 'kei-frames/0-0.png'}
        self.selected = True
        self.follow_default = True
        self._account = None

    def available(self):
        app = self.app
        tv = app.television
        return (
            app.model.state == State.HOME
            and not app.settings_open
            and not app.setup_stage
            and (not tv or not tv.tv.enabled or tv.page == 'family')
        )

    def navigate(self, target):
        self.follow_default = False
        self.selected = target is self.card

    def sync_calls(self):
        """A live poll can supply callbacks after opening a cached directory."""
        app = self.app
        model = app.model
        if not self.available():
            if model.state not in (State.CONFIRMING, State.CONFIRM_CALLBACK):
                self.follow_default = True
            return
        identity = (model.config or {}).get('sip', {})
        account = identity.get('username'), identity.get('domain')
        if self._account != account:
            self._account = account
            self.follow_default = True
        if app.callback_alert and model.contacts:
            # The existing availability alert has already set the directory index.
            self.navigate(model.selected)
        elif self.follow_default:
            requester = next(
                (i for i, person in enumerate(model.contacts) if model.incoming_callback(person)), None
            )
            self.selected = requester is None
            if requester is not None:
                model.index = requester
            app.carousel_motion = None
        else:
            if not model.contacts and not (app.television and app.television.tv_selected):
                self.selected = True
            return
        if app.television:
            app.television.tv_selected = False
