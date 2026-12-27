# -*- coding: utf-8 -*-
"""长尾靶点语料生成器：targets.db → corpus/db/{key}.jsonl + corpus/meta_db.json。

用法：python -m db.gen_corpus_db

设计原则：
1. 深度挖掘语料（meta.json 三靶点）优先，DB 自动画像只补长尾——
   与手工靶点重叠的基因（KRAS/PTPN11/CLDN18）跳过，避免双源冲突。
2. 每条 claim 都来自数据库字段的机械转写，不做推断；
   「失败风险/差异化」两字段数据库无对应数据 → 卡片输出「证据不足，待验证」（诚实口径）。
3. 三维评分为可解释启发式（规则写在函数注释里），verdict 明确标注「数据库自动画像」，
   与深度挖掘靶点在语气上严格区分。
"""
import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "corpus"
DB_CORPUS = CORPUS / "db"

# 与深度挖掘语料重叠、跳过自动化的基因
SKIP = {"KRAS", "PTPN11", "CLDN18"}

STAGE_RANK = {"APPROVAL": 6, "PHASE_4": 5, "PHASE_3": 4, "PHASE_2": 3,
              "PHASE_1": 2, "EARLY_PHASE_1": 1}
STAGE_ZH = {"APPROVAL": "已获批", "PHASE_4": "IV期", "PHASE_3": "III期",
            "PHASE_2": "II期", "PHASE_1": "I期", "EARLY_PHASE_1": "早期I期"}


