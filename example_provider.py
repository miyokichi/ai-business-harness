"""Local JSON transport example only. Replace suggest() with a trusted model adapter."""
import json
import sys

from workloop.guide import suggest


def main():
    packet = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    # The offline example reads only the single JSON packet.
    proposal = suggest(packet)
    if proposal is None:
        raise SystemExit("操作可能な案件を指定してください")
    sys.stdout.buffer.write(json.dumps(proposal, ensure_ascii=False, allow_nan=False).encode("utf-8"))


if __name__ == "__main__":
    main()
