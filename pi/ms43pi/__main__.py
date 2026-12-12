"""The logger supervisor starts before Bluetooth and survives a missing controller."""
import json
import logging
import os
from pathlib import Path
import threading
import time

from .engine import Engine
from .server import Server
from .storage import Library


def main():
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO)
    base = Path("/var/lib/ms43")
    library = Library(base)
    # This dedicated directory contains only interrupted, unpublished transfers.
    for file in library.spool.glob(".upload-*"):
        file.unlink(missing_ok=True)
    engine = Engine(library, "/run/ms43")
    threading.Thread(target=engine.serve, name="engine", daemon=True).start()
    auth = json.loads(Path("/run/ms43-card/pairing.json").read_text())
    server = Server(engine, bytes.fromhex(auth["code"]))
    while True:
        try:
            from .bluetooth import Radio
            Radio(server, auth["name"]).run()
        except Exception as exc:
            logging.warning("Retrying Bluetooth: %s", type(exc).__name__)
            time.sleep(8)


if __name__ == "__main__":
    main()
