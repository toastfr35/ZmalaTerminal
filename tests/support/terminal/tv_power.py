"""Optional TV-only CEC transport for the interactive fixture."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from contextlib import contextmanager


class HdmiPower:
    def __init__(self, transport):
        self.transport = transport
        self.cancel = Event()

    def standby(self) -> None:
        if not self.transport.probe(self.cancel):
            raise RuntimeError('Aucun téléviseur HDMI-CEC disponible')
        self.transport.prepare(self.cancel)
        self.transport.run(self.cancel, '--to', '0', '--standby')

    def wake(self) -> None:
        self.transport.prepare(self.cancel)
        self.transport.run(self.cancel, '--to', '0', '--image-view-on')
        self.transport.run(self.cancel, '--active-source', 'phys-addr='+self.transport.address)


@contextmanager
def hdmi_commands():
    from zmala_terminal.linux.tv_check import CheckTransport
    from zmala_terminal.linux.tv_control import TVControl

    tv = TVControl()
    try:
        power = HdmiPower(CheckTransport(tv))
        with ThreadPoolExecutor(max_workers=1) as worker:
            yield lambda action: worker.submit({'standby': power.standby, 'wake': power.wake}[action])
    finally:
        tv.close()
