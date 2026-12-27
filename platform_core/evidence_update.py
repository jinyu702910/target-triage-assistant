# -*- coding: utf-8 -*-
"""文献证据增量更新（Level B）：cutoff 基准检索 → 候选隔离 → AI 审核 → 转正入库。

设计边界（与 SOP_证据入库与更新_v1.md 一致）：
1. 候选隔离：新文献先写入 corpus/candidates/，不进正式语料、不进问答引用池；
2. AI 审核流水线（0.3 决策）：规则层（去重/数字回查）为硬门槛，LLM 做相关性
   初筛与条目起草；通过者自动转正，标签「AI 流程生成（未经人工核验）」；
3. cutoff 按靶点粒度滚动：每次检查更新后推进到检查日期，只前进不后退；
4. 全部决策进 corpus_changelog.jsonl（只追加），可复查、可复现；
5. 联网走 rag.public_search（governance 审计），离线模式在源头阻断。
"""
import hashlib
import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DOI_RE = re.compile(r"10\.\d{4,9}/[^\s;，。\]]+", re.I)
PMID_RE = re.compile(r"(?:PMID[:\s]*|/MED/)(\d{6,9})", re.I)
NUM_RE = re.compile(r"\d[\d,]*\.?\d*%?")
SECTIONS = {"生物学功能", "流行病学", "成药逻辑", "代表药物", "差异化", "失败风险", "疾病关联"}


# ── 基础读写 ─────────────────────────────────────────────

def load_all_meta(root: Path | None = None) -> dict:
    base = Path(root) if root else ROOT
    corpus = base / "corpus"
    meta = {}
    for name in ("meta.json", "meta_db.json"):
        p = corpus / name
        if p.exists():
            meta.update(json.loads(p.read_text(encoding="utf-8")))
    return meta


def _corpus_file(root: Path, key: str, meta: dict) -> Path:
    return root / "corpus" / meta[key].get("corpus", f"db/{key}.jsonl")


def _candidates_file(root: Path, key: str) -> Path:
    return root / "corpus" / "candidates" / f"{key}.jsonl"


def _read_jsonl(path: Path) -> list:
    if not path.exists():
        return []
    # 用 \n 拆分而非 splitlines()：Europe PMC 文本可能含 U+2028/U+2029，
    # splitlines 会把一条 JSON 记录从中间劈开。
    return [json.loads(x) for x in path.read_text(encoding="utf-8").split("\n") if x.strip()]


def _sanitize(obj):
    """递归替换 Unicode 行分隔符，避免破坏 jsonl 的一行一记录结构。"""
    if isinstance(obj, str):
        return obj.replace("\u2028", " ").replace("\u2029", " ")
    if isinstance(obj, list):
        return [_sanitize(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    return obj


def _append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # 既有生成器写 jsonl 时不带末尾换行；直接追加会与前一行粘连成非法 JSON。
    # 追加前确保文件以换行结尾。
    if path.exists() and path.stat().st_size > 0:
        with path.open("rb") as f:
            f.seek(-1, 2)
            needs_nl = f.read(1) != b"\n"
    else:
        needs_nl = False
    with path.open("a", encoding="utf-8") as f:
        if needs_nl:
            f.write("\n")
        f.write(json.dumps(_sanitize(record), ensure_ascii=False) + "\n")


def _changelog(root: Path, record: dict) -> None:
    record = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), **record}
    _append_jsonl(root / "corpus" / "corpus_changelog.jsonl", record)


# ── 去重 ─────────────────────────────────────────────

