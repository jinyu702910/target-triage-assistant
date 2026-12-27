# -*- coding: utf-8 -*-
"""追问式问答：先匹配该靶点的沉淀问答库（已核验 Q&A），
未命中则退回证据检索组装答案；检索不足时输出「证据不足，待验证」。
所有问答（经核验后）可写回知识库，成为后续卡片的增量。
"""
from .store import EvidenceStore
from .bm25 import tokenize

MIN_SCORE = 2.0  # 低于此阈值视为证据不足

# 泛化词，不能作为"问题被直接回答"的判别词
STOP = set(tokenize("这个 那个 什么 怎么 怎样 怎么样 如何 为什么 为何 是不是 是否 有没有 能不能 可以 吗 呢 的 了 和 与 或 及 在 对 为 是 有 靶点 情况 时间 时候 何时 多久 多长 多少 哪些 哪个 谁 我们 他们 一下 请问"))
_STOP_CHARS = set("的了和与或及在吗呢是有")  # 含这些字的 bigram 是跨词噪声，不作判别词
# 问句骨架词：不构成知识概念，不参与未知概念判定
_SCAFFOLD = {"什么", "怎么", "怎样", "怎么样", "如何", "为什么", "为何", "哪些", "哪个",
             "有没有", "能不能", "是不是", "是否", "可以", "多少", "多久", "何时",
             "什么时候", "吗", "一下", "请问", "他们", "我们", "哪里", "哪儿"}

import re as _re
_LATIN_RUN = _re.compile(r"[a-z0-9\.\-\+/]+", _re.I)
_CJK_RUN = _re.compile(r"[一-鿿]+")


def _split_scaffold(seg: str) -> list:
    """按问句骨架词（哪些/什么/怎么…）二次切段：
    「关联哪些疾病」→「关联」「疾病」——骨架两侧是两个独立知识概念，
    不切开会被跨概念 bigram（联哪/些疾）稀释覆盖率造成误拒。"""
    for w in sorted(_SCAFFOLD, key=len, reverse=True):
        if len(w) >= 2 and w in seg:
            out = []
            for piece in seg.split(w):
                out.extend(_split_scaffold(piece))
            return out
    return [seg]


def _distinctive_terms(store: EvidenceStore, question: str) -> list:
    """取问题中 idf 最高（最具区分度）的词（英文词或中文二字以上）；要求答案证据必须覆盖至少一个。"""
    toks = [t for t in set(tokenize(question))
            if t not in STOP and len(t) >= 2 and not (set(t) & _STOP_CHARS)]
    toks.sort(key=lambda t: -store.index.idf.get(t, 0.0))
    return toks[:3]


def _unknown_concepts(store: EvidenceStore, question: str,
                      extra_hay: str = "", strict: bool = False) -> list:
    """问题中的内容词在语料中零覆盖 → 该概念知识库未涉及，应拒答。
    切分：拉丁词整词保留；中文串先按停用字（的/是/和/有…）切段再逐段判定，
    避免长串被跨词 bigram 稀释覆盖率，也避免「是多少」这类问句骨架被误判为概念。
    覆盖判定：段是语料子串，或其 bigram 覆盖率 >= 0.5（容忍「疾病稳定率」这类同义长尾）。
    extra_hay：命中问答库时把该条目（q+a+keys）计入覆盖范围——条目自身涉及的概念不算未知。
    strict（命中问答库时启用）：长度≥6 的段若含语料中完全未见的 bigram 也判未知——
    防止短 key 撞中问答库后对超范围问题（如「佐妥昔单抗治疗肺癌」撞中 key「佐妥昔」）
    返回不相关答案。"""
    text = question.lower()
    segs = list(_LATIN_RUN.findall(text))
    for run in _CJK_RUN.findall(text):
        for part in _re.split(r"[的了和与或及在吗呢是有]", run):
            if len(part) >= 2:
                segs.extend(s for s in _split_scaffold(part) if len(s) >= 2)
    # 剥离尾部问句骨架词：「单药疗效如何」→「单药疗效」，
    # 骨架词不构成知识概念，不应参与未知判定（但它们单独成段时已被 _SCAFFOLD 跳过）
    stripped = []
    for seg in segs:
        changed = True
        while changed and len(seg) > 2:
            changed = False
            for w in sorted(_SCAFFOLD, key=len, reverse=True):
                if len(w) >= 2 and seg.endswith(w) and len(seg) - len(w) >= 2:
                    seg = seg[:-len(w)]
                    changed = True
                    break
        stripped.append(seg)
    segs = stripped
    hay = (" ".join(e["title"] + " " + " ".join(e["claims"]) for e in store.entries)
           + " " + extra_hay).lower()
    unknown = []
    for seg in segs:
        if seg in _SCAFFOLD:
            continue
        if seg in hay:
            continue
        bigrams = [a + b for a, b in zip(seg, seg[1:])] or [seg]
        hits = [bg in hay for bg in bigrams]
        coverage = sum(hits) / len(hits)
        if coverage < 0.5 or (strict and len(seg) >= 6 and not all(hits)):
            unknown.append(seg)
    return unknown


