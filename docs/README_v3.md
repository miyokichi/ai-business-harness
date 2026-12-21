# AI業務ハーネス v3　ローカル試作

標準の Python 3.10 以上（sqlite3 を含む）を使う。追加のライブラリ、外部アカウント、別のプロジェクト、モデルサーバーは不要。ファイルは任意の場所に展開できる。

## まず試す

この文書は旧版の操作説明。現在は一つ上のプロジェクト直下でターミナルを開いて実行する。Windows で python が見つからない場合、Python がインストール済みなら py -3 が使える場合もある。

```bash
python -m examples.demo
python -m unittest -v
```

デモは架空のデータで人の操作まで再現する。ネットワーク通信も保存も行わない。経路抵抗の試算130 Ωと正式評価の保留、容量400 fF、両変更を合わせた到達時間119.7 psの予測が表示される。実物の波形による検証は、次の仕事として残る。

## デモの続きを保存する

```bash
python -m examples.demo --save sample.sqlite3
python harness.py --db sample.sqlite3 list
python harness.py --db sample.sqlite3 show W1
python harness.py --db sample.sqlite3 brief W3
```

sample.sqlite3 が既にあれば、上書きせず終了する。保存した記録は、同じファイルを指定すれば次回も開ける。

## 一件ずつ人の判断を挟んで試す

既定の work.sqlite3 が存在しないフォルダから始める。以下は練習用の架空の依頼。JSONはテキストエディタで内容を確認できる。番号が飛ぶところは人が操作する。

### 1. 仮説、一次調査、再調査

```bash
python harness.py apply examples/01.json
python harness.py human W1 1 note "40 Ωは1段分か、2段合計かを調べたい"
python harness.py apply examples/03.json
python harness.py apply examples/04.json
python harness.py apply examples/05.json
python harness.py apply examples/06.json
python harness.py apply examples/07.json
```

COLLECT に戻る。40 Ω の対象が特定できず、現行の抵抗配分も未確認。次に端子図から2段合計と確かめた結果を入れる。

```bash
python harness.py apply examples/08.json
python harness.py apply examples/09.json
python harness.py show W1
```

WAIT で止まる。旧版の上限135 Ωをこの試算に限って使うか、人が決める。

### 2. 試算を許可してから、成果物を確認する

```bash
python harness.py human W1 9 allow "今回の試算に限る"
python harness.py apply examples/11.json
python harness.py apply examples/12.json
python harness.py show W1
```

REVIEW で止まる。合計130 Ω、仮上限との差5 Ω、試算表示を確認する。資料の原本を直接開く機能は含まない。12.json の照合済みという記述も、デモ用の模擬入力。

```bash
python harness.py human W1 12 accept "試算表を受領。正式評価は保留"
```

試算の受領が記録されても正式な上限が不明なので状態は WAIT のまま。正式上限が判明したら、最新版の rev を指定した evidence で limit の support を登録し直し、fit から再開する。

### 3. 後日、別の仕事をつなげる

```bash
python harness.py apply examples/W2_01.json
python harness.py apply examples/W2_02.json
python harness.py apply examples/W2_03.json
python harness.py apply examples/W2_04.json
python harness.py apply examples/W2_05.json
python harness.py apply examples/W2_06.json
python harness.py apply examples/W2_07.json
python harness.py apply examples/W2_08.json
python harness.py human W2 8 accept "配線単独の評価を確認"
python harness.py apply examples/W3_01.json
python harness.py brief W3
```

W3 は PLAN で始まる。これは両変更を同時に適用した回路波形を確認する仕事。結果が出た扱いにはならない。W3_01.json の関係と予測は作成者が記入した例で、実データから自動発見した情報ではない。demo.py では予測値を親の結果から計算している。

## 実際の業務で使うには

- 作業を分けるときは独立に確認できる単位ごとに新しいIDを決める。違う保存ファイルを使うには、各コマンドの harness.py の直後に --db とファイル名を指定する。
- 例のJSONをコピーし、依頼と資料に合わせて編集する。各回の rev は直前に表示された整数にそろえる。
- 任意のAIに仮説や操作案を作らせる場合は「AIへの指示.md」を使える。自動送信や自動承認はない。
- 基本の操作、戻り先、制限は「設計と実装.md」の第5節を参照。実在する案件でデモの数値や受領文を使い回さない。
- ローカルの単一利用者を想定。人の確認は操作上の区分であり、認証や正式な決裁機能はない。保存先に資料の抜粋や履歴が平文で残る。利用する環境のデータ取扱ルールに従う。