def _known_ids(root: Path, key: str, meta: dict) -> tuple[set, set, set]:
    """既有语料 + 候选区（含已驳回）的 (dois, pmids, titles)。"""
    dois, pmids, titles = set(), set(), set()
    texts = []
    cf = _corpus_file(root, key, meta)
    if cf.exists():
        texts += [e.get("ref", "") + " " + e.get("title", "") for e in _read_jsonl(cf)]
    for c in _read_jsonl(_candidates_file(root, key)):
        texts.append(str(c.get("doi", "")) + " " + str(c.get("pmid", "")))
        if c.get("title"):
            titles.add(_norm_title(c["title"]))
    for t in texts:
        dois.update(d.lower().rstrip(".") for d in DOI_RE.findall(t))
        pmids.update(PMID_RE.findall(t))
    return dois, pmids, titles


def _norm_title(t: str) -> str:
    return re.sub(r"\W+", "", str(t).lower())


# ── 检索与候选 ─────────────────────────────────────────────

def build_query(key: str, meta: dict) -> str:
    """靶点名 + 最多 3 个短别名构造检索式（Europe PMC 语法，≤500 字由下游校验）。"""
    m = meta[key]
    terms = [m["name"]]
    for a in m.get("aliases", []):
        a = str(a).strip()
        if 2 < len(a) <= 30 and a.lower() not in {t.lower() for t in terms}:
            terms.append(a)
        if len(terms) >= 4:
            break
    return " OR ".join(f'"{t}"' for t in terms)


def check_updates(key: str, root: Path | None = None, searcher=None,
                  today: str | None = None) -> dict:
    """以 cutoff 为基准检索新文献，去重后写入候选区，并滚动 cutoff。"""
    base = Path(root) if root else ROOT
    meta = load_all_meta(base)
    if key not in meta:
        raise ValueError(f"未知靶点：{key}")
    cutoff = str(meta[key].get("cutoff") or "")
    if not re.match(r"^\d{4}", cutoff):
        raise ValueError(f"{key} 的 cutoff 无效（{cutoff!r}），无法作为更新基准")
    year = cutoff[:4]
    query = build_query(key, meta)
    if searcher is None:
        from rag.public_search import search
        searcher = lambda q, y: search(q, year=y)
    result = searcher(query, year)
    found = result.get("results", [])
    dois, pmids, titles = _known_ids(base, key, meta)
    cands_path = _candidates_file(base, key)
    existing = _read_jsonl(cands_path)
    seq = len(existing)
    today = today or time.strftime("%Y-%m-%d")
    new_items = []
    for r in found:
        doi = str(r.get("doi", "")).lower().rstrip(".")
        pmid = ""
        m = re.match(r"MED:(\d+)", str(r.get("id", "")))
        if m:
            pmid = m.group(1)
        if (doi and doi in dois) or (pmid and pmid in pmids) or _norm_title(r.get("title")) in titles:
            continue
        seq += 1
        cand = {"cid": f"cand_{today.replace('-', '')}_{seq:03d}", "status": "candidate",
                "pmid": pmid, "doi": doi, "title": r.get("title", ""),
                "authors": r.get("authors", ""), "journal": r.get("journal", ""),
                "pub_date": r.get("year", ""), "abstract": r.get("abstract", ""),
                "url": r.get("url", ""), "found_at": today,
                "ai_verdict": None, "reject_reason": None, "draft_entry": None}
        _append_jsonl(cands_path, cand)
        new_items.append(cand)
        if doi:
            dois.add(doi)
        if pmid:
            pmids.add(pmid)
        titles.add(_norm_title(r.get("title")))
    _changelog(base, {"action": "literature_candidate", "key": key, "count": len(new_items),
                      "found": len(found), "source": "Europe PMC", "since": cutoff,
                      "query": query})
    if today > cutoff:
        _roll_cutoff(base, key, meta, cutoff, today)
    return {"key": key, "since": cutoff, "found": len(found),
            "new_candidates": len(new_items), "cutoff": today,
            "candidates": [{"cid": c["cid"], "title": c["title"], "journal": c["journal"],
                            "pub_date": c["pub_date"]} for c in new_items]}


