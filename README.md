# AI業務ハーネス　仮説・調査・検証

依頼から仮説を立て、Markdown・CSV・YAML・Excel・PowerPoint の資料を調べ、別案件の観測で仮説を検証する。ハーネスがAIの提案を検査し、計算結果・訂正の影響・人の判断を案件ごとに記録する。ブラウザ、CLI、Little Agent から同じ案件を扱える。

ハーネス本体は Python 3.10 以上と標準の SQLite で動く。利用者が指定した受信フォルダを読み、案件と履歴を SQLite に保存する。実モデルから操作する場合は [Little Agent 連携](integrations/little_agent/README.md) を使える。

## 画面で使う

**Excel・PowerPoint・YAML を使うとき** は、初回だけこのフォルダで以下を実行する。既存の Markdown・CSV は追加インストール不要。

```powershell
if (!(Test-Path .\.venv)) { uv venv .venv }
uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
```

Windows の起動ファイルはこの仮想環境を自動で使う。コマンド操作では `python` を `.\.venv\Scripts\python.exe` に置き換える。Little Agent も使う場合は [連携ガイド](docs/LITTLE_AGENT.md) の手順 2-2 でそちらの環境にも導入する。[対応する資料の形式と制限](docs/PROTOCOL.md#追加の資料形式)

Windows では、展開したフォルダの **[start.cmd](start.cmd)** をダブルクリック。従来の [業務ハーネスを開く.cmd](業務ハーネスを開く.cmd) からも同じ画面が開く。日本語のフォルダ名はそのまま使える。

コマンドで開く場合はプロジェクト直下で次を実行する。Markdown・CSV の操作は Python の標準ライブラリだけで動く。

```powershell
python -m desk
```

- **試す**　左下の「サンプルを試す」で、受領前の成果表や試算の許可待ちを確認できる。サンプルは専用の一時フォルダに分けてあり、終了時に消える。
- **依頼する**　「新しい案件」に依頼を書き、資料を追加する。起票時点ではAIに送信しない。「AIに依頼」で送信先と作業範囲を確認して実行する。AI未設定でも「ガイド」で一部の書式を扱える。
- **判断する**　「仮説と根拠」から出典の行を開き、「成果表」で受領または差し戻しを選ぶ。再開するときは同じ作業先を開く。

![サンプル案件の進捗、評価値と次の操作](docs/images/ui-case.png)

[画面の使い方・保存先・接続と構成](docs/UI.md)　／　[実モデルで調査した4件と再生手順](reports/desk/README.md)

## Little Agent から使う

**[Windows で初めてつなぐ手順](docs/LITTLE_AGENT.md)** に、フォルダの配置図、uv での初期設定、接続先の書き方、練習案件の操作をまとめました。

1. 同じ `projects` フォルダに `ai-business-harness` と [`little_agent`](https://github.com/miyokichi/little_agent) を並べます。
2. 初回だけ `little_agent` で連携先を登録し、`.env` にモデルの接続先を設定します。
3. 次回からは `ai-business-harness` の **start.cmd** を開き、右上で **Little Agent** を選びます。「新しい案件」から起票し、「AIに依頼」で送信先と作業範囲を確認します。

[コマンドでの操作・練習用の保存先・人の受領操作](integrations/little_agent/README.md) ／ [実モデルの検証記録](reports/little-agent/README.md)

## コマンドで試す

Git を使う場合は `git clone https://github.com/miyokichi/ai-business-harness.git` で取得し、`cd ai-business-harness` で移動する。[ZIPで取得](https://github.com/miyokichi/ai-business-harness/archive/refs/heads/main.zip)した場合は展開したフォルダを開く。次のコマンドはすべてプロジェクト直下で実行する。

```powershell
python checks/acceptance.py
python checks/replay_ai.py --strict
python checks/replay_ai.py --case drop --strict
python checks/replay_little_agent.py
```

- `checks/acceptance.py` は空の一時フォルダへ合成資料を01から08まで順番に追加する。各操作を別プロセスから行い、組み込みの規則で提案し、人の操作も試験用に模擬する。失敗時は非ゼロで終了する。
- `checks/replay_ai.py` は、開発時に Codex が資料を読みながら作成した提案を新規DBで再生する。1件目は抵抗、容量、時間の関係、2件目は給電電圧降下。再生時のモデル呼び出しはない。
- `checks/replay_little_agent.py` は Little Agent の実試行で発生したツールの呼び出しを空の作業先で再生する。拒否・再試行、資料の版、モデル更新と成果表を照合する。再生にモデルや Little Agent のインストールは不要。
- 最終段階の抵抗は138 Ω、現行上限132 Ωで6 Ω超過。評価表を受領すると業務は `DONE` になる。製品の採否は別に判断する。

Windows で `python` が利用できない場合は、インストール済みの `py -3` や `python3.15.exe` に置き換える。以下の操作例は PowerShell 7 用。Python の標準入出力、JSON、合成資料は UTF-8 を使う。

[検証報告](docs/VERIFICATION.md) ・ [進捗と再開記録](docs/PROGRESS.md) ・ [提案の形式と資料仕様](docs/PROTOCOL.md) ・ [AIの試行記録](reports/ai/README.md)

## 自分で一件を進める

以下は合成案件での練習。新しい作業先を一つ用意し、途中で止めても同じDBと受信フォルダを使う。受信フォルダには今回の業務で共有してよい資料だけを置く。入力一式をまとめて渡すと将来の訂正や波形も見えてしまうため、追加は段階ごとに行う。

### 1　開始と資料の追加

```powershell
$env:PYTHONUTF8 = '1'
$db = 'practice/session.sqlite3'
$inbox = 'practice/inbox'
New-Item -ItemType Directory -Path $inbox
Copy-Item -Recurse -LiteralPath cases/p7/01 -Destination $inbox
python harness.py --db $db start R --inbox $inbox --request-file 01/request.md
python harness.py --db $db run R --guide
python harness.py --db $db next R
```

`start` は依頼と受信先だけを登録する。`run R --guide` が依頼から仮説と問いを作り、資料を探す。`--guide` はオフラインの規則による提案元。モデルに一手ずつ提案させる方法は後述する。`--request-file` には受信フォルダ基準の相対パスを指定する。空のフォルダでも `--request "Via工程を変えた。読出し経路の抵抗配分を確認して"` で開始できる。

```powershell
Copy-Item -Recurse -LiteralPath cases/p7/02 -Destination $inbox
$w = python harness.py --db $db show R | ConvertFrom-Json
python harness.py --db $db human R $w.rev hypothesis "40 Ωは1段分かもしれない" --target H1
python harness.py --db $db run R --guide
(python harness.py --db $db show R | ConvertFrom-Json).sensitivity
Copy-Item -Recurse -LiteralPath cases/p7/03 -Destination $inbox
python harness.py --db $db run R --guide
```

端子が不明な間の130 Ωと170 Ωは解釈による差を示す。図2が届くと2段合計を採用し、現行配分がないので許可を待つ。

### 2　担当者が決めること

`human` は対話端末での担当者用操作。案件版 `rev` と成果物版 `edition` を毎回確認する。試算許可はその版の入力と参考値に限定する。受領は成果表を見てから別に行う。

```powershell
$w = python harness.py --db $db show R | ConvertFrom-Json
$w.trial_offer
python harness.py --db $db human R $w.rev allow "今回だけ旧配分との比較を許可"
python harness.py --db $db run R --guide
python harness.py --db $db export R
$w = python harness.py --db $db show R | ConvertFrom-Json
python harness.py --db $db human R $w.rev accept "試算表を受領。現行上限は未決" --artifact $w.edition
```

許可を拒否する練習では `allow` の行を `python harness.py --db $db human R $w.rev reject "現行規定を待つ"` に変える。比較表は作られない。以下は許可して試算表を受領した経路を続ける。

### 3　別の依頼から検証業務を起こす

```powershell
Copy-Item -Recurse -LiteralPath cases/p7/04 -Destination $inbox
python harness.py --db $db start C --inbox $inbox --request-file 04/request.md
python harness.py --db $db run C --guide
python harness.py --db $db export C
$w = python harness.py --db $db show C | ConvertFrom-Json
python harness.py --db $db human C $w.rev accept "単独変更の容量評価を受領" --artifact $w.edition
python harness.py --db $db run C --guide
Copy-Item -Recurse -LiteralPath cases/p7/05 -Destination $inbox
python harness.py --db $db run C --guide
$child = (python harness.py --db $db show C | ConvertFrom-Json).relations.R.child
python harness.py --db $db run $child --guide
(python harness.py --db $db show $child | ConvertFrom-Json).upper.predictions
```

容量の受領後、接続先が分からない段階では `relations.R.missing` に問いが残る。台帳・併用情報・要求がそろうと派生IDが一つ付く。予測が未検証であることを確認してから波形を加える。

```powershell
Copy-Item -Recurse -LiteralPath cases/p7/06 -Destination $inbox
python harness.py --db $db run $child --guide
python harness.py --db $db export $child
$w = python harness.py --db $db show $child | ConvertFrom-Json
python harness.py --db $db human $child $w.rev accept "波形検証表を受領。併用近似は再検討" --artifact $w.edition
```

### 4　訂正と正式評価

```powershell
Copy-Item -Recurse -LiteralPath cases/p7/07 -Destination $inbox
python harness.py --db $db run R --guide
(python harness.py --db $db show $child | ConvertFrom-Json).stale_predictions
$w = python harness.py --db $db show R | ConvertFrom-Json
$w.trial_offer
python harness.py --db $db human R $w.rev allow "訂正後の参考比較だけを再許可"
python harness.py --db $db run R --guide
python harness.py --db $db export R
$w = python harness.py --db $db show R | ConvertFrom-Json
python harness.py --db $db human R $w.rev accept "訂正後の試算を受領" --artifact $w.edition
Copy-Item -Recurse -LiteralPath cases/p7/08 -Destination $inbox
python harness.py --db $db run R --guide
python harness.py --db $db export R | Set-Content -Encoding utf8 practice/resistance.md
Get-Content -Encoding utf8 practice/resistance.md
$w = python harness.py --db $db show R | ConvertFrom-Json
python harness.py --db $db human R $w.rev accept "超過の正式評価表を受領" --artifact $w.edition
python harness.py --db $db list
```

別の端末から再開する際は実行フォルダと `$db`、`$inbox` を同じ値に戻す。`list`、`show R`、`runs R` で現在版と停止理由を確認し、届いた資料を追加して `run R --guide` を再実行する。資料フォルダの保存場所は絶対パスで記録される。`show` は最後に保存した状態を表示する。資料の更新を反映するには `run` を使う。

### 5　訂正された入力で同じ検証案件を再評価する

訂正の影響を受けた条件は保留される。両方の親案件で最新の表を受領すると、`next` に `reassess` と `parent_updates` が出る。以下では、この合成資料で訂正された箇所と再評価の目的を人が指定する。AIも同じ引数を `propose` から提案できる。組み込みの規則だけでは再評価を始めない。

```powershell
$child = (python harness.py --db $db show C | ConvertFrom-Json).relations.R.child
$view = python harness.py --db $db next $child | ConvertFrom-Json
$repair = @{ parent_revs = @{ R = $view.parent_updates.R.rev; C = $view.parent_updates.C.rev }; revision = '訂正後の経路抵抗でVとVCを再計算し、同じ波形との差を確認する' }
$repair | ConvertTo-Json -Depth 4 | Set-Content -Encoding utf8 practice/recheck.json
python harness.py --db $db human $child $view.rev reassess "合成資料での再評価" --data practice/recheck.json
python harness.py --db $db run $child --guide
python harness.py --db $db export $child
```

検証表第2版は受領前の `REVIEW`。併用時の計算値は127.1 ps、元の波形は96 psで、誤差は31.1 ps。既知の波形に合わせて修正した後の比較である。過去に反証された近似が同じ波形で許容内になっても、採用は未決として別版の独立波形を求める。

## AI・外部プログラムとの接続

以下は独立した練習。先に `practice` を作成した場合も同じフォルダに別DBを置ける。`start` の際は後続資料のないフォルダを指定する。

```powershell
$db2 = 'practice/agent.sqlite3'
New-Item -ItemType Directory -Path practice/agent-inbox
Copy-Item -Recurse -LiteralPath cases/p7/01 -Destination practice/agent-inbox
python harness.py --db $db2 start sample --inbox practice/agent-inbox --request-file 01/request.md
python harness.py --db $db2 run sample
python harness.py --db $db2 next sample | Set-Content -Encoding utf8 practice/next.json
python harness.py --db $db2 propose examples/plan.json
python harness.py --db $db2 run sample --program examples/provider.json --max-steps 6 --retries 1 --timeout 30
python harness.py --db $db2 runs sample --full
```

- 提案元を省いた `run` は次の入力を表示し、手動入力用の記録をDBへ保存する。任意の許可済みAIには `next` のJSONだけを渡し、返った一手を `propose reply.json` または `propose -` で取り込む。`examples/plan.json` は上記の案件IDと初回版に対応する例。拒否時はエラーと最新の `next` を見て修正する。
- 記録再生を試すときは、上の `propose` の行を `python harness.py --db $db2 run sample --replay examples/replay.json` に置き換える。1件の記録を使い切ると `exhausted` で停止する。
- `examples/provider.json` は信頼する実行ファイルと固定引数のJSON配列。付属の `examples/example_provider.py` は規則で動く疎通例。実際のローカルモデルを使うには、同じ標準入出力仕様のプログラムへ切り替える。必要なら `python` をインストール済みの実行ファイルの絶対パスにする。
- `run "*" --guide` は既存の新方式の各案件を1回ずつ処理する。上限は案件ごと。待機中に変更がない案件では提案元を呼び出さない。新たに生まれた派生業務は次回の対象になる。

## 訂正・差戻し・履歴

- 資料の訂正は該当する資料・版・行と置換値、変わらない測定範囲を明記して受信先に追加する。[訂正通知例](cases/p7/07/correction.md) を参照。新しい案は `human R $w.rev hypothesis "別の解釈" --target H1`。根拠を伴う回答は `human R $w.rev answer "回答" --ref <参照ID>` を使う。参照IDは `next` の `observations` で確認する。
- `REVIEW` からの差戻しは `human R $w.rev return "原表を再確認" --artifact $w.edition --to COLLECT`。原因に応じて `PLAN`、`COLLECT`、`EXECUTE`、`VERIFY` を選ぶ。数値を修正しただけで反証済みの近似を再採用することはない。
- `history R` には各操作と版のスナップショット、`runs R` には提案元・探索版・検査に至る操作・停止理由が残る。個別入力の訂正と関連業務への影響は `invalidations`、`feedback`、`stale_predictions` に記録される。

## フォルダ構成

| 場所 | 内容 |
| --- | --- |
| [desk/](desk/) | ブラウザ画面とローカルサーバー |
| [workloop/](workloop/) | 案件の進行、根拠の検査、計算、成果表の作成 |
| [integrations/](integrations/) | Little Agent から操作するための連携設定 |
| [cases/](cases/) | 試験用の依頼、測定データ、期待値 |
| [examples/](examples/) | 提案例、外部プログラムのサンプル、旧版デモ |
| [tests/](tests/) | unittest で実行する自動テスト |
| [checks/](checks/) | 受入試験、故障注入、記録の再生、ブラウザの動作確認 |
| [reports/](reports/) | 検証時の入力、操作履歴、成果表 |
| [docs/](docs/) | 操作ガイド、仕様、設計書、開発記録 |

## 試験と互換性

```powershell
python -m unittest -v
python checks/mutation_test.py
python checks/acceptance.py --out practice/stages
python -m examples.demo --save practice/legacy.sqlite3
python harness.py --db practice/legacy.sqlite3 list
```

`--out` と `python -m examples.demo --save` は新しい保存先を指定する。旧 v3 の操作・保存形式を維持している。旧DBは最初にコピーを作り、そのコピーを `--db` で指定する。既存案件は旧操作で再開できる。旧版の申告済み根拠を新方式の検査済み根拠へ自動昇格させない。[旧操作の説明](docs/README_v3.md) と [元の設計書](docs/設計と実装.md) も参照できる。

## 運用の境界

単一利用者を想定。端末の操作区分は本人認証や正式な決裁を提供しない。DBには資料本文や人の判断が平文で残る。受信フォルダの分離とファイル権限は利用者側で管理する。コアにネットワーク通信はない。指定した外部プログラムは端末の権限で動くため、内容と送信先を確認したものだけを使う。AIや資料が返したコードを実行する機能はない。現在の資料形式と計算の制約は [提案の形式と資料仕様](docs/PROTOCOL.md) に記載した。
