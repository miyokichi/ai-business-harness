"""Launch the local HTML client and its application adapters."""
import argparse
from pathlib import Path
import webbrowser

from .agent import LittleAgent, locate
from .app import Desk
from .server import LocalServer
from .sample import Sample
from .workspace import Workspace


def main():
    p = argparse.ArgumentParser(description="業務ハーネスをこのPCで開く")
    p.add_argument("--workspace", type=Path, help="専用の作業先（inbox と work.sqlite3 があるフォルダ）")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--agent-root", type=Path, help="信頼できる Little Agent リポジトリのパス")
    mode.add_argument("--offline", action="store_true", help="Little Agent を読み込まない")
    p.add_argument("--no-browser", action="store_true", help="起動URLだけを表示")
    p.add_argument("--port", type=int, default=0, help="待受ポート。既定は自動選択")
    args = p.parse_args()
    if not 0 <= args.port <= 65535:
        p.error("ポート番号を確認してください。")
    try:
        root = args.workspace.expanduser().resolve() if args.workspace else None
        agent = LittleAgent(None if args.offline else locate(args.agent_root), root)
        workspace = Workspace(agent.workspace or Path.home() / ".business-harness")
        desk = Desk(workspace, agent, Sample)
        server = LocalServer(desk, args.port)
    except (OSError, ValueError) as exc:
        p.error(f"起動できませんでした。{exc}")
    with server:
        print("業務ハーネス　作業先", workspace.root)
        print("この画面を開いたままご利用ください。終了はブラウザの「終了」または Ctrl+C。")
        print("ブラウザで開くURLです。このURLは共有しないでください。")
        print(server.url, flush=True)
        if not args.no_browser:
            webbrowser.open(server.url)
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            print("実行中の作業を停止して終了します。")
        finally:
            desk.shutdown()


if __name__ == "__main__":
    main()
