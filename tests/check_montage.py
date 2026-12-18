"""Essai Chrome facultatif, lancé depuis la racine avec python -m tests.check_montage."""
from pathlib import Path
import subprocess
import tempfile
import threading

from werkzeug.serving import make_server
from web import server, studio
from videoauto import render, history


def main():
    with tempfile.TemporaryDirectory() as tmp:
        studio.BASE = Path(tmp) / "studio"
        server.UPLOADS = tmp
        server.OUTPUT_DIR = render.OUTPUT_DIR = history.OUTPUT_DIR = tmp
        render.STUDIO_DIR = str(studio.BASE)
        with make_server("127.0.0.1", 0, server.app, threaded=True) as http:
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                subprocess.run(["node", "tests/montage.cjs", str(http.server_port)],
                               check=True, timeout=90)
            finally:
                http.shutdown()


if __name__ == "__main__":
    main()
