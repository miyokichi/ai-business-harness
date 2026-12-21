# 継続開発の進捗

**目標**　目的から仮説を立てて一件を進め、別案件と合わせて得た上位仮説を検証し、その結果を次の判断に反映する。

**開始時点**　単体版v3。2026-12-20 23:50 UTC に直下の指示書、設計書、コード、合成資料、既存進捗を照合した。ここは Git 管理外で、既存DBはなかった。旧操作の items / log を維持し、新しい案件にだけ提案の検査を適用する。

| 項目 | 状態 | 確認できたこと・証拠の場所 |
|---|---|---|
| 初期確認と旧版互換 | 済 | 変更前の24件、デモ、実際の旧DBコピーでの再開。`test_resume.OldDatabase` と `cases/legacy/v3_synthetic.json` |
| A　目的と仮説 | 済 | 空のDB・依頼からモデルと判断条件を提案し、対立案・修正版と根拠を併存。`test_workloop.Planning` と `Interpretation` |
| B　調査と照合 | 済 | 資料位置を照合し、感度から測定範囲を再調査、図2で1段説を棄却。`test_workloop.Research` と段階01〜03 |
| C　検証と受領 | 済 | 入力固定、独立検算、限定許可・拒否・差戻し・版別の受領。`test_workloop.Deliverables` と段階03〜04・08 |
| D　上位仮説と派生業務 | 済 | 接続・併用・機能要求を照合し、1件派生。波形4条件で検証、反証後の修正案を両方の親案件に反映。`test_relations` と段階05〜06 |
| E　訂正と再開 | 済 | 影響した予測だけ失効。親の現行版受領後に同じ案件を再評価。`test_resume`、`test_integrity`、段階07〜08 |
| 第4節の接続 | 済 | `next / propose`、規則、応答再生、指定プログラムの往復、上限と停止理由。`test_runner` |
| 第5節の追加検証 | 済 | `test_variants`、完成径と電圧降下の転用、故障注入3件、[AIによる55件の提案](reports/ai/README.md) と模擬操作10件 |
| 第6節の納品判定 | 7項目完了 | [検証報告](VERIFICATION.md) に7条件の証跡を整理。クリーンな2環境で各113件、8段階、3種類の故障注入、55件の提案再生を確認 |

## 再開メモ

- 再開時は `CODEX_TASK.md` 第1節に戻り、この表と記録末尾を確認。作業途中の実案件を上書きしない。試験は `python acceptance.py`、`python -m unittest -v`、`python mutation_test.py`、`python replay_ai.py --strict`、`python replay_ai.py --case drop --strict` の順で再現できる。
- Windows の標準エイリアスを開けなかったため、Python 3.12.14 または3.15.2の実行ファイルがあるフォルダを PATH の先頭に指定し、UTF-8 モードを使用。`python3.15.exe` でも起動できる。
- 指示範囲の未完項目と開発の判断待ちはない。再試験はこのフォルダから行う。新たな案件は [README](README.md) の開始手順で別のDBと受信先を指定する。既存の案件は `list`、`show`、`runs` で保存版と保留点を確認し、同じDBと受信先で再開する。
- 実データ、外部LLM、実機での精度、Python 3.10の実行は未検証。実案件の限定許可・成果表の受領は担当者の判断が必要。併用近似を再検討するには、併用時のR・Cの再抽出と節点波形などの独立した観測が必要。

## 試験の記録

### 開始時の v3（変更前）

空の .work/v3 に harness.py、demo.py、test_harness.py をコピーした。`python -m unittest -v` は24件合格。`python demo.py`、`python demo.py --save baseline.sqlite3`、`python harness.py --db baseline.sqlite3 list` は W1 r13 WAIT、W2 r9 DONE、W3 r1 PLAN。架空の固定シナリオのみ。baseline.sqlite3 の SHA-256 は d84f861a2c0c76ab125b9205c76eb78597cb21dbec06a66d2f5b8cad1f52864b。検証用コピー .work/migration-test.sqlite3 を作成済み。

