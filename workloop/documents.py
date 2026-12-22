"""Local read-only adapters. Only load optional parsers for requested formats."""
import io
from pathlib import Path
import re
from zipfile import ZipFile

from harness import Invalid, require

YAML = {".yaml", ".yml"}
EXCEL = {".xls", ".xlsx"}
SLIDES = {".ppt", ".pptx"}
EXTENSIONS = YAML | EXCEL | SLIDES | {".md", ".csv"}


def _entry(label, text, columns=None):
    cols = columns or {}
    doc, version = cols.get("資料"), cols.get("版")
    if not cols and (match := re.search(r"^([^\n]{1,240}?)第\s*(\d+)\s*版", text, re.M)):
        doc, version = match[1].strip("# "), match[2]
    row = cols.get("行ID") or label
    return dict(doc=doc or (None if cols else label), version=version, row=row,
                heading=label, columns=cols, text=text, preamble="")


def _yaml(text):
    import yaml

    # Inspect nodes without constructing Python objects or expanding aliases.
    class Loader(yaml.BaseLoader):
        depth = count = 0

        def compose_node(self, parent, index):
            self.count += 1
            self.depth += 1
            require(self.depth <= 48 and self.count <= 60000, "YAMLを分割してください。")
            require(not self.check_event(yaml.AliasEvent), "YAMLのエイリアスは実際の値に置き換えてください。")
            node = super().compose_node(parent, index)
            self.depth -= 1
            require(node.tag in {"tag:yaml.org,2002:" + kind for kind in ("str", "map", "seq")},
                    "YAMLの独自タグには対応していません。")
            return node

    def walk(node, label):
        require(len(label) <= 1024, "YAMLのキーが長すぎます。")
        line = node.start_mark.line + 1
        if isinstance(node, yaml.SequenceNode):
            for i, child in enumerate(node.value):
                yield from walk(child, f"{label}[{i}]")
        elif isinstance(node, yaml.MappingNode):
            keys, cols = set(), {}
            for key, value in node.value:
                require(isinstance(key, yaml.ScalarNode) and key.value.strip() and
                        key.value.strip() not in keys, "YAMLのキーが空、重複、または複合型です。")
                name = key.value.strip()
                keys.add(name)
                if isinstance(value, yaml.ScalarNode):
                    cols[name] = value.value.strip()
                else:
                    yield from walk(value, f"{label}.{name}")
            if cols:
                body = "\n".join(f"{k}: {v}" for k, v in cols.items())
                yield dict(_entry(label, body, cols), line=line)
        elif node.value.strip():
            yield dict(_entry(label, node.value), line=line)

    try:
        for n, node in enumerate(yaml.compose_all(text, Loader=Loader), 1):
            yield from walk(node, f"YAML {n}")
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f"（{mark.line+1}行目）" if mark else ""
        raise Invalid("YAMLの書式を確認してください" + where) from exc


