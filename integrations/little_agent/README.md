# Little Agent で依頼から検証まで進める

[Little Agent](https://github.com/miyokichi/little_agent) の専用プロファイルが、このリポジトリの [business-harness Skill](skills/business-harness/SKILL.md) を参照する。実行時の役割は次の通り。

- Little Agent の `Agent.run` がモデルを呼び、仮説、反証条件、調査語、採用行、測定の組み合わせ、検査計画、関連業務や修正案を提案する。
- Skill が1手ずつ、作業先を固定した JSON として渡す。対象案件・版・出典と状態を検査する。ハーネスが資料を読み、計算し、独立検算と履歴保存を行う。
- 人が資料を追加し、試算許可・受領・差戻しを決める。AIの自由回答に判定を任せず、`--case` で最新の保存状態と検証済みの表を確認する。

## 初回の設定

両リポジトリの現行版を隣に置く。以下は Windows の PowerShell で、Little Agent のセットアップを済ませていない場合の例。既存の環境を使う場合は、`little_agent` へ移動してその Python を使う。

```powershell
git clone https://github.com/miyokichi/ai-business-harness.git
git clone https://github.com/miyokichi/little_agent.git
Set-Location little_agent
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -e .
```

Little Agent の `.env` または環境変数で、ツール呼び出し対応の推論先を選ぶ。設定がない場合の例を示す。手元の推論サーバーを別途起動し、そのURL・モデル名・認証に合わせる。`local` はこの例のローカル用設定。実際のキーをスクリプトやGitに入れない。

```powershell
$env:PYTHONUTF8 = '1'
$env:OPENAI_BASE_URL = 'http://127.0.0.1:8080/v1'
$env:OPENAI_API_KEY = 'local'
$env:LITTLE_AGENT_MODEL = 'qwen3.5-9b'
$env:LITTLE_AGENT_API_MODE = 'responses'
$env:LITTLE_AGENT_TIMEOUT_SECONDS = '300'
```

`chat_completions` にも切り替えられる。`--ask` はモデル接続を必要とする。推論サーバーやモデル本体は同梱していない。依頼・資料抜粋・案件情報・実行環境のパスが設定先へ渡る。業務上許可された送信先を選ぶ。

```powershell
$h = (Resolve-Path '../ai-business-harness').Path
& $py -m little_agent.business_harness $h
```

- `agents/business-harness/agent.json` と、既定では workspace の `data/business-harness/inbox` を作成する。作業用DBは初回起票で `inbox` と同じ親に作られる `work.sqlite3`。各パスはセットアップの表示を確認する。
- 別の保存先を使う場合は初回に `--workspace` を指定する。異なるプロファイルは上書きしない。ハーネスを移動した場合は、既存の `agent.json` の `skill_dirs` を移動先の `integrations/little_agent/skills` に合わせる。
- Skill はハーネスの Python コードを実行するので、信頼できるチェックアウトを使う。`skills` 以下だけをコピーすると動作しない。
- 同じ受信先の資料は複数の案件から調査できる。共有できる案件だけを同じ作業先に置く。別案件群で練習する場合は `--agents-dir` と `--workspace` の両方に新しい専用フォルダを指定し、毎回 `--agents-dir` を合わせる。

## 合成案件を隔離して試す

以下はプロファイルとDBを練習用に新規作成する。繰り返す場合も作業先を分離できる。`$py` と `$h` は前節と同じ値を使う。

```powershell
$practice = Join-Path 'data' ('exercise-' + [guid]::NewGuid().ToString('N'))
$agents = Join-Path $practice 'agents'
$work = Join-Path $practice 'work'
$inbox = Join-Path $work 'inbox'
$db = Join-Path $work 'work.sqlite3'
& $py -m little_agent.business_harness $h --agents-dir $agents --workspace $work

Copy-Item -Recurse -LiteralPath "$h/cases/drop/01" -Destination $inbox
& $py -m little_agent.business_harness --agents-dir $agents --case K1 --through plan --ask "新規の依頼ファイル 01/request.md を読んで、因果仮説、予測、反証条件、最初に調べることを plan で保存して"
& $py -m little_agent.business_harness --agents-dir $agents --case K1

Copy-Item -Recurse -LiteralPath "$h/cases/drop/02" -Destination $inbox
& $py -m little_agent.business_harness --agents-dir $agents --case K1 --through fit --ask "再開。全資料を調査し、採用する測定行を選んで測定範囲と仮説を revise で更新し、fit で照合して"
& $py -m little_agent.business_harness --agents-dir $agents --case K1 --ask "検査計画を立て、execute と verify を実施し、成果表を確認して"
& $py -m little_agent.business_harness --agents-dir $agents --case K1
```

初回の書き込み確認はその依頼中のツール実行に対する確認。`--through plan` は起票と仮説作成、`--through fit` は調査・改訂・照合までを許可する。省略すれば検証まで進められる。試算の許可や成果物の受領はどの指定でもできない。

成果表には中継前と中継後の実測、換算値、合計、上限、余裕、根拠と検査結果が載る。合成例の合計は 67 mV、上限は 65 mV、余裕は −2 mV。モデルが V 表示を選んだ場合は 0.067 V、0.065 V、−0.002 V。`REVIEW` は人の確認待ち。製品の採否や因果仮説の真偽は、この数値照合だけでは決まらない。

## 保存状態と人の確認

`--case K1` だけならモデルを呼ばずにDBから読み出せる。依頼途中で接続切れや回数上限が起きた場合も、ここで版と状態を確認し、同じ ID で `--ask "再開。現在の不足点を確認し、可能なところまで進めて"` を指定する。手順をまたぐときは気になる点や必要な条件を依頼に含める。保存された業務仮説と根拠が引き継がれる。

```powershell
# 練習用の $h と $db を使用。通常はセットアップ時の inbox と同じ親に work.sqlite3 がある
& $py "$h/harness.py" --db $db next K1
& $py "$h/harness.py" --db $db history K1
& $py "$h/harness.py" --db $db export K1
$w = & $py "$h/harness.py" --db $db show K1 | ConvertFrom-Json
$w.rev
$w.edition
```

`next` の `human_only` と `pending` を確認する。`REVIEW` のときは出典、判断条件、訂正の有無と成果物版を人が確認し、以下のどちらか一つを選ぶ。

```powershell
# 受領を決めたときだけ実行
& $py "$h/harness.py" --db $db human K1 $w.rev accept "出典と評価結果を確認し受領" --artifact $w.edition

# 差戻しを選んだときは上の行を実行せず、理由と再開先を指定
& $py "$h/harness.py" --db $db human K1 $w.rev return "測定範囲を再調査" --to COLLECT --artifact $w.edition
```

- 人の許可が必要な試算では `human_only` に `allow` / `reject` があること、比較対象、用途、期限、対象版を確認したうえで `human K1 $w.rev allow "この版の参考比較だけを許可"` または `human K1 $w.rev reject "現行規定を待つ"` を使う。許可された試算を受領しても、正式評価には現行規定が必要。
- 修正資料は同じ受信先に置き、同じ案件を `--ask "再開。追加・訂正された資料を検索し、影響のあるモデルと検証結果を見直して"` で開く。根拠や親の版が変わると古い成果表は現行として取得できない。更新後に `show` で版を取り直す。
- 関連調査は同じ作業先の案件を対象に行う。接続と併用可否の根拠を読んで `relate` で関連仮説を提案するよう依頼し、表示された派生案件の ID を次の `--case` に指定する。観測前に予測を固定し、独立波形の追加後に検証する。反証されたときの `diagnose` は未検証の修正案と次の観測を両親案件に返す。原因の確定には追加観測が必要。

## 調査できる範囲

入力は [資料仕様](../../docs/PROTOCOL.md) に沿った UTF-8 Markdown と CSV。単一実測または重複しない部分の和を上限・下限と比較し、対応する抵抗・容量の業務では一次RC近似と波形も扱う。未知のレイアウト、任意の計算式、PDFや画像からの自動抽出には対応していない。データの意味や物理的な因果関係は人も確認する。

専用コマンドの `--case` は指定 ID の操作に絞り、任意のシェル、委譲、外部 MCP、人の判断を行うツールは渡さない。関連判定に使う同じ受信先の他案件や、派生先の更新もあるため、ID はアクセス権限の境界にならない。SQLite と受信先自体の権限はOSで管理する。`--ask` の会話ログは無効にしているが、設定した推論先や独自フックの記録、ハーネスの操作履歴は別に扱う。

通常チャットでは既定のプロファイルを導入後、`python -m little_agent chat --agent business-harness --no-memory` を開き、`$business-harness K1 の追加資料を調べて` のように入力する。通常チャットには専用コマンドの ID・工程の制限や表示の照合がない。結論の確認には `--case K1` を使う。

## 実モデルでの再試験と、記録だけの再生

ローカル推論先を起動して Little Agent が使える Python から実行する。合成入力専用の試験で、一時フォルダの対象案件への Skill 書き込みだけを自動許可する。試算や受領は別の操作。`--out` は未作成のフォルダを指定する。

```powershell
foreach ($example in 'drop','branch','diameter','relations') {
    $out = Join-Path 'data' ("trial-$example-" + [guid]::NewGuid().ToString('N'))
    & $py "$h/checks/verify_little_agent.py" --case $example --model qwen3.5-9b --base-url http://127.0.0.1:8080/v1 --api-mode responses --out $out
    if ($LASTEXITCODE -ne 0) { throw "未完了。$out/trace.json を確認してください" }
}
```

公開記録の検証には `& $py "$h/checks/replay_little_agent.py"` を実行する。モデル呼び出しはなく、新しい一時DBで出典の版、拒否理由、保存した仮説と計算、成果表などを照合する。[実試行と条件](../../reports/little-agent/README.md) にエラーと再試行も記録した。