def _roll_cutoff(base: Path, key: str, meta: dict, old: str, new: str) -> None:
    """cutoff 只前进不后退；写回所属 meta 文件。"""
    if new <= old:
        raise ValueError(f"cutoff 不能回退（{old} → {new}）")
    for name in ("meta.json", "meta_db.json"):
        p = base / "corpus" / name
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if key in data:
                data[key]["cutoff"] = new
                p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                break
    _changelog(base, {"action": "cutoff_roll", "key": key, "from": old, "to": new})


def check_all(root: Path | None = None, searcher=None, sleep: float = 1.0) -> dict:
    """全库逐个检查更新；单个失败不拖垮全量。"""
    base = Path(root) if root else ROOT
    meta = load_all_meta(base)
    rows, failed = [], []
    keys = list(meta)
    for i, key in enumerate(keys):
        try:
            r = check_updates(key, root=base, searcher=searcher)
            rows.append({"key": key, "name": meta[key]["name"],
                         "new_candidates": r["new_candidates"], "found": r["found"]})
        except Exception as e:
            failed.append({"key": key, "error": str(e)[:200]})
        if sleep and i < len(keys) - 1:
            time.sleep(sleep)
    return {"total": len(keys), "rows": rows, "failed": failed,
            "with_candidates": sum(1 for r in rows if r["new_candidates"] > 0)}


def list_candidates(key: str, root: Path | None = None, status: str | None = None) -> dict:
    base = Path(root) if root else ROOT
    items = _read_jsonl(_candidates_file(base, key))
    if status:
        items = [c for c in items if c.get("status") == status]
    return {"key": key, "count": len(items), "candidates": items}


# ── 条目校验与数字回查 ─────────────────────────────────────────────

def validate_entry(entry: dict) -> dict:
    """转正条目的结构校验（第 1 章 C1/S1 的机器可核部分）。返回规整后的 entry。"""
    if not isinstance(entry, dict):
        raise ValueError("条目必须是对象")
    title = str(entry.get("title", "")).strip()
    ref = str(entry.get("ref", "")).strip()
    sections = entry.get("sections") or []
    claims = entry.get("claims") or []
    if not (3 <= len(title) <= 200):
        raise ValueError("条目标题长度须在 3–200 字")
    if not (5 <= len(ref) <= 500):
        raise ValueError("条目引用（ref）长度须在 5–500 字")
    if not (isinstance(sections, list) and 1 <= len(sections) <= 3
            and all(str(s) in SECTIONS for s in sections)):
        raise ValueError(f"sections 须为 1–3 个已知板块：{sorted(SECTIONS)}")
    if not (isinstance(claims, list) and 1 <= len(claims) <= 6
            and all(isinstance(c, str) and 5 <= len(c) <= 500 for c in claims)):
        raise ValueError("claims 须为 1–6 条、每条 5–500 字")
    return {"level": entry.get("level") if entry.get("level") in ("L1", "L2", "L3", "L5", "L6") else "L1",
            "kind": str(entry.get("kind") or "文献")[:12], "title": title, "ref": ref,
            "sections": [str(s) for s in sections], "claims": [c.strip() for c in claims]}


def numbers_in_abstract(claims: list, abstract: str) -> list:
    """数字回查：claims 中的数字必须逐字出现在摘要里（逗号归一化）。返回未命中的数字。"""
    hay = abstract.replace(",", "").replace(" ", "")
    missing = []
    for c in claims:
        for n in NUM_RE.findall(c):
            if len(n) < 2:  # 单个数字（如编号）不要求
                continue
            if n.replace(",", "") not in hay:
                missing.append(n)
    return missing


# ── 转正 / 驳回 ─────────────────────────────────────────────

def _next_eid(entries: list) -> str:
    nums = [int(m.group(1)) for e in entries
            if (m := re.fullmatch(r"E(\d+)", str(e.get("id", ""))))]
    return f"E{(max(nums) if nums else 0) + 1}"


