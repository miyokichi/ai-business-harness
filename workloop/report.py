"""Produce a reviewable Markdown table from the checked snapshot, without new inputs."""
from decimal import Decimal
from harness import require

LABELS = {"source": "原文と版", "coverage": "対象の網羅", "arithmetic": "独立検算",
          "conditions": "条件と単位", "disclosure": "用途と留保", "waveform": "波形の再補間"}


def cell(value):
    safe = str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").replace("<", "&lt;")
    return safe.replace("[", "\\[").replace("\r", " ")


def where(item):
    version = f"第{item['version']}版"
    label = item["row"] if version in item["row"] else f"{item['doc']} {version} {item['row']}"
    return f"{label}（{item['path']} {item['line']}行目・{item['column']}）"


def export(w):
    require(w.get("result") and w.get("verification", {}).get("passed")
            and w["state"] in ("REVIEW", "DONE", "WAIT"), "現行の検査済み成果物がありません")
    result = w["result"]
    s = w["scope"]
    title = f"# {cell(s['target'])} の{cell(w['plan']['criterion']['quantity'])}　{w['id']} r{result['artifact']}"
    out = [title, "", "**" + result["notice"] + "**", "",
           cell(f"製品{s['product']}　{s['axis']}{s['target']}　{s['mode']}モード　条件{s['condition']}　"
                f"変更{s['change']}　前提 b{result['basis']}"), ""]
    if "timing" in result:
        return timing(w, out)
    total = result["total"]
    signed = f"{Decimal(result['margin']):+f}"
    rule = "上限" if result["comparison"] == "<=" else "下限"
    if result["mode"] == "trial":
        rule = "参考" + rule
    unit = result["unit"]
    out.extend([f"|評価値|{rule}|余裕|今回の比較|正式評価|",
                "|---:|---:|---:|---|---|",
                f"|{total} {unit}|{result['limit']} {unit}|{signed} {unit}|"
                f"{result['verdict']}|{result['formal_verdict'] or '保留'}|", "",
                "## 入力と出典", "",
                "|項目|原値|種別|位置|換算後|倍率|出典|", "|---|---:|---|---|---:|---:|---|"])
    for r in result["rows"]:
        kind = {"reference": "参考規定", "limit": "現行規定"}.get(r["kind"], r["kind"])
        vals = [r.get("label", rule), r["raw"] + " " + r["raw_unit"], kind,
                r["position"], r["value"] + " " + r["unit"], r.get("multiplier", "—"), where(r)]
        out.append("|" + "|".join(map(cell, vals)) + "|")
    for row in result["rows"]:
        if row.get("replaces"):
            old = next(o for o in w["observations"] if o["ref"] == row["replaces"])
            out += ["", "転記訂正　" + cell(where(dict(old, column="値"))) +
                    f" の旧値 {cell(old['columns']['値'])} {cell(old['columns']['単位'])} を置換。"]
    if method := result.get("method"):
        out += ["", cell(method["reason"]) + "　" + cell(where(method))]
    operation = w["plan"]["model"].get("operation")
    if operation:
        out.extend(["", "## 計算に使った業務モデル", ""])
        terms = [cell(r["label"]) for r in result["rows"] if r.get("label")]
        method = "同じ単位に換算して合計" if operation == "sum" else "単一の測定項目を使用"
        out += [f"- {result['adopted'][0]}　{'、'.join(terms)}。{method}。倍率は入力表の通り。",
                f"- {result['adopted'][1]}　表の{rule}と比較。",
                "- AIの因果説明と事前の予測は未検証。計算に用いた入力と照合結果を上表に示す。"]
    else:
        out.extend(["", "## 仮説の適用", ""])
        for key in result["adopted"]:
            body = next(h["body"] for h in w["hypotheses"] if h["id"] == key)
            out.append(f"- 採用 {key}　" + cell(body.get("mechanism") or body.get("note") or body.get("origin")))
    for b in result["rejected"]:
        old = next(h["body"] for h in w["hypotheses"] if h["id"] == b["hypothesis"])
        title = old.get("note") or old.get("prediction")
        out.append(f"- 棄却 {b['hypothesis']}「{cell(title)}」　{cell(b['reason'])}　{cell(where(b))}")
    for text in result["assumptions"]:
        out.append(("- 未検証の前提　" if operation else "- 前提　") + cell(text))
    return finish(w, out)