def _legacy_answer(store: EvidenceStore, question: str) -> dict:
    q = question.strip().lower()
    # 1) 匹配已核验问答库（组织沉淀的集体认知）；命中不直接返回，先过范围校验
    bank_hit = None
    for qa in store.meta["qa"]:
        if any(k in q for k in qa["keys"]) or qa["q"].lower() in q:
            bank_hit = qa
            break
    # 2) 未知概念闸门：问题涉及知识库未覆盖的概念 → 直接拒答（SOP：禁止推测补全）。
    #    命中问答库时，该条目自身覆盖的概念放行，但条目范围外的新概念仍拦截
    extra_hay = ""
    if bank_hit:
        extra_hay = (bank_hit["q"] + " " + bank_hit["a"]
                     + " " + " ".join(bank_hit["keys"]))
    unknown = _unknown_concepts(store, question, extra_hay=extra_hay,
                                strict=bank_hit is not None)
    if unknown:
        return {"mode": "insufficient", "q": question,
                "a": (f"证据不足，待验证。问题涉及知识库未收录的概念（{'、'.join(unknown[:3])}），"
                      "按 SOP 规范不做推测补全；可补充该方向证据后再次提问。"),
                "refs": []}
    if bank_hit:
        return {"mode": "bank", "q": bank_hit["q"], "a": bank_hit["a"],
                "refs": bank_hit["refs"]}
    # 3) RAG 检索组装：证据不够就明说；同一证据只取最高分 claim，保证来源多样性
    raw = store.retrieve(question, top_k=8, min_score=MIN_SCORE, max_per_eid=99)
    best, hits = {}, []
    for h in raw:
        if h["eid"] not in best:
            best[h["eid"]] = h
            hits.append(h)
    hits = hits[:4]
    if not hits:
        return {"mode": "insufficient", "q": question,
                "a": "证据不足，待验证。当前知识库中没有支撑该问题的证据（按 SOP 规范禁止推测补全）。",
                "refs": []}
    # 直接性校验：前三个高区分度提问词至少有一个出现在证据原文中，否则视为未命中
    distinctive = _distinctive_terms(store, question)
    if not distinctive:
        return {"mode": "insufficient", "q": question,
                "a": "证据不足，待验证。未能从问题中识别出可检索的内容词，请尝试包含药名、试验名或机制关键词的提问。",
                "refs": []}
    covered = any(t in (h["title"] + h["text"]).lower()
                  for t in distinctive[:3] for h in hits)
    if not covered:
        return {"mode": "insufficient", "q": question,
                "a": ("证据不足，待验证。知识库中未检索到直接回答该问题的证据；"
                      f"最接近的线索见 [{hits[0]['eid']}]，但不能直接回答你的问题，"
                      "按 SOP 规范不做推测补全。"),
                "refs": [hits[0]["eid"]]}
    a = "；".join(f"{h['text']} [{h['eid']}]" for h in hits) + "。"
    return {"mode": "rag", "q": question, "a": a,
            "refs": [h["eid"] for h in hits],
            "hits": [(h["eid"], h["score"]) for h in hits]}


# Explicit aliases are auditable configuration, not a trained semantic model.
ENTITY_GROUPS = [
    ["SPOTLIGHT"], ["GLOW"], ["CodeBreaK 100"], ["CodeBreaK 200"],
    ["TNO155", "batoprotafib"], ["SHP099"], ["BBP-398"],
    ["JAB-3312", "sitneprotafib"], ["sotorasib", "索托拉西布", "Lumakras"],
    ["adagrasib", "阿达格拉西布"], ["garsorasib", "格索雷塞"],
    ["CMG901", "AZD0901"], ["zolbetuximab", "佐妥昔单抗", "佐妥昔"],
    ["CT041-ST-01"], ["CT041-CG4006"], ["CT041", "satri-cel"],
]
SCOPE_GROUPS = [["肺癌", "NSCLC", "lung"], ["胃癌", "胃/胃食管", "胃食管", "gastric"],
                ["乳腺癌", "breast"], ["胰腺癌", "pancreatic"],
                ["日本", "Japan"], ["儿童", "pediatric"], ["二线"], ["一线"]]


