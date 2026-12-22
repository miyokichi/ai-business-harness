# Windows で業務ハーネスと Little Agent をつなぐ

**初回は PowerShell で設定し、次回からは `ai-business-harness\start.cmd` をダブルクリックします。** 案件の作成、資料の追加、AIへの依頼はブラウザでできます。Little Agent のチャットを別に開く必要はありません。

## 1. どこに置く？

エクスプローラーのアドレス欄に `%USERPROFILE%\projects` と入力します。2つのプロジェクトは同じ階層に置きます。下の図は設定が終わったときの状態です。

```text
projects\
├─ ai-business-harness\                 ← 画面と業務処理
│  ├─ start.cmd                         ← 毎回ここから起動
│  ├─ cases\drop\                       ← 練習用の依頼書と資料
│  └─ integrations\little_agent\skills\ ← 連携用の部品。そのままにする
└─ little_agent\                        ← AIの設定はこちら
   ├─ pyproject.toml
   ├─ .venv\                            ← uv が作成
   ├─ .env                              ← 自分で接続先を書く
   ├─ agents\business-harness\agent.json ← 連携設定。自動作成
   └─ data\business-harness\             ← 案件の保存先（既定）
      ├─ inbox\                         ← 共有資料
      └─ work.sqlite3                   ← 案件と履歴。利用時に自動作成
```

すでに `ai-business-harness` がある場合、追加するのは隣の **`little_agent`** です。`integrations\little_agent` の中にクローンしたり、`skills` をコピーしたりする必要はありません。

## 2. 初回だけ行う設定

Git、uv、Python 3.10 以上を使います。Windows のスタートメニューから **PowerShell** を開き、次の枠を上から順に実行します。エラーが出たら次の枠に進まず、末尾の表を確認してください。

### 2-1. 足りないプロジェクトを取得する

```powershell
$projects = Join-Path $HOME 'projects'
New-Item -ItemType Directory -Force -Path $projects | Out-Null
Set-Location $projects
if (!(Test-Path .\ai-business-harness)) {
    git clone https://github.com/miyokichi/ai-business-harness.git
}
if (!(Test-Path .\little_agent)) {
    git clone https://github.com/miyokichi/little_agent.git
}
```

既存のフォルダはそのまま使います。`ai-business-harness\start.cmd` と `little_agent\pyproject.toml` が見つかれば配置は完了です。

### 2-2. Little Agent にハーネスの場所を登録する

```powershell
Set-Location "$HOME\projects\little_agent"
if (!(Test-Path .\.venv)) { uv venv --python 3.15 .venv }
uv pip install --python .\.venv\Scripts\python.exe -e . -r ..\ai-business-harness\requirements.txt
.\.venv\Scripts\python.exe -m little_agent.business_harness ..\ai-business-harness
```

最後に **`Profile:` と `Inbox:`** の2行が出れば登録完了です。`..\ai-business-harness` は「ひとつ上の `projects` に戻り、隣のハーネスを参照する」という意味です。既存の環境で保存先を変更している場合は、表示されたパスを使ってください。

**Excel・PowerPoint・YAML を画面でも使う場合** は、ハーネス側の環境も用意します。上のコマンドは Little Agent 側の環境に読み込みライブラリを入れます。すでに導入済みの場合も、更新時に両方の環境で `uv pip install` の行を実行してください。

```powershell
Set-Location "$HOME\projects\ai-business-harness"
if (!(Test-Path .\.venv)) { uv venv .venv }
uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
```

### 2-3. AI の接続先を保存する

Little Agent が使う、ツール呼び出し対応のモデルが必要です。モデルや推論サーバーは同梱されていません。すでに Little Agent で使えている設定があれば、そのまま使えます。

新規設定なら、次を実行して VS Code で **`little_agent\.env`** を開きます。

```powershell
code "$HOME\projects\little_agent\.env"
```

以下は **このPCで、ポート 8080、認証不要のローカルサーバーを使う場合の例** です。PowerShell には貼らず、開いたファイルに書き、Ctrl+S で保存します。

```dotenv
OPENAI_BASE_URL=http://127.0.0.1:8080/v1
OPENAI_API_KEY=local
LITTLE_AGENT_MODEL=qwen3.5-9b
LITTLE_AGENT_API_MODE=chat_completions
```

