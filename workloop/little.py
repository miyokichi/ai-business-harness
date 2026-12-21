"""Little Agent tool boundary. The runtime needs no access to CLI flags or Python code."""
from contextlib import closing
import json
from pathlib import Path
import re
import stat

from harness import Invalid, open_db, require, string
from . import core, dependencies, inputs, planning, relations, report, research

PLAN_FORM = dict(
    function="守る機能", failure="避ける不具合",
    scope=dict(product="製品の記号のみ", axis="対象列名のみ（記号を含めない）",
               target="その列の識別子のみ", mode="モードを除く名称",
               condition="条件の記号のみ", change="変更案の記号のみ"),
    mechanism="因果の説明", assumptions=["成立の前提"], prediction="定性的な予測",
    falsify="棄却できる観測", query="検索語",
    criterion=dict(quantity="比較する量の名称", kind="実測、設計など（値を付けない）", unit="単位", position="測定位置",
                   comparison="<= または >=", origin="調べたい規定の適用根拠"))
REVISION_FORM = dict(measurements=["同一条件で対象全体を覆う全測定行のrefを列挙"],
                     operation="単一測定なら single、重ならない部分の和なら sum",
                     mechanism="対象全体と内訳の関係を数値なしで説明", prediction="検証可能な定性的予測")
READING = re.compile(r"(?<![a-zA-Z0-9_])(\d+(?:\.\d+)?)\s*("
                     + "|".join(re.escape(unit) for unit in inputs.SCALES) + r")(?![a-zA-Z])")
STEP_FIELDS = ("work_id", "expected_rev", "action", "question", "reason", "args")
CHECK_SUGGESTIONS = {
    "source": ("旧版や出典の転記違い", "採用行と適用根拠", "原本の版・行・内容", "COLLECT"),
    "arithmetic": ("換算や符号の誤り", "評価量と余裕", "元の値からの独立検算", "EXECUTE"),
    "coverage": ("対象の一部欠落や重複", "入力の内訳", "依頼の範囲と資料の全行", "PLAN"),
    "conditions": ("対象や条件の混同", "測定と比較条件", "依頼と規定の適用条件", "COLLECT"),
    "disclosure": ("試算や制限事項の表示漏れ", "成果表の表示", "適用版と許可の有無", "VERIFY"),
    "waveform": ("通過区間の取り違え", "到達時間", "参照波形の隣接点", "VERIFY"),
}


def _scope_hint(goal):
    """Lexical hints only. Preserve ambiguity and require the agent to choose its scope."""
    code = r"([A-Za-z0-9][A-Za-z0-9_.+-]*)"
    patterns = {"product": r"製品\s*" + code, "mode": r"([一-龥々ァ-ヶA-Za-z0-9]+)モード",
                "condition": r"条件\s*" + code, "change": r"変更案\s*" + code}
    candidates = {}
    for key, pattern in patterns.items():
        matches = set(re.findall(pattern, goal))
        candidates[key] = matches.pop() if len(matches) == 1 else None
    # A heading can contain a ticket number independent of the work's subject.
    body = "\n".join(line for line in goal.splitlines() if not line.lstrip().startswith("#"))
    pairs = set(re.findall(r"([一-龥々ァ-ヶ]+)[ \t　]+" + code, body))
    candidates["axis"], candidates["target"] = pairs.pop() if len(pairs) == 1 else (None, None)
    return candidates


def _plan_help(goal):
    return ("依頼から抽出した scope の候補を確認し、必要なら直して記入してください。"
            + json.dumps(_scope_hint(goal), ensure_ascii=False, separators=(",", ":"))
            + "。実測なら criterion.kind は「実測」。function, failure を具体化し全項目を送信。")


def _refs(ctx):
    # The short labels are local to one work revision. Persist full evidence IDs.
    return {f"S{i}": row for i, row in enumerate(ctx["observations"], 1)}


def _resolve(rows, ref):
    require(isinstance(ref, str), "ref は文字列です")
    if ref in rows:
        return rows[ref]
    for row in rows.values():
        if row["ref"] == ref:
            return row
    raise Invalid("現在の資料欄の ref を指定してください")


