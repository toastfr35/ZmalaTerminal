"""Private files shared between consecutive sessions of one terminal enrollment."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def enrollment(config):
    """A reset may keep the hardware serial while replacing the server or device token."""
    identity = [config.bootstrap.get(key) for key in ("server_url", "device_id", "device_token")]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def store_private(config, path, value):
    """Serialize with factory reset and never leave a partial memory or usage file behind."""
    with config.lock:
        if config.cancelled:
            return
        if value is None:
            path.unlink(missing_ok=True)
            return
        out = NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8")
        temporary = Path(out.name)
        try:
            with out:
                json.dump({**value, "enrollment": enrollment(config)}, out)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
