"""Optional disposable workspace, assembled with the same public operations."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from .workspace import Workspace


class Sample:
    def __init__(self):
        self.tmp = TemporaryDirectory(prefix="business-harness-example-")
        self.workspace = Workspace(Path(self.tmp.name))
        inbox = self.workspace.inbox
        cases = Path(__file__).resolve().parents[1] / "cases"
        for folder in ("01", "02", "03", "04"):
            shutil.copytree(cases / "p7" / folder, inbox / folder)
        for name in ("measurements.csv", "rule.md"):
            shutil.copyfile(cases / "diameter" / name, inbox / name)

        def create(title, path):
            if path.is_relative_to(inbox):
                return self.workspace.create({"title": title, "source": path.relative_to(inbox).as_posix()})
            text = path.read_text(encoding="utf8").split("\n", 1)[-1].strip()
            return self.workspace.create({"title": title, "request": text})

        create("受信端子の負荷容量", inbox / "04/request.md")
        path = create("読出し経路の抵抗配分", inbox / "01/request.md")
        self.workspace.guide(dict(id=path, rev=1, through="all"))
        diameter = create("Via 完成径の規格確認", cases / "diameter/request.md")
        self.workspace.guide(dict(id=diameter, rev=1, through="all"))

    def close(self):
        self.tmp.cleanup()