def _scope(raw):
    """Remove explicit Japanese column prefixes, without supplying omitted IDs."""
    planning.fields(raw, planning.DIMENSIONS)
    scope = dict(raw)
    for key in scope:
        require(scope[key] is None or isinstance(scope[key], str), "scope は文字列または null のみです")
    for key, prefix in (("product", "製品"), ("change", "変更案"), ("condition", "条件")):
        if scope[key]:
            scope[key] = scope[key].removeprefix(prefix).strip()
    if scope["mode"]:
        scope["mode"] = scope["mode"].removesuffix("モード").strip()
    return scope


def _criterion(raw):
    if raw["kind"] is None:
        return raw
    kind = string(raw, "kind")
    return dict(raw, kind={"実測値": "実測", "設計値": "設計"}.get(kind, kind))


def _first_plan(args, event):
    planning.fields(args, PLAN_FORM)
    planning.fields(args["criterion"], PLAN_FORM["criterion"])
    scope = _scope(args["scope"])
    for key in ("function", "failure", "mechanism", "prediction", "falsify", "query"):
        require(args[key] != PLAN_FORM[key], f"{key} は書式の見本を写さず依頼に即して具体化してください")
    change = scope["change"]
    question = dict(question=event["question"], query=args["query"], impact=10, distinguishes=10, cost=1)
    return dict(
        scope=scope, purpose=dict(function=args["function"], failure=args["failure"],
            change=change or "変更範囲は未確定", fixed=args["assumptions"],
            deliverable="依頼範囲の根拠、比較結果、未決点を示す表",
            completion="原資料の照合と独立検算を経て担当者が対象版の表を受領する"),
        model=dict(mechanism=args["mechanism"], assumptions=args["assumptions"],
                   prediction=args["prediction"], falsify=args["falsify"], inputs=[]),
        criterion=dict(_criterion(args["criterion"]), authority="rule", threshold=None), questions=[question])


def _revise(ctx, args, rows, refs):
    """Turn the model's choice of rows into checked input descriptors, never literal values."""
    planning.fields(args, ("measurements", "mechanism", "prediction"),
                    ("operation", "assumptions", "falsify", "criterion", "scope"))
    selected = args["measurements"]
    planning.words(selected, "measurements")
    original = ctx["plan"]
    scope = _scope(args.get("scope", ctx["scope"]))
    require(all(scope.values()), "対象未確定。依頼と測定表の列から特定できれば args.scope に "
            "product, axis, target, mode, condition, change をすべて指定。特定できなければ保留してください")
    criterion = original["criterion"]
    if "criterion" in args:
        planning.fields(args["criterion"], (), PLAN_FORM["criterion"])
        criterion = _criterion(dict(criterion, **args["criterion"]))
    for key in ("unit", "quantity", "kind", "position"):
        string(criterion, key)
    terms = []
    for ref in selected:
        row = _resolve(rows, ref)
        columns = row["columns"]
        label = columns.get("項目") or columns.get("ラベル")
        require(label and columns.get("値種別"), "測定項目のあるCSV行を選択してください")
        require(all(label not in item["labels"] for item in terms), "採用した測定項目が重複しています")
        term = dict(key=f"term{len(terms)+1}", labels=[label], kind=criterion["kind"],
                    position=columns.get("測定位置") or columns.get("備考") or label,
                    coverage="series" if inputs.stage_count(row) else "direct")
        item, why = inputs.measurement(row, term, scope, criterion)
        require(item, f"{ref} を採用できません。{why}")
        terms.append(term)
        if row["ref"] not in refs:
            refs.append(row["ref"])
    missing = list(research.uncovered(rows.values(), scope, criterion, terms))
    require(not missing, "対象の一部分しか選ばれていません。同一条件の " + "、".join(missing[:6]) +
            " も確認し、対象全体を覆う全行の ref で revise を再提案してください。判定は保留です")
    operation = args.get("operation", "single" if len(terms) == 1 else None)
    require(operation == ("single" if len(terms) == 1 else "sum"),
            "計算方法を確認してください。単一の測定なら operation は single。重ならない内訳を合算できる"
            "根拠があれば sum。それ以外の計算は保留してください")
    model = dict(original["model"], inputs=terms, operation=operation)
    for k in ("mechanism", "prediction", "assumptions", "falsify"):
        if k in args:
            model[k] = args[k]
    return dict(purpose=ctx["purpose"], scope=scope, model=model, criterion=criterion,
                questions=ctx["questions"])