def _key(symbol: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", symbol.lower())


def _stage_rank(drugs: list) -> int:
    return max((STAGE_RANK.get(d.get("stage") or "", 0) for d in drugs), default=0)


def build_one(symbol: str, row: sqlite3.Row, aliases: list, category: str,
              fetched: str) -> tuple[list, dict]:
    """一个靶点 → (entries, meta_entry)"""
    (sym, ensembl, name, biotype, func, subcell_j, tract_j,
     drugs_count, drugs_j, dis_count, dis_j, _) = row
    subcell = json.loads(subcell_j or "[]")
    tract = json.loads(tract_j or "[]")
    drugs = json.loads(drugs_j or "[]")
    diseases = json.loads(dis_j or "[]")
    ref = f"Open Targets Platform GraphQL API (platform.opentargets.org), {ensembl}, 抓取于 {fetched}"
    # E1 的功能注释原文来自 UniProt（functionDescriptions 字段），UniProt 数据按
    # CC BY 4.0 发布，再分发需署名 UniProt Consortium
    ref_uniprot = (f"Open Targets Platform GraphQL API (platform.opentargets.org), {ensembl}, "
                   f"抓取于 {fetched}；功能注释原文 © UniProt Consortium (CC BY 4.0, uniprot.org)")

    entries = []
    # E1 生物学功能
    claims = []
    if func:
        claims.append(f"{sym}（{name}）：{func}")
    if subcell:
        claims.append(f"{sym} 蛋白亚细胞定位：{', '.join(subcell[:6])}")
    claims.append(f"{sym} 基因类别：{biotype}；靶点分类：{category}；"
                  f"该靶点的分子功能、信号通路角色与蛋白结构特征以本条英文原文注释为准")
    known = [a for a in aliases if a != sym.lower()]
    if known:
        claims.append(f"{sym} 的业界惯用名/别名：{'、'.join(known)}")
    entries.append({"id": "E1", "level": "L3", "kind": "数据库",
                    "title": f"Open Targets 靶点注释：{sym}", "ref": ref_uniprot,
                    "sections": ["生物学功能"], "claims": claims})
    # E2 流行病学（疾病关联）
    if diseases:
        # F2 修复：Open Targets 加权关联常把胚系遗传/罕见病排在肿瘤前面
        # （KRAS 榜首 Noonan syndrome、NECTIN4 榜首外胚层发育不良综合征），
        # 对肿瘤立项是误导信号。按名称关键词分两层展示：肿瘤相关优先，
        # 其余标注为遗传/罕见病等其他关联。启发式规则，可能有归类误差。
        tumor_kw = re.compile(
            r"carcinoma|cancer|neoplas|tumou?r|leukemi|leukaemi|lymphoma|"
            r"melanoma|sarcoma|myeloma|blastoma|adenoma|glioma|mesothelioma|"
            r"malignan|oma\b", re.I)
        tumor = [d for d in diseases if tumor_kw.search(d["name"])]
        other = [d for d in diseases if not tumor_kw.search(d["name"])]
        claims = [f"Open Targets 收录 {sym} 相关疾病/表型 {dis_count} 项（证据加权关联）"]
        if tumor:
            claims.append(f"{sym} 肿瘤相关关联最强："
                          + "；".join(f"{d['name']}（关联评分 {d['score']}）" for d in tumor[:6]))
        if other:
            claims.append(f"{sym} 其他关联（遗传/罕见病等，供参考，非肿瘤适应症）："
                          + "；".join(f"{d['name']}（关联评分 {d['score']}）" for d in other[:3]))
        entries.append({"id": "E2", "level": "L3", "kind": "数据库",
                        "title": f"Open Targets 疾病关联：{sym}", "ref": ref,
                        "sections": ["疾病关联"],
                        "claims": claims})
    # E3 成药逻辑（可成药性 tractability）
    tpos = {}
    for t in tract:
        if t.get("value"):
            tpos.setdefault(t["modality"], []).append(t["label"])
    if tpos:
        mod_zh = {"SM": "小分子", "AB": "抗体", "PR": "蛋白/多肽", "OC": "其他模态"}
        claims = [f"Open Targets 可成药性评估——{mod_zh.get(m, m)}："
                  + "、".join(labels[:5]) for m, labels in tpos.items()]
        entries.append({"id": "E3", "level": "L3", "kind": "数据库",
                        "title": f"Open Targets 可成药性：{sym}", "ref": ref,
                        "sections": ["成药逻辑"], "claims": claims})
    # E4 代表药物
    if drugs:
        ordered = sorted(drugs, key=lambda d: -STAGE_RANK.get(d.get("stage") or "", 0))
        claims = [f"Open Targets 收录靶向 {sym} 的药物/临床候选共 {drugs_count} 款"]
        for d in ordered[:6]:
            stage = STAGE_ZH.get(d.get("stage") or "", d.get("stage") or "阶段未收录")
            moa = f"，机制：{d['moa']}" if d.get("moa") else ""
            dis = f"，适应症：{'、'.join(d['diseases'][:3])}" if d.get("diseases") else ""
            claims.append(f"{d['name']}（{d.get('type') or '未知类型'}，最高阶段：{stage}{moa}{dis}）")
        entries.append({"id": "E4", "level": "L3", "kind": "数据库",
                        "title": f"Open Targets 已知药物：{sym}", "ref": ref,
                        "sections": ["代表药物"], "claims": claims})

    # ── 自动元数据（启发式三维评分，规则可解释）──
    top_stage = STAGE_ZH.get((ordered[0]["stage"] if drugs else "") or "", "无临床阶段药物")
    meta = {
        "name": sym,
        "aliases": aliases,
        "corpus": f"db/{_key(sym)}.jsonl",
        "synonyms": {"pfs": ["mpfs", "无进展生存期"], "os": ["mos", "总生存期"],
                     "orr": ["客观缓解率"], "dcr": ["疾病控制率"]},
        "cutoff": fetched[:10],
        "auto": True,
        "verdict": (f"数据库自动画像（未经人工 SOP 核验）：{sym}（{name}）"
                    f"在 Open Targets 中关联疾病 {dis_count} 项、已收录药物 {drugs_count} 款"
                    f"（最高阶段：{top_stage}）。立项判断需在此画像基础上按 SOP 补全 "
                    f"L1/L2 文献证据与竞争格局人工分析。"),
        "scores": {"need": None, "validation": None, "space": None},
        "score_rationale": {
            "need": "缺少按适应症评估的标准治疗与未满足需求数据，暂不评分",
            "validation": "最高阶段与临床证据须按适应症核验，暂不评分",
            "space": "药物条目数不等于同适应症竞争强度，暂不评分",
        },
        "objective_metrics": {"associated_disease_count": dis_count,
                              "drug_candidate_record_count": drugs_count,
                              "highest_stage": top_stage},
        "provenance_status": "legacy_snapshot_timestamp_unverified",
        "go_nogo": "数据库自动画像（未经人工核验）：建议按 SOP 六层清单补全 L1/L2 证据后再做 Go/No-Go 决策",
        "drugs": [
            {"name": d["name"], "company": "—",
             "status": STAGE_ZH.get(d.get("stage") or "", d.get("stage") or "阶段未收录"),
             "data": (d.get("moa") or "") + (f"；{'、'.join(d['diseases'][:2])}" if d.get("diseases") else ""),
             "refs": ["E4"]}
            for d in ordered[:5]] if drugs else [],
        "qa": [],
    }
    return entries, meta


def add_one(symbol: str, aliases: list | None = None, category: str = "其他",
            root: Path | None = None) -> tuple[str, dict]:
    """单靶点增量入库：targets.db 中已有的一个靶点 → 追加 jsonl 与 meta_db.json，不动其他靶点。

    供「申请新靶点」流程与 CLI 使用。返回 (key, meta_entry)。
    - 与深度挖掘语料（meta.json）重叠的靶点拒绝生成，避免双源冲突；
    - 已存在的自动画像不重复生成，直接返回现有条目（幂等）；
    - 每次新增追加一条语料变更记录到 corpus/corpus_changelog.jsonl，
      保证评测可复现性：新靶点不进入任何已冻结的评测题集。
    """
    base = Path(root) if root else ROOT
    corpus = base / "corpus"
    sym = symbol.strip().upper()
    if sym in SKIP:
        raise ValueError(f"{sym} 属于深度挖掘靶点，不能由自动画像覆盖")
    hand = json.loads((corpus / "meta.json").read_text(encoding="utf-8"))
    if any(m["name"].upper() == sym for m in hand.values()):
        raise ValueError(f"{sym} 已有深度挖掘语料，不能用自动画像覆盖")
    key = _key(sym)
    meta_db_path = corpus / "meta_db.json"
    meta_db = json.loads(meta_db_path.read_text(encoding="utf-8")) if meta_db_path.exists() else {}
    if key in meta_db:
        return key, meta_db[key]
    con = sqlite3.connect(base / "db" / "targets.db")
    try:
        row = con.execute(
            "SELECT symbol,ensembl,name,biotype,function,subcell_json,tractability_json,"
            "drugs_count,drugs_json,diseases_count,diseases_json,fetched_at FROM targets "
            "WHERE symbol = ?", (sym,)).fetchone()
    finally:
        con.close()
    if row is None:
        raise ValueError(f"targets.db 中没有 {sym}，请先运行 db.build_target_db --symbol {sym}")
    entries, meta = build_one(sym, row, aliases or [sym.lower()], category, row[-1])
    if not entries:
        raise ValueError(f"{sym} 在数据库中没有可用字段，无法生成画像")
    (corpus / "db").mkdir(parents=True, exist_ok=True)
    (corpus / "db" / f"{key}.jsonl").write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in entries), encoding="utf-8")
    meta_db[key] = meta
    meta_db_path.write_text(json.dumps(meta_db, ensure_ascii=False, indent=1), encoding="utf-8")
    import time
    change = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "action": "add_auto_profile",
              "key": key, "symbol": sym, "source": "Open Targets Platform GraphQL API",
              "fetched_at": row[-1], "verification": "数据库自动画像（未经人工 SOP 核验）",
              "note": "增量追加；不进入已冻结的评测题集"}
    with (corpus / "corpus_changelog.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(change, ensure_ascii=False) + "\n")
    return key, meta


def update_one(symbol: str, diff_summary: str = "", root: Path | None = None) -> tuple[str, dict]:
    """单靶点画像刷新落库：重新生成 jsonl 与 meta_db 条目，旧版归档，cutoff 滚动。

    与 add_one 的区别：add_one 幂等拒绝已存在靶点；update_one 要求靶点已存在，
    用于「数据库画像刷新」流程。约束：
    - 深度挖掘靶点（SKIP / meta.json）照旧拒绝，刷新只影响自动画像；
    - 旧 jsonl 先归档到 corpus/db/history/{key}_{旧cutoff}.jsonl 再写新版；
    - 沿用既有别名与靶点分类（target_list 种子），不重置用户补充的别名；
    - changelog 追加 action=refresh_auto_profile，不进入已冻结评测题集。
    """
    base = Path(root) if root else ROOT
    corpus = base / "corpus"
    sym = symbol.strip().upper()
    if sym in SKIP:
        raise ValueError(f"{sym} 属于深度挖掘靶点，不能由自动画像覆盖")
    hand = json.loads((corpus / "meta.json").read_text(encoding="utf-8"))
    if any(m["name"].upper() == sym for m in hand.values()):
        raise ValueError(f"{sym} 已有深度挖掘语料，不能用自动画像覆盖")
    key = _key(sym)
    meta_db_path = corpus / "meta_db.json"
    meta_db = json.loads(meta_db_path.read_text(encoding="utf-8")) if meta_db_path.exists() else {}
    if key not in meta_db:
        raise ValueError(f"{sym} 还没有自动画像，请用 add_one 新增")
    con = sqlite3.connect(base / "db" / "targets.db")
    try:
        row = con.execute(
            "SELECT symbol,ensembl,name,biotype,function,subcell_json,tractability_json,"
            "drugs_count,drugs_json,diseases_count,diseases_json,fetched_at FROM targets "
            "WHERE symbol = ?", (sym,)).fetchone()
    finally:
        con.close()
    if row is None:
        raise ValueError(f"targets.db 中没有 {sym}，请先运行 db.build_target_db --symbol {sym}")
    old_cutoff = str(meta_db[key].get("cutoff") or "unknown")
    try:
        from db.target_list import TARGET_SEED
        alias_map = {s: (a, c) for s, a, c in TARGET_SEED}
        aliases, category = alias_map.get(sym, (meta_db[key].get("aliases") or [sym.lower()], "其他"))
    except Exception:
        aliases, category = meta_db[key].get("aliases") or [sym.lower()], "其他"
    entries, meta = build_one(sym, row, aliases, category, row[-1])
    if not entries:
        raise ValueError(f"{sym} 在数据库中没有可用字段，无法生成画像")
    old_jsonl = corpus / "db" / f"{key}.jsonl"
    history = corpus / "db" / "history"
    history.mkdir(parents=True, exist_ok=True)
    if old_jsonl.exists():
        old_jsonl.replace(history / f"{key}_{old_cutoff}.jsonl")
    old_jsonl.write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in entries), encoding="utf-8")
    meta_db[key] = meta
    meta_db_path.write_text(json.dumps(meta_db, ensure_ascii=False, indent=1), encoding="utf-8")
    import time
    change = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "action": "refresh_auto_profile",
              "key": key, "symbol": sym, "source": "Open Targets Platform GraphQL API",
              "fetched_at": row[-1], "diff_summary": diff_summary,
              "archived": f"corpus/db/history/{key}_{old_cutoff}.jsonl",
              "verification": "数据库自动画像（待深化）",
              "note": "刷新落库；旧版已归档；不进入已冻结的评测题集"}
    with (corpus / "corpus_changelog.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(change, ensure_ascii=False) + "\n")
    return key, meta


def main() -> None:
    import sys
    sys.path.insert(0, str(ROOT))
    if "--symbol" in sys.argv:
        i = sys.argv.index("--symbol")
        key, meta = add_one(sys.argv[i + 1])
        print(f"增量生成画像：{meta['name']} → corpus/db/{key}.jsonl（未触碰其他靶点）")
        return
    from db.target_list import TARGET_SEED
    alias_map = {s: (a, c) for s, a, c in TARGET_SEED}

    con = sqlite3.connect(ROOT / "db" / "targets.db")
    hand = json.loads((CORPUS / "meta.json").read_text(encoding="utf-8"))
    DB_CORPUS.mkdir(parents=True, exist_ok=True)
    # 清掉上一轮生成物，保证幂等
    for fp in DB_CORPUS.glob("*.jsonl"):
        fp.unlink()
    meta_db = {}
    n_entries = n_claims = 0
    for (sym, *rest) in con.execute(
            "SELECT symbol,ensembl,name,biotype,function,subcell_json,tractability_json,"
            "drugs_count,drugs_json,diseases_count,diseases_json,fetched_at FROM targets"):
        if sym in SKIP:
            continue
        aliases, category = alias_map.get(sym, ([sym.lower()], "其他"))
        row = (sym, *rest)
        entries, meta = build_one(sym, row, aliases, category, rest[-1])
        if not entries:
            continue
        (DB_CORPUS / f"{_key(sym)}.jsonl").write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in entries), encoding="utf-8")
        meta_db[_key(sym)] = meta
        n_entries += len(entries)
        n_claims += sum(len(e["claims"]) for e in entries)
    (CORPUS / "meta_db.json").write_text(
        json.dumps(meta_db, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"生成 {len(meta_db)} 个长尾靶点画像（跳过深度挖掘靶点 {sorted(SKIP)}）")
    print(f"共 {n_entries} 条证据 / {n_claims} 条 claims → corpus/db/*.jsonl + corpus/meta_db.json")
    print(f"深度挖掘靶点保持 {len(hand)} 个：{list(hand)}")


if __name__ == "__main__":
    main()
