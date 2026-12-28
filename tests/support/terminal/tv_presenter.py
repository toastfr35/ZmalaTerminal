"""Optional Windows Presenter+ buttons for the focused TV preview."""
from zmala_terminal.linux.presenter_input import button_report, pointer_report


def open_presenter():
    try:
        import hid
    except ImportError:
        return None
    for info in hid.enumerate(0x045E, 0x0851):
        if (info['usage_page'], info['usage']) == (0xFF00, 0xFF37):
            device = hid.device()
            try:
                device.open_path(info['path'])
                device.set_nonblocking(1)
                return device
            except OSError:
                device.close()
    return None


def presenter_key(packet):
    event = button_report(packet) or pointer_report(packet)
    if not event:
        return None
    button, down = event
    key = {'green': 'Return', 'red': 'Escape', 'held': 'space'}.get(button)
    if key:
        return f"<Key{'Press' if down else 'Release'}-{key}>"
    return None


class PresenterButtons:
    def __init__(self, root):
        self.root = root
        self.device = None
        self.poll()

    def poll(self):
        if self.device is None:
            self.device = open_presenter()
        if self.device is not None:
            try:
                for _ in range(16):
                    packet = self.device.read(8)
                    if not packet:
                        break
                    event = presenter_key(bytes(packet))
                    if event and self.root.focus_displayof() is not None:
                        self.root.event_generate(event)
            except OSError:
                self.close()
        self.root.after(25 if self.device else 3000, self.poll)

    def close(self):
        if self.device is not None:
            self.device.close()
            self.device = None