def _check_narrative(ctx, model, refs):
    """Only allow a labeled rule value if independently matched to one current rule."""
    strings = [model.get(k) for k in ("mechanism", "prediction", "falsify")]
    if isinstance(model.get("assumptions"), list):
        strings.extend(model["assumptions"])
    rules = None
    for text in strings:
        if not isinstance(text, str):
            continue
        for mention in READING.finditer(text):
            prefix = text[:mention.start()]
            if (ctx and re.search(r"(上限|下限|規定値|閾値|基準値)[はのが （(=：:]*$", prefix)):
                if rules is None:
                    rules = [r for row in ctx["observations"] if (r := inputs.limit(row, ctx))
                             and r["kind"] == "limit"]
                if len(rules) == 1:
                    rule = rules[0]
                    if inputs.convert(*mention.groups(), rule["unit"]) == rule["value"]:
                        if rule["ref"] not in refs:
                            refs.append(rule["ref"])
                        continue
            raise Invalid(f"仮説欄の「{mention[0]}」を照合できません。測定行は ref で指定し、"
                          "因果・前提・予測・反証条件を数値なしで書き直してください。判定は検証後です")


def _relation(ctx, args, refs):
    template = ctx["arguments"]["relate"]
    planning.fields(args, template)
    for key in ("mechanism", "assumptions", "alternative", "prediction", "falsify", "test"):
        require(args[key] != template[key], f"{key} が記入例です。両方の変更が共通の機能に及ぼす"
                "影響を具体化してください。評価する量と反証する観測は受信要求から考えてください")
    if args["method"] == "first_order_rc":
        timing = r"時刻|時間|遅延|遅れ|早ま|波形|応答|到達|立ち?上が?り|充放電|速度|[pn]s\b|delay|timing|crossing"
        for key in ("prediction", "test"):
            require(re.search(timing, string(args, key), re.IGNORECASE),
                    f"first_order_rc の {key} には到達時間の予測と独立波形での検証方法が必要です。"
                    "抵抗または容量だけの評価では近似の適否を検証できません")
    peer = next((p for p in ctx["related_cases"] if p["id"] == args["peer"]), None)
    require(peer and peer["id"] in ctx["consider"], "consider にある相手の id を指定してください")
    r, c = (ctx, peer) if ctx["result"]["unit"] == "Ω" else (peer, ctx)
    proof, missing = relations.evidence(ctx["observations"], r["scope"], c["scope"])
    if not missing:
        needed = {proof[k]["source"]["ref"] for k in ("connection", "compatibility")}
        require(needed <= set(refs), "接続を記した節と変更の併用可否を定める節の両方を調べ、"
                "その2つの ref を evidence_refs に入れてください。見出しだけの行は使えません")
        ticket = next(o["text"] for o in ctx["observations"]
                      if o["ref"] == proof["compatibility"]["source"]["ref"])
        if "未確認" in ticket:
            planning.words(args["assumptions"], "成立条件")
            require(not any(re.search(r"(保証|確認済み?|証明)(する|される|した)?[。.]?$", a.strip())
                            for a in args["assumptions"]),
                    "変更管理資料に未確認事項があります。裏付けのある事実と検証が必要な仮定を区別してください")