### A（段階01、ローカル規則と模擬の対立仮説）

追加前の `python -m unittest -v test_workloop` は workloop 未実装で失敗。core / planning / sources / cli / guide を追加し、旧 apply による新規案件変更を禁止。変更後は6件合格、`python -m unittest` 全30件合格。start → run --guide → human hypothesis → next で2仮説と人の別案を確認。v3のDBコピーで list → human W3 1 note → start Extra → list により W1/W2 維持、W3 r2、新案件 r1 を確認。次は B の資料探索・原本との照合・対立案の識別。

### B（段階01〜03、オフライン規則）

`python -m unittest test_workloop.Research` は導入前に4失敗2エラー（検索未実装）。資料の相対パス・版・行・列・原文を記録し、調査を用語検索から未読資料の確認へ切り替えるよう修正。再実行6件合格、全36件合格。130/170 は感度に限定し、図2で全段を支持し1段説を反証。架空の出典・単位違い・参照版の違いで停止。次は第4節の run 自動往復と C の提出・検査。

### C・第4節（段階01〜04、規則・テスト用プログラム・模擬応答）

`python -m unittest test_runner` は未実装時の import エラーを解消後4件合格。手動パケット、記録再生、利用者指定プログラム、再試行・予算上限を確認。`python -m unittest test_workloop.Deliverables` は初回1失敗8エラー。句点後のモードを読み落としていたため適用範囲の照合を修正。許可、入力固定、検算、差戻し、受領、Markdown export を実装。9件合格。試算130 Ω、差+5 Ω、受領後も WAIT。単独容量400 fF、差+20 fF、模擬受領で DONE。誤った出典・単位・合計、試算表示欠落、無許可実行、AI自己承認、旧成果版の拒否を確認。`python -m unittest` 全49件合格。次は D の関係候補、証拠、独立参照波形。

### D（段階04〜06、規則による提案と模擬受領）

`python -m unittest -v test_relations` の追加時に relations 不在、次に波形が未処理で WAIT のままになることを再現。接続と併用を別に検査、検証目的から子を立ち上げて計算前に予測を固定。誤接続・併用不可・片方なし・管理票なしでは派生なし。正常時は一件で 69.1 / 89.8 / 92.1 / 119.7 ps、逆算108.6 Ω と334.1 fF。波形で70 / 91 / 93 / 96 ps、受信4件とも範囲内、併用誤差約23.7 psで近似を反証。併用120 psの反対例は要求超過・近似支持。10件合格、`python -m unittest` 全59件合格。次は E の訂正通知、親子の依存値追跡、旧許可の無効化、再起動・再送。

### E（段階07〜08、規則・模擬の判断）

`python -m unittest test_resume` は初回4失敗。訂正通知から誤記の置換と測定範囲の維持を照合するように変更。波形に同じ端子名と変更名が出ても容量入力と混同しないよう修正。再送を拒否し、40→48 Ω訂正で旧試算・許可・V単独と併用の予測だけを失効。接続、独立波形、容量、反証履歴は維持。再許可した試算は138 Ω・差−3 Ω、正式版は上限132 Ω・差−6 Ω、模擬受領後 DONE。v3 の23履歴は変更前の合成DBから cases/legacy/v3_synthetic.json に保存し、復元・反復オープン・再開を試験。`python -m unittest` 全65件合格。次は5.2の転用・変形・故障注入、段階ごとの出力保存、実際のAI入力、納品確認。

### 第5節の変形と故障注入

先に cases/EXPECTED.md に期待を定義。`python -m unittest test_variants` は初回に設計値代用で1失敗と、依頼の読込後に試験入力を変更したため版不一致で1エラー。実測依頼と規定の値種別を検査し、試験資料は投入前に変更。11件合格。1段説は170 Ω、境界一致は適合。対象・ID・版・行順・単位・変更名の変形では135 Ω、410 fF。完成径0.18は不足、0.20と0.21は範囲内、設計値だけなら保留。`python -m unittest` 全76件合格。`python mutation_test.py` で故障ごとに元の合格、狙ったアサーション失敗、復元後の合格を3件確認。初回は失敗理由の照合が複数行のため、実際の例外文に合わせて検出条件を訂正。`python acceptance.py --out .work/stages-1` は別プロセスで01〜08全段階合格。次は提案プロトコルと実際のAI試行、記録の整理、クリーンコピーでの最終確認。

