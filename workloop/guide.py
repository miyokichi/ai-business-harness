"""Optional offline heuristics. These suggestions are NOT model inference."""
import re


def extract(text, pattern):
    match = re.search(pattern, text)
    return match.group(1).strip() if match else None


def proposed_scope(text):
    axis, target = None, None
    ident = r"\s*([A-Za-z0-9_][A-Za-z0-9_.-]*)"
    for label in ("経路", "端子", "対象", "部位", "部品"):
        value = extract(text, label + ident)
        if value:
            axis, target = label, value
            break
    return dict(product=extract(text, "製品" + ident), axis=axis, target=target,
                change=extract(text, "変更案" + ident),
                condition=extract(text, "条件" + ident),
                mode=extract(text, r"(読出し|待機|書込み|読取|通常|試験|[A-Za-z0-9_-]+)モード"))


def question(text, query, impact=10, distinction=8, cost=1):
    return dict(question=text, query=query, impact=impact, distinguishes=distinction, cost=cost)


def term(key, label, kind, position, coverage="direct"):
    return dict(key=key, labels=[label], kind=kind, position=position, coverage=coverage)


def draft(text):
    scope = proposed_scope(text)
    if "抵抗" in text:
        quantity, unit, compare, kind = "抵抗", "Ω", "<=", "実測"
        function, failure = "受信点までの信号伝達", "経路の直列抵抗増加で配分を超え、信号到達が遅れる"
        mechanism = "変更区間とそれ以外に同じ電流が流れるなら、区間両端の抵抗の和が経路抵抗となる"
        inputs = [term("rest", "その他の直列抵抗", kind, "変更区間外"),
                  term("segment", "Via抵抗", kind, "変更区間の両端", "series")]
        fixed = ["接続と負荷容量が不変", "並列分岐がない", "測定欄は変更区間全体を覆うと仮定"]
        predict = "区間抵抗の増加分だけ経路抵抗が増える"
        falsify = "測定端子が区間の一部だけを覆う、または独立な全経路測定が和に一致しない"
        position = "経路全体"
        queue = [question("評価欄の端子は直列区間全体を覆うか", "計測法 端子 抵抗", distinction=10),
                 question("変更区間を除いた内訳と実測の条件は一致するか", "実測 区間")]
    elif "容量" in text:
        quantity, unit, compare, kind = "負荷容量", "fF", "<=", "抽出値"
        function, failure = "受信点の充放電", "負荷増加で信号が時間内に確定しない"
        mechanism = "同じ端子から見える配線と入力の並列負荷を合算する"
        inputs = [term("wire", "配線分", kind, "受信端子"), term("input", "入力分", kind, "受信端子")]
        fixed = ["経路抵抗と駆動条件が一定", "配線と入力に重複なし"]
        predict = "合計容量の増分で充放電時間が伸び得る"
        falsify = "別端子や二重計上、または独立な合計抽出と不一致"
        position = "端子合計"
        queue = [question("同一端子で入力分と配線分が揃うか", "配線分 入力分 端子合計")]
    elif "径" in text:
        quantity, unit, compare, kind = "径", "µm", ">=" if "以下" not in text else "<=", "実測"
        function, failure = "形成後の導通", "完成径の不足で導通の余裕を失う"
        mechanism = "実際の導体断面は完成した径に依存する。設計径からの変動を切り分ける"
        inputs = [term("diameter", "完成径", kind, "完成後")]
        inputs[0]["labels"].extend(["Via径", "実測径", "完成Via径"])
        fixed = ["完成後の同一部位・測定工程"]
        predict = "加工で細くなれば設計径が十分でも完成径が規格外になり得る"
        falsify = "対象や工程の異なる径、または同一部位の再測定と不一致"
        position = "完成後"
        queue = [question("完成後の実測径か、設計径か", "径 実測")]
    else:
        quantity = unit = compare = kind = position = None
        function, failure = "依頼対象の機能", "判断に必要な範囲を取り違えて誤判定する"
        mechanism, inputs, fixed = "変更点と機能の対応は未確定。観測から因果を絞り込む", [], []
        predict, falsify = "変更が作用する範囲だけ観測に差が出る", "変更前後の同条件の観測で差が出ない"
        queue = [question("どの量をどの条件で観測できるか", "測定 規定")]
    queue.append(question("対象と変更に適用できる現行規定と比較方向は何か", "現行 配分 規定", distinction=9))
    return dict(
        scope=scope,
        purpose=dict(function=function, failure=failure, change=scope["change"] or "変更内容は依頼を再確認",
                     fixed=fixed, deliverable="採否の理由と根拠位置、値、差と留保を示す表",
                     completion="現行条件で照合・独立検算後に依頼者が当該版の表を受領"),
        model=dict(mechanism=mechanism, inputs=inputs, assumptions=fixed, prediction=predict, falsify=falsify),
        criterion=dict(quantity=quantity, position=position, kind=kind, unit=unit, comparison=compare,
                       authority="rule", origin="対象と変更に適用される現行規定を調べる", threshold=None),
        questions=queue)


def action(ctx, name, args, question, reason, refs=()):
    return dict(work_id=ctx["id"], expected_rev=ctx["rev"], action=name, args=args,
                question=question, reason=reason, evidence_refs=list(refs))