| 項目 | 自分の環境に合わせる値 |
| --- | --- |
| `OPENAI_BASE_URL` | 推論サーバーの API ベース URL。別のPCで動く場合はそのサーバーの URL |
| `OPENAI_API_KEY` | 接続先が発行したキー。認証不要のローカル環境では空欄にせず `local` などを指定 |
| `LITTLE_AGENT_MODEL` | サーバーで利用可能なモデル ID。例を貼るだけでモデルはインストールされません |
| `LITTLE_AGENT_API_MODE` | 接続先に合わせて `chat_completions` または `responses` |

実際のキーは Git やチャットに貼らないでください。接続先がまだない場合は、画面の「ガイド」でオフラインの操作を試せます。

## 3. 毎回の起動と接続確認

1. ローカルモデルを使う場合は、推論サーバーを起動し、指定したモデルを読み込みます。
2. エクスプローラーで `%USERPROFILE%\projects\ai-business-harness` を開き、**start.cmd** をダブルクリックします。黒いウィンドウは開いたままにします。
3. ブラウザ右上の **「ガイド」または「Little Agent」** を押し、「実行方法」で **Little Agent** を選びます。送信先とモデル名を確認して「適用」を押します。
4. 黒いウィンドウの「作業先」が、初回に表示された `Inbox` の親フォルダか確認します。既定では `little_agent\data\business-harness` です。

**ここまでで確認できるのは設定の読み込みです。** 実際にモデルへ接続するのは「送信して実行」を押したときです。依頼、資料の抜粋、関連案件の情報、作業先のパスが送信されます。許可された送信先を使い、最初は練習用の資料だけで試してください。

## 4. 最初の1件をブラウザで試す

「サンプルを試す」は AI を使わない練習画面です。開いている場合は **「自分の案件に戻る」** を押します。以下では同梱の電圧降下の例を使います。

1. **新しい案件** → **ファイルから入力** で、`ai-business-harness\cases\drop\01\request.md` を選びます。依頼文が入ったら「案件を作成」を押します。この時点では AI に送信されません。
2. **AIに依頼** → **仮説を立てるまで** を選び、「送信して実行」を押します。「仮説と根拠」に仮説が保存されたら、モデルとの最初のやり取りは成功です。
3. **資料** から `ai-business-harness\cases\drop\02` の **standard.md** と **voltages.csv** を追加します。画面から追加すれば `inbox` への手動コピーは不要です。
4. 同じ案件の **AIに依頼** で「資料の調査・照合まで」、続いて「計算・検証まで」と進めます。途中で止まったら、同じ案件で現在の状態と不足資料を確認して再開します。
5. **成果表** で、実測合計 **67 mV**、上限 **65 mV**、余裕 **−2 mV** が目安です。上限を 2 mV 超えています。値と根拠を確認してから、人が受領または差し戻しを決めます。

次回は同じ作業先で起動し、左の一覧から案件を選びます。実案件では「依頼内容」に直接書き、資料は Markdown・CSV・YAML・Excel・PowerPoint を追加できます。**同じ作業先の資料は全案件で共有**されるので、混ぜられない案件は保存先を分けます。

## 5. うまくいかないとき

| 症状 | 確認すること |
| --- | --- |
| `git`、`uv`、`code` が見つからない | インストール後に PowerShell を開き直す。VS Code は手動で起動しても可 |
| `No module named little_agent` | `little_agent\pyproject.toml` のある階層で、手順 2-2 の仮想環境の Python を使う |
| 「ガイド」しか選べない | サンプル画面を抜ける。`.env.txt` になっていないか、キーが空欄でないか、`agent.json` があるか確認。右上の電源ボタンで終了し、再度起動する |
| 「送信して実行」で失敗する | サーバーの起動、ポート、モデル ID、API モード、キー、ツール呼び出し対応を確認。環境変数の設定が `.env` より優先される場合があります |
| 以前の案件が見えない | 連携前の既定の作業先は `%USERPROFILE%\.business-harness`。連携してもデータは自動移動しません。下のコマンドで開き直せます |
| 既存の設定を上書きできない | `agent.json` の `workspace` と `skill_dirs` を確認。移動前のパスが残っていないか調べ、既存データを削除せず設定を見直す |

**連携前の案件を開く場合** はアプリを終了してから、PowerShell で次を実行します。既存案件の情報を AI に送信する前に、送信先と共有範囲を確認してください。

```powershell
Set-Location "$HOME\projects\ai-business-harness"
.\start.cmd --workspace "$HOME\.business-harness"
```

**コマンドで保存状態だけ確認する場合** は、既定の連携先を使っているときに、画面上部の案件 ID で `K-001` を置き換えます。モデルは呼びません。

```powershell
Set-Location "$HOME\projects\little_agent"
.\.venv\Scripts\python.exe -m little_agent.business_harness --case K-001
```