### 実際のAIによる試行（既知例、2026-12-21 00:19〜00:26 UTC）

AIが入力を省略・重複・訂正前の値で引用できた4失敗を修正し、引数説明、revise、波形の2点に結びついた diagnose を追加。Codex 自身が段階ごとに next を見て propose に41件の提案を作成。制御側だけが01〜08を追加し、隔離した合成DBで人の操作8件を模擬した。最初の仮称を実測欄に合わせて変更し、図2で1段説を棄却。併用予測を反証し、負荷分布・駆動特性・併用抽出値を切り分ける修正案を両方の親案件へ記録。訂正と現行規定を経て超過の正式表を模擬受領。未見精度・実務精度・原因の確定は未検証。保存先は reports/ai/inputs.jsonl.gz と operations.json。初回再生で出典の列挙順が不定と分かり、処理側の順序を固定。初回の入力は保存したまま、検査した出典の列挙順だけを正規化して `python replay_ai.py --strict` で2回とも41件一致。次は適用範囲の誤判定・更新競合を追加検査し、納品物と手順を新フォルダで確認する。

### 適用範囲と再開に関する追試

`python -m unittest test_integrity` で初回6失敗1エラー。規定の除外文にしか登場しない変更、無効な票、対象名の断片、未処理の親訂正を見落としていた。出力と受領直前の資料確認、親の版の再確認、元の版が戻ったときの再探索、人の対象回答の反映を修正。途中で軸名と識別子が連結した場合の拒否と、検索途中の対象リストの揺れも再現し修正。13件合格、`python -m unittest -v` 94件合格、`python replay_ai.py --strict` 41件一致。次は新しい評価対象を同じ提案経路で試し、操作例・表・検証報告とクリーン展開を確認する。

### 別用途のAI試行（架空の電圧降下）

cases/drop の依頼だけで Codex が仮説を作成。次に資料を2件追加し、原表の測定方向と値種別に合わせて入力を revise。業務専用の分岐を加えず、組立後の実測0.038 Vと29 mVから67 mV、現行上限0.065 V、差−2 mVを検査し、合成DBで1件の模擬受領。入出力は reports/ai/drop/。`python replay_ai.py --case drop --strict` は7件一致。`python -m unittest test_archive` 3件合格。AI自身が合成資料も作成しているため未見評価には使えない。次は成果表の確認性、接続例と手順を整え、クリーンコピーでの最終検証へ。


### 提出前の追加試験

`python -m unittest test_variants test_runner` で、人から1段説が出ていない場合の提案、人の反例の引数、外部プログラムの入出力と許可待ちの扱いを確認した。`python -m unittest test_integrity` の追試で、変更済みの原本と古い参照、試算表の不正な確認文、競合する接続台帳、新しい併用禁止票、受領後の原因提案の5項目を修正した。新規の2フォルダからREADMEの9ブロックを実行し、Python 3.12.14 で106件（50.561秒）、3.15.2 で106件（41.557秒）とも合格した。

### 再評価の追試（2026-12-21 00:50〜00:59 UTC）

`python -m unittest test_resume.Reassessment test_integrity.DependencyIntegrity.test_late_incompatibility_in_different_document_blocks_receipt` で初回4失敗。予測の失効後に再開手段がなく、検証表の作成後に別名の資料で禁止された変更を見落とした。親の受領済み版、測定根拠、接続・併用、予測の影響範囲を検査する `reassess` を追加し、別名の変更通知も再調査。4件と記録再生3件合格。`test_integrity.DependencyIntegrity.test_wave_verifier_rejects_missing_fields_and_changed_restrictions` では1失敗3エラー。留保の改変と値の欠落を検出し、判定を原波形から再計算するよう修正した。追加試験で、既知波形が126 psのとき、訂正後の予測だけ許容内になっても未決を維持し、異なる版の独立波形が127 psなら支持を再検討できた。

