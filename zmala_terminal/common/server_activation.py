"""Local physical activation on a combined appliance."""
import json
import subprocess
from pathlib import Path

from zmala_terminal.common.provisioning import validate_bootstrap

ACTIVATION_QR = 'ZMALA:ACTIVATE-SERVER:1'
HELPER = Path('/usr/local/libexec/zmala-activate-server')
STOP_HELPER = Path('/usr/local/libexec/zmala-stop-server')
ACTIVE = Path('/etc/zmalacall/operator/terminal/server-active')


# @llr LLR-TERM-CONFIG-025
def stop_local_server(*, reset=False):
    if reset or STOP_HELPER.is_file():
        action = 'reset' if reset else 'deactivate'
        subprocess.run(['sudo', '-n', str(STOP_HELPER), action], timeout=45, check=True)


def activation_available(value):
    return value == ACTIVATION_QR and HELPER.is_file()


# @llr LLR-TERM-CONFIG-025
def activate_server():
    reply = subprocess.run(['sudo', '-n', str(HELPER)], capture_output=True, timeout=30, check=True)
    return validate_bootstrap(json.loads(reply.stdout))
