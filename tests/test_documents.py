"""Uploads and the evidence engine must interpret the same original bytes."""
from base64 import b64encode
import csv
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from desk.workspace import Workspace
from workloop import sources

try:
    import openpyxl
    import pptx
    import yaml
except ImportError:
    formats = False
else:
    formats = True

CASES = Path(__file__).resolve().parents[1] / "cases" / "diameter"


def upload(name, raw, **extra):
    return dict(name=name, data=b64encode(raw).decode(), **extra)


def measurements():
    with (CASES / "measurements.csv").open(encoding="utf8", newline="") as file:
        return list(csv.reader(file))


def workbook():
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "検査"
    for cells in measurements():
        sheet.append(cells)
    sheet["K3"] = 0.18
    book.create_sheet("備考").append(["組立完了"])
    book.create_sheet("非公開").sheet_state = "hidden"
    book["非公開"].append(["対象外の記録"])
    data = BytesIO()
    book.save(data)
    return data.getvalue()


def slides():
    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "完成径規定 第7版 H6 行"
    slide.placeholders[1].text = (CASES / "rule.md").read_text(encoding="utf8").splitlines()[-1]
    slide.notes_slide.notes_text_frame.text = "ノートの記録"
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    table = slide.shapes.add_table(1, 2, 0, 0, 3000000, 500000).table
    table.cell(0, 0).text = "付録"
    table.cell(0, 1).text = "試験概要"
    data = BytesIO()
    deck.save(data)
    return data.getvalue()


@unittest.skipUnless(formats, "install requirements.txt for Office and YAML tests")
class Documents(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Workspace(Path(tmp.name))
        self.inbox = self.ws.inbox

    def test_excel_and_slides_to_verified_report(self):
        book, deck = workbook(), slides()
        req = (CASES / "request.md").read_text(encoding="utf8")
        wid = self.ws.create(dict(request=req, files=[upload("測定.XLSX", book), upload("規定.pptx", deck)]))
        self.assertEqual(book, (self.inbox / "測定.XLSX").read_bytes())
        self.ws.guide(dict(id=wid, rev=1, through="all"))
        case = self.ws.read(wid)["selected"]
        self.assertEqual("REVIEW", case["state"])
        self.assertIn("不足", case["report"])
        self.assertIn("H02", case["report"])
        self.assertIn("規定.pptx", case["report"])
        for name, sha in sources.inventory(self.inbox).items():
            items = list(sources.extract(self.inbox, name, sha))
            cited = next(i for i in items if i["row"] in ("H02", "スライド 1"))
            preview = self.ws.preview(dict(name=name, sha=sha, line=cited["line"]))
            if "rows" in preview:
                values = preview["rows"][preview["highlight"]]
                self.assertEqual("検査 / 3行", values[0])
                self.assertIn("H02", values)
            else:
                self.assertIn("スライド 1", preview["highlight"])
        text = self.ws.import_request(upload("測定.xlsx", book))
        self.assertIn("検査 / 3行", text)
        self.assertIn("備考 / 1行", text)
        self.assertNotIn("対象外の記録", text)
        text = self.ws.import_request(upload("規定.pptx", deck))
        self.assertIn("スライド 2", text)
        self.assertIn("試験概要", text)
        self.assertNotIn("ノートの記録", text)
        self.ws.add(dict(id=wid, rev=case["rev"], files=[
            upload("規定.pptx", blank_rule(), replaces=case["surveyed"]["規定.pptx"])]))
        self.assertIsNone(self.ws.read(wid)["selected"]["report"])

    def test_yaml_mapping_list_and_request(self):
        columns, *values = measurements()
        raw = yaml.safe_dump({"計測": [dict(zip(columns, row)) for row in values]},
                             allow_unicode=True, sort_keys=False).encode()
        files = [upload("計測.yml", raw), upload("依頼.yaml", "目標: 確認\n".encode())]
        wid = self.ws.create(dict(source="依頼.yaml", files=files))
        self.assertEqual("目標: 確認", self.ws.read(wid)["selected"]["goal"])
        sha = sources.inventory(self.inbox)["計測.yml"]
        rows = list(sources.extract(self.inbox, "計測.yml", sha))
        self.assertEqual("0.18", rows[1]["columns"]["値"])
        self.assertEqual("H02", rows[1]["row"])
        self.assertIn("径評価", self.ws.preview(dict(name="計測.yml", sha=sha, line=rows[1]["line"]))["highlight"])
        (self.inbox / "~$測定.xlsx").write_bytes(b"Office temporary file")
        self.assertNotIn("~$測定.xlsx", sources.inventory(self.inbox))

    def test_yaml_rows_can_replace_the_csv_measurements(self):
        columns, *values = measurements()
        raw = yaml.safe_dump([dict(zip(columns, row)) for row in values], allow_unicode=True).encode()
        wid = self.ws.create(dict(request=(CASES / "request.md").read_text(encoding="utf8"),
                                  files=[upload("測定.yaml", raw), upload("規定.md", (CASES / "rule.md").read_bytes())]))
        self.ws.guide(dict(id=wid, rev=1, through="all"))
        item = self.ws.read(wid)["selected"]
        self.assertEqual("REVIEW", item["state"])
        self.assertIn("不足", item["report"])
        self.assertIn("測定.yaml", item["report"])

    def test_invalid_files_do_not_publish_a_partial_batch(self):
        for name, data in (("a.yaml", b"key: ["), ("b.yml", b"k: 1\nk: 2"),
                           ("c.yaml", b"v: &v [*v]"), ("d.yaml", b"!unknown value"),
                           ("e.xlsx", b"invalid"), ("f.pptx", b"invalid"),
                           ("g.xls", b"invalid"), ("h.ppt", b"invalid")):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.ws.create(dict(request="test", files=[upload("ok.md", b"test"), upload(name, data)]))
            self.assertFalse(sources.inventory(self.inbox))


def blank_rule():
    deck = pptx.Presentation()
    deck.slides.add_slide(deck.slide_layouts[1]).shapes.title.text = "改訂中"
    data = BytesIO()
    deck.save(data)
    return data.getvalue()
