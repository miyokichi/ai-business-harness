"""Little Agent ScriptSkillTool entry point. Never execute text from a task."""
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from harness import Invalid, require
from workloop.cli import parse
from workloop.little import dispatch


def main():
    try:
        raw = parse(sys.stdin.buffer.read().decode("utf-8"))
        require(isinstance(raw, dict) and len(sys.argv) == 2 and sys.argv[1] == raw.get("tool"),
                "ツール名が一致しません")
        require(isinstance(raw.get("workspace"), str) and Path(raw["workspace"]).is_absolute(),
                "ホストの作業先を確認してください")
        result = dispatch(raw["tool"], raw["workspace"], raw.get("arguments"))
        reply = dict(ok=True, content=json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    except Invalid as exc:
        reply = dict(ok=False, content=str(exc)[:500])
    except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
        reply = dict(ok=False, content="JSON の型、必須項目、資料の文字コードを確認してください")
    except (OSError, sqlite3.Error, RuntimeError):
        reply = dict(ok=False, content="専用の作業先、資料、DBへのアクセスを確認してください")
    sys.stdout.buffer.write(json.dumps(reply, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