def to_event(ctx, proposal):
    """Accept native one-step JSON or the smaller first-plan and measured-revision forms."""
    planning.fields(proposal, STEP_FIELDS, ("evidence_refs",))
    require(proposal["work_id"] == ctx["id"], "対象の案件IDを確認してください")
    require(type(proposal["expected_rev"]) is int and proposal["expected_rev"] == ctx["rev"],
            "案件版が古いか再送です。最新の rev を確認してください")
    action, args = proposal["action"], proposal["args"]
    require(isinstance(action, str) and action in core.AI_ACTIONS and action in ctx["available"],
            "AIに許可されていない操作または現在の状態で選べない操作です")
    require(isinstance(args, dict), "args にはJSONオブジェクトを指定してください")
    if action in ("revise", "relate", "diagnose") and "evidence_refs" in args and "evidence_refs" not in proposal:
        args = dict(args)
        proposal = dict(proposal, evidence_refs=args.pop("evidence_refs"))
    rows = _refs(ctx)
    cited = proposal.get("evidence_refs", [])
    planning.words(cited, "evidence_refs", empty=True)
    refs = [_resolve(rows, ref)["ref"] for ref in cited]
    narrative_context = None
    if action == "plan" and "model" not in args:
        args = _first_plan(args, proposal)
    elif action == "search":
        # The skill presents a catalog sweep by default. Explicit text searches
        # remain partial until the agent follows with a catalog pass.
        args = {"via": "catalog", **args}
        if args == {"via": "catalog"}:
            args = dict(args, query=proposal["question"])
        require("query" in args and set(args) <= {"query", "via"} and
                args.get("via", "text") in ("text", "catalog"),
                'search の args は {"query":"調べる語","via":"catalog"} または '
                '{"query":"調べる語","via":"text"}。ファイル指定など他のキーは削除してください')
    elif action == "revise":
        if "measurements" in args:
            if isinstance(args.get("criterion"), dict):
                original = ctx["plan"]["criterion"]
                override = dict(args["criterion"])
                for k in ("authority", "threshold"):
                    if k in override and override[k] == original[k]:
                        del override[k]
                args = dict(args, criterion=override)
            args = _revise(ctx, args, rows, refs)
            narrative_context = dict(ctx, scope=args["scope"], plan=dict(criterion=args["criterion"]))
        require(refs, "仮説の修正には根拠の ref が必要です")
    elif action in ("execute", "verify"):
        require(not args, f"{action} の入力は固定済みです。args に必ず空オブジェクト {{}} を指定し、"
                "measurements や checks は含めないでください。")
    elif action == "relate":
        _relation(ctx, args, refs)
    elif action == "diagnose":
        require("change" in args and "direction" in args,
                "args.change と args.direction が必要です。観測が予測より早ければ earlier、遅ければ later")
        planning.words(args.get("observations"), "次に実施する観測")
        require(not any(READING.search(s) for s in args["observations"]),
                "observations は原因候補を区別する新しい測定の提案を数値なしで記入してください。"
                "既存の観測点は evidence_refs に指定します")
    elif action == "fit" and "claims" in args:
        require(isinstance(args["claims"], list), "claims は配列です")
        claims = []
        for claim in args["claims"]:
            require(isinstance(claim, dict), "claims の各項目を確認してください")
            claims.append(dict(claim, ref=_resolve(rows, claim.get("ref"))["ref"]))
        args = dict(args, claims=claims)
    if action in ("plan", "revise") and isinstance(args.get("model"), dict):
        _check_narrative(narrative_context, args["model"], refs)
    event = dict(proposal, args=args, evidence_refs=refs)
    core.validate(event, False)
    return event


