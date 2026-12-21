"""Optional, offline Playwright test. Run with Python after installing Node and Playwright."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from desk.agent import LittleAgent
from desk.app import Desk
from desk.sample import Sample
from desk.server import LocalServer
from desk.workspace import Workspace


def main():
    with TemporaryDirectory(prefix="desk-ui-test-") as folder:
        app = Desk(Workspace(folder), LittleAgent(None), Sample)
        with LocalServer(app) as server:
            worker = Thread(target=server.serve_forever, args=(0.1,), daemon=True)
            worker.start()
            try:
                subprocess.run(["node", "checks/desk_browser.cjs"], cwd=ROOT, input=server.url,
                               text=True, timeout=120, check=True)
            finally:
                server.shutdown()
                worker.join()
                app.shutdown()


if __name__ == "__main__":
    main()