def _sheets(raw, ext):
    data = io.BytesIO(raw)
    if ext == ".xlsx":
        import openpyxl

        book = openpyxl.load_workbook(data, read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in book.worksheets:
                if sheet.sheet_state != "visible":
                    continue
                sheet.reset_dimensions()
                yield sheet.title, sheet.iter_rows(values_only=True)
        finally:
            book.close()
    else:
        import xlrd

        with xlrd.open_workbook(file_contents=raw, on_demand=True, logfile=io.StringIO()) as book:
            for index in range(book.nsheets):
                sheet = book.sheet_by_index(index)
                if not sheet.visibility:
                    yield sheet.name, (
                        [xlrd.error_text_from_code.get(c.value, "#ERROR") if c.ctype == xlrd.XL_CELL_ERROR
                         else c.value for c in sheet.row(i)]
                        for i in range(sheet.nrows)
                    )
                book.unload_sheet(index)


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return " ".join(str(value).splitlines()).replace("\t", " ").strip()


def _excel(raw, ext):
    for title, rows in _sheets(raw, ext):
        keys = None
        for i, values in enumerate(rows, 1):
            require(i <= 50000 and len(values) <= 256, "Excelは各シート5万行・256列以内に分割してください。")
            cells = [_cell(value) for value in values]
            if not any(cells):
                continue
            label = f"{_cell(title)} / {i}行"
            cols = {}
            if keys is None:
                while not cells[-1]:
                    cells.pop()
                keys = cells if all(cells) and len(set(cells)) == len(cells) else []
            elif keys:
                cols = dict(zip(keys, cells))
            yield _entry(label, "\t".join([label, *cells]), cols)


def _slides(raw, ext):
    if ext == ".ppt":
        from .ppt import slides
        yield from slides(raw)
        return

    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    def content(shapes):
        for shape in shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from content(shape.shapes)
            elif shape.has_table:
                for row in shape.table.rows:
                    yield "\t".join(_cell(cell.text) for cell in row.cells)
            elif shape.has_text_frame:
                yield shape.text

    for number, slide in enumerate(Presentation(io.BytesIO(raw)).slides, 1):
        yield number, content(slide.shapes)


def _presentation(raw, ext):
    for number, parts in _slides(raw, ext):
        lines = [line.strip() for part in parts for line in part.splitlines() if line.strip()]
        if lines:
            label = f"スライド {number}"
            entry = _entry(label, "\n".join(lines))
            entry["heading"] = label + " / " + lines[0]
            yield entry


def parse(name, raw):
    """Return the same preview text and citation positions on every read."""
    ext = Path(name).suffix.lower()
    require(ext in EXTENSIONS, "未対応の資料形式です。")
    require(len(raw) <= 4 * 1024**2, "4 MBを超える資料は追加できません。")
    if ext in EXCEL | SLIDES:
        require(not Path(name).name.startswith("~$"), "Officeの一時ファイルは追加できません。")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise Invalid("UTF-8で保存した資料を選んでください。") from exc
        require("\x00" not in text, "テキスト形式の資料を選んでください。")
        if ext not in YAML:
            return text, None
    try:
        if ext in (".xlsx", ".pptx"):
            with ZipFile(io.BytesIO(raw)) as archive:
                members = archive.infolist()
                require(len(members) <= 2500 and sum(m.file_size for m in members) <= 32 * 1024**2,
                        "Office資料の展開サイズが大きすぎます。分割してください。")
                require(len({m.filename for m in members}) == len(members) and
                        not any(m.flag_bits & 1 for m in members), "暗号化または重複した項目があります。")
        if ext in YAML:
            entries = _yaml(text)
        elif ext in EXCEL:
            entries = _excel(raw, ext)
        else:
            entries = _presentation(raw, ext)
        blocks, result, seen = [], [], set()
        line, size = 1, 0
        for entry in entries:
            cols = entry["columns"]
            key = tuple(cols.get(k) for k in ("資料", "版", "行ID"))
            if all(key):
                require(key not in seen, "資料・版・行IDが重複しています。")
                seen.add(key)
            block = entry["text"]
            if ext in SLIDES:
                block = entry["row"] + "　" + block
            size += len(block.encode()) + len(entry["heading"].encode()) + sum(len(k.encode()) for k in cols)
            require(size <= 4 * 1024**2 and len(result) < 10000, "抽出した資料が大きすぎます。分割してください。")
            require("\x00" not in block, "資料に無効な文字があります。")
            if ext not in YAML:
                entry["line"] = line
                blocks.append(block)
                line += len(block.splitlines())
            result.append(entry)
        require(result, "読み取れる文字や表がありません。画像だけの資料は取り込めません。")
        return (text if ext in YAML else "\n".join(blocks)), result
    except ImportError as exc:
        raise Invalid("資料の読み込みには uv pip install -r requirements.txt を実行してください。") from exc
    except Invalid:
        raise
    except Exception as exc:
        raise Invalid(f"{ext} の形式を確認してください。破損・暗号化された資料は取り込めません。") from exc