既知例のAI試行を同じ合成DBから再開し、Codex が提案42〜48を作成。第5版のD12が転記訂正だけであることを読み、受領済みの138 Ωを使って影響したV・VCだけを再評価。VCは127.103 ps、元の波形は96 ps。残差31.103 psで転記ミスだけでは説明できない。原因候補と識別に必要な観測を更新し、第2版の検証表を1件模擬受領。`test_archive` は延長前の最終状態を参照して1エラー。再生中の失効と再評価後の両方を調べるよう修正し、48件の全入力が一致した。別用途と合わせ、実際の提案55件、合成DB内での模擬操作10件。

`test_resume.Reassessment.test_reassessment_before_first_child_plan_survives_restart` と `test_runner.Providers.test_explicit_replay_of_revised_hypothesis_in_wait` が初回2失敗。初回計画より早い訂正を受けた場合も受領版が揃えば再開できるようにし、明示した待機中の仮説変更を再生可能にした。再実行2件合格。READMEに手順5を追加し全10ブロックを再実行中。

### 第6節の最終確認（2026-12-21 01:03 UTC）

新規の作業先2つで [README](README.md) のPowerShell全10ブロックを順番に実行し、どちらも終了コード0。代替の `--replay` 分岐も別の新規DBで確認。標準ライブラリだけで動作し、Python 29ファイル、合成入力、READMEは配布元と2コピーで一致した。

|最終コマンド|結果|
|---|---|
|`python -m unittest -v`|[3.12.14](reports/tests-312.txt) 113件、72.180秒、[3.15.2](reports/tests-315.txt) 113件、59.898秒。各環境で旧24・新89、失敗とエラーは0件|
|`python acceptance.py`、`python acceptance.py --out practice/stages`|各8段階成功。保存したJSON 8件・表5件と両環境の出力はバイト単位で一致。Windows で `python3.15.exe -B acceptance.py` も確認|
|`python mutation_test.py`|[3件を検出](reports/mutations.json)。元の合格、指定した判定での失敗、復元後の合格を照合|
|`python replay_ai.py --strict`、`python replay_ai.py --case drop --strict`|提案の直前の全入力が48件・7件一致。出典一覧の順序だけを正規化。記録の再生時にモデル呼出しはない|
|`python demo.py --save practice/legacy.sqlite3`|旧版のWAIT・DONE・PLANを維持。旧版の `test_harness.py` と `demo.py` は開始時と同一|

[再評価表](reports/ai/tables/wave-reassessed.md) に訂正後の事後比較と修正案を保存した。人の受領経路は合成試験だけで模擬した。READMEの手順5は、利用者が再評価表を確認できるよう第2版の `REVIEW` までを示す。Codexの試行ではこの表も模擬受領し、抵抗・容量・検証の3案件が `DONE`、併用近似の再利用は不可。

検証に作成した `.work` 内の一時DBと検証用コピーは削除済み。旧版の合成記録と、段階ごとの結果、連続したAI入出力と提案を残した。片付け後のプロジェクト直下で `python3.15.exe -B -m unittest test_archive test_resume.OldDatabase test_resume.Reassessment.test_explicit_reassessment_uses_only_corrected_parent` を実行し、5件合格した。完了判定は [VERIFICATION.md](VERIFICATION.md) を参照。

### GitHub 公開（2026-12-21 UTC）

公開先は [miyokichi/ai-business-harness](https://github.com/miyokichi/ai-business-harness) の `main`。新規リポジトリを作成し、ソース、試験、合成資料、AI試行記録、説明書を公開対象とした。資料のハッシュを再現するため `.gitattributes` で入力例と記録の改行変換を無効にした。練習フォルダ、作業用DB、仮想環境、環境変数ファイルは `.gitignore` で除外する。