def approve_candidate(key: str, cid: str, root: Path | None = None,
                      entry: dict | None = None, via: str = "ai") -> dict:
    """候选转正：摘要存档（sha256）→ 追加正式 jsonl（新 E 编号）→ 状态与 changelog。"""
    base = Path(root) if root else ROOT
    meta = load_all_meta(base)
    if key not in meta:
        raise ValueError(f"未知靶点：{key}")
    cands_path = _candidates_file(base, key)
    items = _read_jsonl(cands_path)
    cand = next((c for c in items if c.get("cid") == cid), None)
    if cand is None:
        raise ValueError(f"候选不存在：{cid}")
    if cand.get("status") != "candidate":
        raise ValueError(f"候选 {cid} 已处理（{cand.get('status')}），不能重复转正")
    draft = entry or cand.get("draft_entry")
    if not draft:
        raise ValueError("没有可转正的条目草稿（先运行 AI 审核或手动提供条目）")
    clean = validate_entry(draft)
    # 数字回查硬门槛：条目数字必须出现在摘要原句
    missing = numbers_in_abstract(clean["claims"], str(cand.get("abstract", "")))
    if missing:
        raise ValueError(f"数字未在摘要原句中找到：{missing}；请修正条目或驳回该候选")
    # 原始摘要存档（有 PMID 时）
    archived = ""
    if cand.get("pmid") and cand.get("abstract"):
        digest = hashlib.sha256(cand["abstract"].encode("utf-8")).hexdigest()
        primary = {"pmid": cand["pmid"], "doi": cand.get("doi", ""),
                   "title": cand.get("title", ""), "abstract": cand["abstract"],
                   "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "url": cand.get("url", ""), "corrections": [], "sha256": digest}
        pp = base / "corpus" / "primary" / f"{cand['pmid']}.json"
        pp.parent.mkdir(parents=True, exist_ok=True)
        pp.write_text(json.dumps(primary, ensure_ascii=False, indent=1), encoding="utf-8")
        archived = f"corpus/primary/{cand['pmid']}.json"
    cf = _corpus_file(base, key, meta)
    entries = _read_jsonl(cf)
    clean["id"] = _next_eid(entries)
    clean["source_verification"] = ("ai_pipeline_generated; human_review_pending"
                                    if via == "ai" else "manual_entry; independent_review_pending")
    _append_jsonl(cf, clean)
    cand["status"] = "approved"
    cands_path.write_text("".join(json.dumps(_sanitize(c), ensure_ascii=False) + "\n" for c in items),
                          encoding="utf-8")
    _changelog(base, {"action": "literature_update", "key": key, "entry_id": clean["id"],
                      "cid": cid, "pmid": cand.get("pmid", ""), "via": via,
                      "archived": archived,
                      "verification": "AI 流程生成（未经人工核验）" if via == "ai" else "人工录入（待独立复核）"})
    return {"key": key, "entry_id": clean["id"], "cid": cid, "archived": archived,
            "verification": "AI 流程生成（未经人工核验）" if via == "ai" else "人工录入（待独立复核）"}


def reject_candidate(key: str, cid: str, reason: str, root: Path | None = None) -> dict:
    base = Path(root) if root else ROOT
    cands_path = _candidates_file(base, key)
    items = _read_jsonl(cands_path)
    cand = next((c for c in items if c.get("cid") == cid), None)
    if cand is None:
        raise ValueError(f"候选不存在：{cid}")
    if cand.get("status") != "candidate":
        raise ValueError(f"候选 {cid} 已处理（{cand.get('status')}）")
    cand["status"] = "rejected"
    cand["reject_reason"] = str(reason)[:300]
    cands_path.write_text("".join(json.dumps(_sanitize(c), ensure_ascii=False) + "\n" for c in items),
                          encoding="utf-8")
    _changelog(base, {"action": "literature_reject", "key": key, "cid": cid,
                      "reason": cand["reject_reason"]})
    return {"key": key, "cid": cid, "status": "rejected"}


# ── AI 审核流水线 ─────────────────────────────────────────────

_REVIEW_SYS = (
    "你是肿瘤靶点证据审核员。给定一个靶点和一篇候选文献（标题+摘要），判断它与该靶点的"
    "肿瘤研发相关性，并把有价值的内容起草为一条中文证据条目。只依据给定摘要，不臆造摘要"
    "之外的事实与数字；摘要没有的数字一律不写。输出严格 JSON："
    '{"relevant": true/false, "confidence": "high"/"low", "reason": "一句中文理由", '
    '"draft_entry": {"title": "作者 期刊 年（要点）", "ref": "期刊 年. DOI:…", '
    '"level": "L1", "kind": "文献", "sections": ["六板块之一"], "claims": ["…"]} 或 null}。'
    "sections 只能从 生物学功能/流行病学/成药逻辑/代表药物/差异化/失败风险/疾病关联 中选。"
    "claims 最多 4 条，每条是一个可被摘要原句支持的中文陈述，保留关键数字与单位。"
    "与靶点肿瘤研发无关（如仅提及遗传病、仅方法学附带提及）时 relevant=false、draft_entry=null。")


def ai_review(key: str, providers, root: Path | None = None, limit: int = 10) -> dict:
    """对候选区逐条 AI 审核：高置信相关 → 自动转正；其余留候选区注明原因。"""
    base = Path(root) if root else ROOT
    meta = load_all_meta(base)
    if key not in meta:
        raise ValueError(f"未知靶点：{key}")
    cands_path = _candidates_file(base, key)
    items = _read_jsonl(cands_path)
    pending = [c for c in items if c.get("status") == "candidate"][:limit]
    approved, held, errors = [], [], []
    for cand in pending:
        try:
            user = json.dumps({"target": meta[key]["name"], "title": cand.get("title", ""),
                               "journal": cand.get("journal", ""), "year": cand.get("pub_date", ""),
                               "doi": cand.get("doi", ""), "abstract": cand.get("abstract", "")},
                              ensure_ascii=False)
            raw = providers.complete(
                [{"role": "system", "content": _REVIEW_SYS},
                 {"role": "user", "content": user}], stage="review")
            verdict = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip()))
            if not isinstance(verdict, dict) or not isinstance(verdict.get("relevant"), bool):
                raise ValueError("审核响应结构不符")
            cand["ai_verdict"] = {"relevant": verdict["relevant"],
                                  "confidence": verdict.get("confidence", "low"),
                                  "reason": str(verdict.get("reason", ""))[:300]}
            if verdict.get("draft_entry"):
                cand["draft_entry"] = verdict["draft_entry"]
            if verdict["relevant"] and verdict.get("confidence") == "high" and cand.get("draft_entry"):
                try:
                    r = approve_candidate(key, cand["cid"], root=base,
                                          entry=cand["draft_entry"], via="ai")
                    cand["status"] = "approved"  # 同步本函数内存中的状态，避免末尾写回覆盖
                    approved.append({"cid": cand["cid"], "entry_id": r["entry_id"],
                                     "reason": cand["ai_verdict"]["reason"]})
                    continue
                except ValueError as e:
                    cand["ai_verdict"]["reason"] += f"；自动转正未过：{e}"
            held.append({"cid": cand["cid"], "reason": cand["ai_verdict"]["reason"]})
        except Exception as e:
            errors.append({"cid": cand["cid"], "error": str(e)[:200]})
    cands_path.write_text("".join(json.dumps(_sanitize(c), ensure_ascii=False) + "\n" for c in items),
                          encoding="utf-8")
    _changelog(base, {"action": "literature_ai_review", "key": key,
                      "reviewed": len(pending), "approved": len(approved),
                      "held": len(held), "errors": len(errors)})
    return {"key": key, "reviewed": len(pending), "approved": approved,
            "held": held, "errors": errors}
