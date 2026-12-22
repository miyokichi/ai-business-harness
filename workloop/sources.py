"""Only local, explicitly supplied documents are eligible as evidence."""
import csv
import hashlib
import io
import re
import os
from pathlib import Path
import stat

from harness import Invalid, dumps, require, string
from .planning import fields
from .documents import EXCEL, EXTENSIONS, SLIDES, parse


def fingerprint(data):
    return hashlib.sha256(dumps(data).encode()).hexdigest()


def directory(folder):
    path = Path(folder).resolve()
    require(path.is_dir(), "資料フォルダがありません")
    return path


def safe_file(folder, name):
    path = Path(name)
    require(not path.anchor and ".." not in path.parts and ":" not in name and
            path.suffix.lower() in EXTENSIONS, "受信フォルダ内の相対パスを指定してください")
    root = directory(folder)
    p = root
    try:
        for part in path.parts:
            p = p / part
            info = p.lstat()
            require(not stat.S_ISLNK(info.st_mode) and not (
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                "リンク先は読みません")
        require(p.resolve().is_relative_to(root) and p.is_file() and info.st_nlink == 1,
                "通常の資料ファイルを指定してください")
        require(info.st_size <= 4 * 1024 * 1024, "資料が4 MiBを超えています。分割してください")
    except OSError as exc:
        raise Invalid("資料ファイルを確認してください " + name) from exc
    return p


def read(folder, name):
    data = safe_file(folder, name).read_bytes()
    return parse(name, data)[0], hashlib.sha256(data).hexdigest()


def inventory(folder):
    root = directory(folder)
    hashes = {}
    size = 0

    def failed(exc):
        raise Invalid("資料フォルダを走査できません") from exc

    for base, dirs, files in os.walk(root, onerror=failed, followlinks=False):
        # On Windows a junction can be followed even with followlinks=False.
        dirs[:] = sorted(d for d in dirs if not ((Path(base) / d).is_symlink() or
                          getattr((Path(base) / d).lstat(), "st_file_attributes", 0)
                          & stat.FILE_ATTRIBUTE_REPARSE_POINT))
        for filename in sorted(files):
            path = Path(base) / filename
            if filename.startswith("~$") and path.suffix.lower() in EXCEL | SLIDES:
                continue
            if path.suffix.lower() not in EXTENSIONS:
                continue
            name = path.relative_to(root).as_posix()
            p = safe_file(root, name)
            size += p.stat().st_size
            require(size <= 16 * 1024 * 1024 and len(hashes) < 500, "受信フォルダを分割してください")
            hashes[name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return hashes


def markdown(text):
    lines = text.splitlines()
    heads = [(n, m.group(1), m.group(2).strip()) for n, line in enumerate(lines)
             if (m := re.match(r"^(#{1,6})\s+(.+)", line))]
    if not heads or heads[0][0]:
        heads.insert(0, (0, "#", "表題なし"))
    stack = []
    for i, (start, level, heading) in enumerate(heads):
        end = heads[i + 1][0] if i + 1 < len(heads) else len(lines)
        block = "\n".join(lines[start:end])
        while stack and stack[-1][0] >= len(level):
            stack.pop()
        stack.append((len(level), heading, block))
        version = doc = None
        for _, title, _ in reversed(stack):
            if m := re.search(r"(.+?)\s*第\s*(\d+)\s*版", title):
                doc, version = m.group(1).strip(), m.group(2)
                break
        if block.strip():
            yield dict(doc=doc or stack[0][1], version=version, row=heading, line=start + 1,
                       heading=" / ".join(h[1] for h in stack), columns={}, text=block,
                       preamble="\n".join(h[2] for h in stack[:-1]))


def csv_rows(text):
    f = io.StringIO(text, newline="")
    reader = csv.reader(f, strict=True)
    lines = text.splitlines(keepends=True)
    try:
        keys = [k.strip() for k in next(reader, [])]
        require(keys and all(keys) and len(keys) == len(set(keys)), "CSVの列名が空か重複しています")
        row_ids = set()
        start = reader.line_num
        for raw in reader:
            n, start = start, reader.line_num
            if not raw:
                continue
            require(len(raw) == len(keys), f"CSVの列数が違います（{n+1}行目）")
            row = dict(zip(keys, (v.strip() for v in raw)))
            key = tuple(row.get(k) for k in ("資料", "版", "行ID"))
            if all(key):
                require(key not in row_ids, "CSVの資料・版・行IDが重複しています")
                row_ids.add(key)
            yield dict(doc=key[0], version=key[1], row=key[2] or str(n + 1), line=n + 1,
                       heading="", columns=row, text="".join(lines[n:start]).rstrip("\r\n"), preamble="")
    except csv.Error as exc:
        raise Invalid("CSVの引用符や欄の長さを確認してください") from exc


def extract(folder, name, sha):
    data = safe_file(folder, name).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    require(digest == sha, "読み取り中に資料が変わりました。再検索してください")
    text, rows = parse(name, data)
    if rows is None:
        rows = csv_rows(text) if name.lower().endswith(".csv") else markdown(text)
    for entry in rows:
        # Identity is independent of sorting and edits to unrelated rows in a sheet.
        identity = {k: v for k, v in entry.items() if k != "line"}
        ref = fingerprint([name, identity])[:24]
        yield dict(ref=ref, path=name, sha256=digest, active=True, **entry)


def search(w, event, manifest):
    args = event["args"]
    fields(args, ("query",), ("via",))
    query = string(args, "query")
    via = args.get("via", "text")
    require(via in ("text", "catalog"), "探索手段は text または catalog です")
    version = fingerprint(manifest)
    key = fingerprint([query if via == "text" else None, via, version, len(w["hypotheses"])])
    for prior in reversed(w["searches"]):
        if prior["manifest"] != version:
            break
        require(prior["key"] != key, "探索済みです。別手段か資料の追加が必要です")
    terms = query.casefold().split()
    require(len(terms) <= 64, "検索語を絞り込んでください")
    found, read_paths = [], []
    by_ref = {o["ref"]: o for o in w["observations"]}
    for old in by_ref.values():
        if manifest.get(old["path"]) != old["sha256"]:
            old["active"] = False
    for path, sha in manifest.items():
        if w["documents"].get(path) == sha:
            continue
        read_paths.append(path)
        for o in extract(w["inbox"], path, sha):
            if via == "catalog" or any(t in (o["text"] + o["heading"]).casefold() for t in terms):
                by_ref[o["ref"]] = o
                found.append(o["ref"])
                require(len(by_ref) <= 10000, "資料の行数を分けてください")
    if via == "catalog":
        w["documents"] = manifest
    w["observations"] = list(by_ref.values())
    w["searches"].append(dict(key=key, via=via, query=query, question=event["question"],
                              reason=event["reason"], manifest=version, paths=read_paths,
                              found=found, hypotheses=len(w["hypotheses"]), rev=w["rev"] + 1))
    w.update(state="FIT")
    w.pop("hold", None)
    w.pop("trial_offer", None)


def active(w):
    return [o for o in w["observations"] if o["active"]]


def originals(w, refs):
    """Read files again during verification. Never rely on a quotation alone."""
    requested = {o["ref"]: o for o in active(w) if o["ref"] in refs}
    require(set(requested) == set(refs), "存在しないか失効した参照があります")
    fresh = {}
    for path, sha in sorted({(o["path"], o["sha256"]) for o in requested.values()}):
        for o in extract(w["inbox"], path, sha):
            if o["ref"] in requested:
                require(o == requested[o["ref"]], "原資料と保存した欄が異なります")
                fresh[o["ref"]] = o
    require(set(fresh) == set(refs), "原文を再現できません")
    return fresh