def packet(ctx, page=1):
    """Bound the document window, expose source positions, retain full records in SQLite."""
    require(type(page) is int and page > 0, "page は1以上の整数です")
    out = {k: ctx[k] for k in ("rev", "state", "goal", "available", "pending", "human_only",
                              "scope", "plan", "consider", "parent_updates", "sensitivity",
                              "stale_predictions", "hold", "trial_offer", "edition", "last_error")
           if ctx.get(k) is not None}
    out["work_id"] = ctx["id"]
    out["files_to_search"] = [name for name, sha in ctx["inventory"].items()
                              if ctx["documents"].get(name) != sha]
    out["last_search"] = [{k: s[k] for k in ("via", "query")} for s in ctx["searches"][-2:]]
    if ctx.get("hypotheses"):
        out["alternatives"] = [h for h in ctx["hypotheses"] if h["kind"] not in ("model", "criterion")]
    if ctx.get("related_cases"):
        out["related_cases"] = ctx["related_cases"]
    for k in ("relations", "feedback", "new_span", "notes"):
        if ctx.get(k):
            out[k] = ctx[k]
    if ctx.get("upper"):
        out["upper"] = {k: v for k, v in ctx["upper"].items()
                        if k in ("scope", "mechanism", "assumptions", "prediction", "falsify",
                                 "predictions", "spec", "status", "assessments", "diagnoses")}
    current = not out["files_to_search"] and not ctx.get("stale") and ctx["documents"] == ctx["inventory"]
    if ctx.get("result") and current and ctx.get("verification", {}).get("passed") and (
            ctx["state"] in ("REVIEW", "DONE", "WAIT")):
        out["result"] = {k: v for k, v in ctx["result"].items()
                         if k not in ("rows", "rejected", "signature", "spec", "assumptions")}
        out["verified"] = True
    if ctx.get("accepted") and out.get("verified"):
        out["accepted"] = ctx["accepted"]["artifact"]
    if current and ctx.get("candidate") and "terms" in ctx["candidate"]:
        candidate = ctx["candidate"]
        out["calculation"] = {k: candidate[k] for k in ("terms", "limit", "comparison", "unit", "mode")}
    available = ctx["available"]
    forms = {k: ctx["arguments"][k] for k in available if k not in ("hypothesis", "revise", "fit")}
    if "plan" in available:
        forms["plan"] = dict(PLAN_FORM, scope=_scope_hint(ctx["goal"]))
        out["plan_help"] = _plan_help(ctx["goal"])
    if "search" in available:
        forms["search"] = dict(query="仮説の検証に必要な語を空白区切りで記入", via="catalog")
        out["search_help"] = "via は text でキーワード検索、catalog（既定）で未読資料全体を調査。ファイル指定は不要。"
    if "fit" in available:
        forms["fit"] = {}
        if out["files_to_search"]:
            out["survey"] = '未精査の資料あり。fit の前に search を via="catalog" で実行してください。'
    if "revise" in available and not ctx["parents"]:
        forms["revise"] = dict(REVISION_FORM)
        if not all(ctx["scope"].values()):
            forms["revise"]["scope"] = ctx["scope"]
        out["revision_help"] = ("同じ条件の測定位置をすべて確認し、各部分を網羅する。"
                                "mechanism は対象全体を求める方法、prediction はそれを別の観測で試す予測。"
                                "根拠のない改善や変更前との差を断定しない。"
                                "evidence_refs は args と同じ階層。未検証の判定は禁止。")
    if "hypothesis" in available:
        forms["hypothesis"] = ctx["arguments"]["hypothesis"]
    if "prepare" in available:
        checks = []
        for item in forms["prepare"]["checks"]:
            name = item["method"]
            risk, target, against, on_fail = CHECK_SUGGESTIONS[name]
            checks.append(dict(method=name, risk=risk, target=target, against=against, on_fail=on_fail))
        forms["prepare"] = dict(checks=checks)
        out["prepare_help"] = "検査候補を確認し、この案件に必要な検査対象や照合先に調整してください。"
    if "relate" in available:
        out["relation_help"] = ("consider から相手を選び、related_cases の id と rev を peer と peer_rev に指定。"
                                "first_order_rc は受信側の到達時間を予測する近似です。単独の配分比較と分け、"
                                "両変更時の時間について機構、予測、反証条件、独立検証の方法を書いてください。"
                                "併用の許可から個別値の維持を推定しない。未確認事項は仮定と明示する。"
                                "接続の裏付けと変更の併用可否を記した本文の ref を evidence_refs に指定。")
    if "diagnose" in available:
        aliases = {row["ref"]: alias for alias, row in _refs(ctx).items()}
        forms["diagnose"] = dict(forms["diagnose"], change="反証された変更記号",
                                  direction="実際の到達が予測より早ければ earlier、遅ければ later")
        out["diagnosis_help"] = ("result.timing の within_tolerance が false の条件を調査し、"
                                 "通過前後の2点の ref を evidence_refs に含める。原因は未検証の仮説。"
                                 "observations は未実施の追加実験を数値なしで提案する。")
        out["brackets"] = {label: [dict(row=o["row"], ref=aliases[o["ref"]]) for o in item["bracket"]]
                           for label, item in ctx["observed"].items()}
    out["args_for_action"] = forms
    if not out.get("verified"):
        out["notice"] = "未確定。検証済みの成果表を得るまで判定せず、保留点や必要な調査を伝えてください。"
    if "verify" in available:
        out["next"] = "独立検証が必要です。必ず business_step の action=verify、args={} を実行してください。"
    elif "execute" in available:
        out["next"] = "business_step の action=execute、args={} で計算し、続けて verify を実行してください。"
    elif out.get("verified") and ctx["state"] == "REVIEW":
        out["next"] = "business_report を取得して結果を伝え、受領を待ってください。"
    pages, used = [[]], 0
    latest = set(ctx["searches"][-1]["found"]) if ctx["searches"] else set()
    for alias, row in sorted(_refs(ctx).items(), key=lambda pair: pair[1]["ref"] not in latest):
        item = {k: row[k] for k in ("path", "line", "doc", "version", "row")}
        if row["columns"]:
            item["columns"] = row["columns"]
        else:
            item["text"] = row["text"]
        size = len(json.dumps(item, ensure_ascii=False))
        if pages[-1] and used + size > 4800:
            pages.append([])
            used = 0
        require(size <= 16000, "1行または1節が長過ぎます。資料を小さな節・行に分けてください")
        pages[-1].append(dict(item, ref=alias))
        used += size
    require(page <= len(pages), "資料のページ番号を確認してください")
    out.update(page=page, pages=len(pages), observations=pages[page-1])
    return out