def criteria_for(question):
    from .quantitative import has_form, requested_metrics
    groups = [g for g in ENTITY_GROUPS if any(has_form(f, question) for f in g)]
    # Specific study identifiers subsume generic CT041, never vice versa.
    if any(g[0].startswith("CT041-") for g in groups):
        groups = [g for g in groups if g[0] != "CT041"]
    return {"entities": groups, "scope": [g for g in SCOPE_GROUPS if any(has_form(f, question) for f in g)],
            "metrics": requested_metrics(question)}


def answer(store: EvidenceStore, question: str, *, enforce_criteria=True) -> dict:
    from .quantitative import extract, has_form
    from .verification import check_text
    question = question.strip()
    criteria = criteria_for(question)
    def refuse(reason):
        return {"mode": "insufficient", "q": question, "a": "证据不足，待验证。" + reason,
                "refs": [], "criteria": criteria, "missing": criteria["metrics"],
                "verification_scope": "internal_corpus_only"}
    if not question:
        return refuse("请输入靶点相关问题。")
    if enforce_criteria:
        # A supplied variant cannot be silently replaced by the active card.
        if store.key == "kras_g12c" and _re.search(r"\bkras\s*(?:p\.)?g12(?!c)[a-z]", question, _re.I):
            return refuse("当前为 KRAS G12C 卡片，问题指定了其他变体，请分别查询。")
        if store.key == "cldn18_2" and _re.search(r"(?:cldn|claudin)\s*18\.([013-9])", question, _re.I):
            return refuse("当前为 CLDN18.2 卡片，不能替代其他亚型。")
    eligible = []
    assessments = []
    for e in store.entries:
        ctx = e["title"] + " " + " ".join(e["claims"]) + " " + e.get("clinical_scope", "")
        entity_ok = all(any(has_form(f, ctx) for f in group) for group in criteria["entities"])
        scope_ok = all(any(has_form(f, ctx) for f in group) for group in criteria["scope"])
        ok = not enforce_criteria or (entity_ok and scope_ok)
        assessments.append({"eid": e["id"], "assessment": "support" if ok else "insufficient_information",
                            "entity_match": entity_ok, "scope_match": scope_ok,
                            "method": "explicit_alias_rules_not_semantic_entailment"})
        if ok:
            eligible.append(e)
    if not eligible:
        return refuse("未找到同时覆盖所指定实体、人群或治疗范围的证据；请补充相应原始研究。")
    if criteria["metrics"]:
        if not criteria["entities"]:
            return refuse("请指定药物或试验名称；不能将不同研究的数值混为一个答案。")
        rows = [r for r in extract(eligible) if r["metric"] in criteria["metrics"]]
        found = {r["metric"] for r in rows}
        missing = sorted(set(criteria["metrics"])-found)
        if not rows:
            return refuse("这些证据未收录所问指标；未报告不等于数值为零。")
        chosen = list(dict.fromkeys((r["eid"], r["claim_index"]) for r in rows))
        text = "；".join(store.by_id[eid]["claims"][ci] + f" [{eid}]" for eid, ci in chosen) + "。"
        return {"mode": "partial" if missing else "quantitative", "q": question, "a": text,
                "refs": list(dict.fromkeys(eid for eid, _ in chosen)), "numeric_records": rows,
                "criteria": criteria, "assessments": assessments, "missing": missing,
                "verification": check_text(text, store.entries)}
    result = _legacy_answer(store, question)
    # A bank's narrative interpretations are not automatically verified facts.
    # Return the cited source claims, with the original wording retained.
    if result["mode"] != "insufficient":
        ids = set(result.get("refs", [])) & {e["id"] for e in eligible}
        if not ids:
            return refuse("最接近的证据没有覆盖问题范围。")
        if result["mode"] == "bank":
            text = "；".join(c+f" [{e['id']}]" for e in eligible if e["id"] in ids for c in e["claims"]) + "。"
        else:
            hits = store.retrieve(question, top_k=12, min_score=MIN_SCORE, max_per_eid=1)
            hits = [h for h in hits if h["eid"] in ids]
            text = "；".join(h["text"]+f" [{h['eid']}]" for h in hits)+"。"
            ids = {h["eid"] for h in hits}
        check = check_text(text, store.entries)
        if not check["ok"]:
            return refuse("引用核验未通过，原答案已阻断。")
        result.update(a=text, refs=sorted(ids), q=question, verification=check)
    result.update(criteria=criteria, assessments=assessments, missing=[])
    return result