def suggest(ctx):
    if "plan" in ctx["available"]:
        answers = [n["note"] for n in ctx["notes"] if n["by"] == "human" and not n.get("hypothesis")]
        initial = timing_draft(ctx["upper"]) if "upper" in ctx else draft("\n".join(answers + [ctx["goal"]]))
        return action(ctx, "plan", initial, "どの機能がどの変更で失われ得るか",
                      "先に成立の仕組みと規定の候補を分け、観測で反証できるようにする")
    if "relate" in ctx["available"]:
        other = next(p for p in ctx["related_cases"] if p["id"] in ctx["consider"])
        proposal = dict(peer=other["id"], peer_rev=other["rev"], method="first_order_rc",
                        mechanism="経路抵抗と負荷容量は共通の充放電時間に作用し得る",
                        assumptions=["集中定数の一次RC", "独立に得た値が併用時も不変"],
                        alternative="駆動素子の非線形性や分布定数、併用時の再抽出値が支配する可能性",
                        prediction="RとCがともに増せば単独変更より受信が遅れる",
                        falsify="同じ受信点の初回到達時間が予測の許容誤差を超える",
                        test="全変更条件の参照波形の初回通過を補間し、要求と近似を独立判定")
        return action(ctx, "relate", proposal, "他方が固定していた前提が変わり、同じ受信点に作用するか",
                      "相手の条件と台帳、併用許可、上位要求を照合し、独立測定が必要か判断する")
    if ctx.get("new_span") and ctx["state"] == "WAIT" and "search" not in ctx["available"]:
        narrowed = ctx["new_span"]
        method = narrowed["method"]
        return action(ctx, "hypothesis",
                      dict(target=narrowed["hypothesis"], interpretation="one",
                           note=f"{method['position']}の1段分を同一仕様の{method['stages']}段に適用する",
                           falsify="端子図と異なる測定範囲、または段ごとの仕様差が確認された場合"),
                      "測定範囲の反証を受けて1段の値から再構成できるか", method["reason"],
                      [narrowed["row"], method["ref"]])
    if "search" in ctx["available"]:
        tried = set()
        for search in reversed(ctx["searches"]):
            if search["manifest"] != ctx["manifest"] or search["hypotheses"] != len(ctx["hypotheses"]):
                break
            tried.add(search["via"])
        if "text" not in tried:
            q = ctx["questions"][0]
            return action(ctx, "search", dict(query=q["query"], via="text"), q["question"],
                          "結論への影響と識別力が高く、少ない手間で確認できるものから探す")
        if "catalog" not in tried:
            return action(ctx, "search", dict(query="未読の版と別表記", via="catalog"),
                          "用語検索で漏れた裏付けや反例がないか", "資料一覧から未確認の版を照合する")
    if "fit" in ctx["available"]:
        return action(ctx, "fit", {}, "仮説を識別できる観測と規定は揃ったか",
                      "単位、範囲、版を照合し、解釈による差を確かめる")
    if "prepare" in ctx["available"]:
        return action(ctx, "prepare", {"checks": checks(ctx)}, "誤った結果をどう検出するか",
                      "入力と適用範囲、予定する検査を計算前に固定する")
    if "execute" in ctx["available"]:
        return action(ctx, "execute", {}, "採用した入力から得られる差は何か", "固定した版に対し許可された計算を行う")
    if "verify" in ctx["available"]:
        return action(ctx, "verify", {}, "成果に誤りや制限の記載漏れがないか", "検証計画を実行し独立に照合する")
    return None


def checks(ctx):
    c = ctx["candidate"]
    fields = "・".join(c.get("terms") or c.get("samples"))
    quantity = ctx["plan"]["criterion"]["quantity"]
    rows = [
        ("source", "資料の版や測定位置の取り違え", fields, "採用した原文と列", "COLLECT"),
        ("coverage", "対象の不足や重複", fields, "必要な入力一覧と比較条件", "EXECUTE"),
        ("arithmetic", "倍率や差の符号の誤り", quantity, "元の値を分数で再計算", "EXECUTE"),
        ("conditions", "対象違い・単位の混入", c["unit"], "依頼範囲と原資料の単位", "COLLECT"),
        ("disclosure", "適用範囲を超えた判定", c["mode"], "規定の由来と許可した用途", "EXECUTE")]
    if "upper" in ctx:
        rows[2] = ("arithmetic", "時定数や誤差の計算違い", quantity, "対数式および実測との差", "EXECUTE")
        rows.append(("waveform", "初回通過の取り違え", fields, "隣接サンプルの線形補間", "COLLECT"))
    return [dict(method=k, risk=r, target=t, against=a, on_fail=f) for k, r, t, a, f in rows]


def timing_draft(upper):
    return dict(scope=upper["scope"],
                purpose=dict(failure="受信が期限に間に合わない", function="受信点での信号確定",
                             change=upper["scope"]["change"], fixed=upper["assumptions"],
                             deliverable="条件別の到達時間、要求差とモデル誤差",
                             completion="独立波形を照合し、仮説を更新して依頼者が表を確認"),
                model=dict(mechanism=upper["mechanism"], inputs=[term("wave", "参照波形", "観測", "端子")],
                           prediction=upper["prediction"], falsify=upper["falsify"],
                           assumptions=upper["assumptions"]),
                criterion=dict(quantity="初回到達時間", unit="ps", position=upper["scope"]["target"],
                               kind="観測", comparison="<=", authority="rule", threshold=None,
                               origin="受信時間仕様と近似許容誤差を別々に適用"),
                questions=[question("全条件の独立波形はあるか", "参照波形 時刻 電圧")])