def _inside(root, name, folder=False):
    path = root / name
    if path.exists() or path.is_symlink():
        st = path.lstat()
        require(not stat.S_ISLNK(st.st_mode) and not (
            getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            and path.resolve() == path and
            (stat.S_ISDIR(st.st_mode) if folder else stat.S_ISREG(st.st_mode) and st.st_nlink == 1),
            "リンクを含まない専用の作業先を指定してください")
    return path


def dispatch(tool, workspace, args):
    """No model-controlled paths to the database, providers or human actions."""
    require(tool in ("business_start", "business_state", "business_report", "business_step"),
            "未対応のツールです")
    require(isinstance(args, dict), "arguments が不正です")
    root = Path(workspace).resolve(strict=True)
    require(root.is_dir(), "作業フォルダがありません")
    inbox = _inside(root, "inbox", True)
    path = _inside(root, "work.sqlite3")
    for ext in ("-wal", "-journal", "-shm"):
        _inside(root, path.name + ext)
    if tool == "business_start":
        planning.fields(args, ("work_id",), ("request", "request_file"))
        inbox.mkdir(exist_ok=True)
    elif not path.is_file():
        if tool == "business_state" and not args:
            return {"cases": []}
        raise Invalid("案件がありません。business_start で開始してください")
    with closing(open_db(path)) as db:
        if tool == "business_state" and not args:
            items = [json.loads(r[0]) for r in db.execute("SELECT body FROM items ORDER BY id")]
            return dict(cases=[{k: w[k] for k in ("id", "state", "rev")} for w in items
                               if w.get("workflow") == core.WORKFLOW and w.get("inbox") == str(inbox)])
        wid = string(args, "work_id")
        if tool == "business_start":
            for key in ("request", "request_file"):
                if key in args:
                    string(args, key)
            core.new_case(db, wid, args.get("request"), inbox,
                          request_file=args.get("request_file"), provider="little_agent")
        w = core.get(db, wid)
        require(w["inbox"] == str(inbox), "別の受信先の案件は使用できません")
        for key in w["parents"]:
            require(core.get(db, key)["inbox"] == str(inbox), "親案件の受信先が違います")
        if tool == "business_report":
            planning.fields(args, ("work_id",))
            dependencies.require_current(db, w)
            require(w["state"] != "VERIFY", "検証が未実施です。business_step で action=verify、args={} を実行してください")
            return {"work_id": wid, "rev": w["rev"], "markdown": report.export(w)}
        if tool == "business_state":
            planning.fields(args, ("work_id",), ("page",))
        if tool == "business_step":
            try:
                event = to_event(core.context(db, wid), args)
                applied = core.propose(db, event, provider="little_agent")
            except Invalid as exc:
                if args.get("action") == "plan" and w["state"] == "PLAN":
                    raise Invalid(f"{exc}。{_plan_help(w['goal'])}") from exc
                raise
            # The write has committed. A failed subsequent read must not look
            # like a failed operation that can be submitted again.
            try:
                out = packet(core.context(db, wid))
                if event["action"] == "revise" and "fit" in out["available"] and not out["files_to_search"]:
                    out["next"] = "仮説修正を保存済み。まだ照合していません。fit を args={} で実施してください。"
                if event["action"] in ("revise", "fit", "prepare", "execute", "verify"):
                    out.pop("observations", None)
                    out["documents_via"] = "business_state"
                return out
            except (OSError, ValueError):
                return {"work_id": wid, "rev": applied["rev"], "state": applied["state"],
                        "applied": True, "notice": "保存済み。資料を確認し business_state で再開してください"}
        return packet(core.context(db, wid), args.get("page", 1))