def finish(w, out):
    out += ["", "## 実施した検査", "", "|検査|想定した誤り|照合先|結果|", "|---|---|---|---|"]
    checks = {i["method"]: i for i in w["frozen"]["checks"]}
    for item in w["verification"]["checks"]:
        check = checks[item["method"]]
        out.append(f"|{LABELS[item['method']]}|{cell(check['risk'])}|{cell(check['against'])}|"
                   f"{'合格' if item['passed'] else '要修正'}|")
    out += ["", "## 留保と確認", ""] + ["- " + cell(t) for t in w["result"]["holds"]]
    if accepted := w.get("accepted"):
        out += ["", f"受領済み（案件版 {accepted['rev']}）　{cell(accepted['note'])}"]
    else:
        out += ["", cell(w["result"]["review"])]
    return "\n".join(out) + "\n"


def timing(w, out):
    r, u = w["result"], w["upper"]
    spec = r["spec"]
    verdict = {"refuted": "反証", "supported": "検証範囲で支持",
               "undecided": "未決。既知の波形への一致だけでは再採用しない"}[u["status"]]
    out += [f"{r['threshold_mv']} mV に初めて達するまでの期限は {spec['deadline_ps']} ps。"
            f"受信要求は{r['requirement']}。近似は{verdict}（許容誤差 {spec['tolerance_ps']} ps）。",
            "", "|条件|初回 ps|要求差 ps|予測 ps|絶対誤差 ps|要求|近似|出典と補間位置|",
            "|---|---:|---:|---:|---:|---|---|---|"]
    for row in r["timing"]:
        a, b = row["bracket"]
        out.append(f"|{cell(row['change'])}|{row['observed_ps']}|{row['margin_ps']}|{row['predicted_ps']:.3f}|"
                   f"{row['error_ps']:.3f}|{'範囲内' if row['within_requirement'] else '超過'}|"
                   f"{'支持' if row['within_tolerance'] else '反証'}|{cell(where(a))} 〜 {cell(b['row'])}|")
    out += ["", "## 根拠とモデルの扱い", "", "- 接続　" + cell(where(u["connection"]["source"])),
            "- 変更の併用　" + cell(where(u["compatibility"]["source"])),
            "- 要求　" + cell(where(spec["timing"])), "- 許容誤差　" + cell(where(spec["tolerance"]))]
    for label, item in u["inputs"].items():
        role = "抵抗" if label == "resistance" else "容量"
        limit = "（試算由来）" if item["mode"] == "trial" else ""
        out.append(f"- {role}　{item['value']} {item['unit']}　{cell(item['work_id'])} "
                   f"r{item['artifact']}{limit}　" + "、".join(cell(where(a)) for a in item["locations"]))
    constraints = u["constraints"]
    out += ["", "## 予測に使った前提と限界", "", cell(u["mechanism"]), "",
            cell(constraints["expression"]), "",
            f"余裕を差し引く前の上限候補は抵抗 {constraints['max_R_ohm']:.2f} Ω、"
            f"容量 {constraints['max_C_fF']:.2f} fF。{cell(constraints['note'])}。",
            "反証された範囲の設計には使えない。" if u["status"] == "refuted" else "検証条件の外では未確認。", ""]
    if w.get("reassessments"):
        out += ["再評価には上記の受領済み入力を使用。初回の仮説とその後の修正を以下に記す。", ""]
    premise = "初回の前提" if w.get("reassessments") else "前提"
    for label, items in ((premise, u["assumptions"]), ("代替案", [u["alternative"]]),
                         ("原因候補", u["causes"]), ("次の観測", u["next_observations"])):
        out.extend(f"- {label}　{cell(t)}" for t in items)
    for item in u.get("diagnoses", []):
        if "direction" in item:
            direction = "早い" if item["direction"] == "earlier" else "遅い"
            out.append(f"- 観測と予測　{cell(item['change'])} の初回到達は予測より{direction}。")
        out.append("- 未検証の修正案　" + cell(item["revision"]))
    for item in w.get("reassessments", []):
        timing = "既知の波形に対する事後比較" if item["after_observation"] else "波形取得前の修正"
        out.append(f"- 再評価（{timing}）　" + cell("、".join(item["affected"])) +
                   "　" + cell(item["revision"]))
    return finish(w, out)
