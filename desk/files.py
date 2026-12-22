"""Adapter for the harness inbox. Names are always relative, bytes stay unchanged."""
import base64
import binascii
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from harness import require
from workloop import sources
from workloop.little import _inside


def child_path(inbox, name):
    require(isinstance(name, str) and 0 < len(name) <= 240 and
            Path(name).suffix.lower() in sources.EXTENSIONS,
            "Markdown・CSV・YAML・Excel・PowerPoint の資料を選んでください。")
    parts = name.split("/")
    for part in parts:
        require(part and not part.startswith(".") and not part.endswith((" ", ".")) and
                not any(c in '<>:"\\|?*' or ord(c) < 32 for c in part) and
                part.partition(".")[0].rstrip().upper() not in
                {"CON", "AUX", "PRN", "NUL", "CONIN$", "CONOUT$",
                 *(f"{prefix}{i}" for i in "0123456789¹²³" for prefix in ("COM", "LPT"))},
                "資料の名前に使えない文字や予約名があります。")
    path = inbox
    for part in parts[:-1]:
        path = _inside(path, part, True)
    return _inside(path, parts[-1])


def unpack(entry):
    require(isinstance(entry, dict) and isinstance(entry.get("name"), str), "資料を選び直してください。")
    try:
        encoded = entry.get("data")
        require(isinstance(encoded, str), "資料の内容を確認してください。")
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, UnicodeError, ValueError) as exc:
        raise ValueError("資料の読み込みに失敗しました。ファイルを選び直してください。") from exc
    require(0 < len(raw) <= 4 * 1024**2, "空のファイルや4 MBを超える資料は追加できません。")
    return raw


def decode(entry):
    raw = unpack(entry)
    text, _ = sources.parse(entry["name"], raw)
    require(text.strip(), "資料の本文が空です。")
    if entry["name"].lower().endswith(".csv"):
        for _ in sources.csv_rows(text):
            pass
    return raw


@contextmanager
def stage(inbox, files, *, replace=False):
    """Validate the whole batch before publishing. Roll back if case creation fails."""
    require(isinstance(files, list) and len(files) <= 500, "資料の数を確認してください。")
    if not files:
        yield
        return
    current = sources.inventory(inbox)
    used = {name.casefold(): name for name in current}
    total = sum((inbox / name).stat().st_size for name in current)
    plans = []
    seen = set()
    with TemporaryDirectory(dir=inbox.parent, prefix=".desk-") as scratch:
        for i, item in enumerate(files):
            require(isinstance(item, dict), "資料を選び直してください。")
            name = item.get("name")
            dest = child_path(inbox, name)
            prior = used.get(name.casefold())
            require(name.casefold() not in seen, "同名の資料が複数あります。名前を変えてください。")
            seen.add(name.casefold())
            if prior:
                require(replace and prior == name and current[prior] == item.get("replaces"),
                        f"{prior} は既にあります。最新版を確認してから資料の差し替えを選んでください。")
                total -= dest.stat().st_size
            else:
                require("replaces" not in item and not dest.exists(), "差し替え対象が見つかりません。")
                used[name.casefold()] = name
            data = decode(item)
            total += len(data)
            require(len(used) <= 500 and total <= 16 * 1024**2, "共有資料の上限は合計16 MB、500件です。")
            tmp = Path(scratch) / str(i)
            tmp.write_bytes(data)
            plans.append((name, tmp, hashlib.sha256(data).hexdigest()))
        undo, made = [], []
        try:
            for name, tmp, digest in plans:
                dest = child_path(inbox, name)
                parent = inbox
                for part in name.split("/")[:-1]:
                    parent = _inside(parent, part, True)
                    if not parent.exists():
                        parent.mkdir()
                        made.append(parent)
                if name in current:
                    original = sources.safe_file(inbox, name).read_bytes()
                    require(hashlib.sha256(original).hexdigest() == current[name],
                            "資料が差し替わりました。もう一度開いてください。")
                    os.replace(tmp, dest)
                else:
                    original = None
                    # Create exclusively so that a concurrent file is never overwritten.
                    with dest.open("xb") as output:
                        output.write(tmp.read_bytes())
                undo.append((name, digest, original))
            yield
        except BaseException:
            for name, digest, original in reversed(undo):
                dest = child_path(inbox, name)
                if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == digest:
                    if original is None:
                        dest.unlink()
                    else:
                        backup = Path(scratch) / "undo"
                        backup.write_bytes(original)
                        os.replace(backup, dest)
            for folder in reversed(made):
                if not any(folder.iterdir()):
                    folder.rmdir()
            raise
