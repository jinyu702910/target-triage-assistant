# -*- coding: utf-8 -*-
"""语料与知识单元加载：证据条目 + 靶点元数据。
知识图谱最小实现：每条证据挂载 level（L1-L6 层级）、sections（关联卡片字段）、
claims（原子事实句）。claim 是检索与生成的最小单元。
"""
import json
import re
from pathlib import Path

CORPUS_DIR = Path(__file__).resolve().parent.parent / "corpus"
LEVEL_PRIORITY = {"L1": 5, "L2": 4, "L3": 3, "L4": 2, "L5": 1, "L6": 1}

_LATIN_FORM = re.compile(r"[a-z0-9\.\-\+/]+", re.I)


def _form_present(form: str, text_lower: str) -> bool:
    """同义词形式是否出现在文本中：拉丁形式按词边界匹配（避免 os 命中 dose），
    中文形式按子串匹配。"""
    if _LATIN_FORM.fullmatch(form):
        return re.search(r"(?<![a-z0-9])" + re.escape(form.lower()) + r"(?![a-z0-9])",
                         text_lower) is not None
    return form.lower() in text_lower


def synonym_expansion(text: str, synonyms: dict) -> str:
    """索引侧同义词扩展：条目中任一形式出现 → 补全其余形式。
    桥接中英药名（佐妥昔单抗↔zolbetuximab）与缩写（PFS↔mPFS），
    解决语料只用英文名而用户用中文名提问导致的零覆盖漏检。"""
    t = text.lower()
    extra = []
    for key, vals in synonyms.items():
        forms = [key, *vals]
        if any(_form_present(f, t) for f in forms):
            extra.extend(f for f in forms if not _form_present(f, t))
    return " ".join(extra)


def load_meta() -> dict:
    """深度挖掘靶点（meta.json）+ Open Targets 长尾自动画像（meta_db.json）。
    深度挖掘条目优先；自动画像带 auto=True 标记，供 UI/报告区分核验等级。"""
    meta = json.loads((CORPUS_DIR / "meta.json").read_text(encoding="utf-8"))
    auto_path = CORPUS_DIR / "meta_db.json"
    if auto_path.exists():
        for k, v in json.loads(auto_path.read_text(encoding="utf-8")).items():
            meta.setdefault(k, v)
    return meta


def resolve_target(query: str) -> str | None:
    """两阶段匹配：先全库精确匹配（防止「CD20」被 ENPP3 的别名「CD203c」
    以子串规则截胡），再退回子串模糊匹配。"""
    q = query.strip().lower()
    meta = load_meta()
    names_of = {k: [m["name"].lower(), k.replace("_", " "),
                    *[a.lower() for a in m["aliases"]]] for k, m in meta.items()}
    for key, names in names_of.items():  # 第一遍：精确
        if any(q == n for n in names if n):
            return key
    for key, names in names_of.items():  # 第二遍：子串
        if any(q in n or n in q for n in names if n):
            return key
    return None


class EvidenceStore:
    """一个靶点的证据池：检索对象为 claim 级知识单元。"""

    def __init__(self, target_key: str):
        meta = load_meta()
        if target_key not in meta:
            raise KeyError(f"未知靶点: {target_key}")
        self.meta = meta[target_key]
        self.key = target_key
        self.entries = []
        for line in (CORPUS_DIR / self.meta["corpus"]).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                self.entries.append(json.loads(line))
        self.by_id = {e["id"]: e for e in self.entries}
        # 展开为 claim 级检索单元
        self.units = []
        for e in self.entries:
            for c in e["claims"]:
                self.units.append({
                    "eid": e["id"], "level": e["level"], "kind": e["kind"],
                    "title": e["title"], "ref": e["ref"], "sections": e["sections"],
                    "text": c,
                })
        from .bm25 import BM25
        # 索引文档 = 条目上下文（标题+全部claims）+ 本claim + 同义词扩展：
        # 使单条 claim 能被其所属证据的实体名（药名/试验名）检索到；
        # 同义词扩展桥接中英药名与缩写（佐妥昔单抗↔zolbetuximab、PFS↔mPFS）
        self.synonyms = self.meta.get("synonyms", {})
        self.index_docs = []
        for u in self.units:
            ctx = u["title"] + " " + " ".join(self.by_id[u["eid"]]["claims"])
            self.index_docs.append(ctx + " " + u["text"] + " "
                                   + synonym_expansion(ctx, self.synonyms))
        self.index = BM25(self.index_docs)
        # 可选向量后端：加载失败即能力缺口，退回纯 BM25（不静默，见 vector.capability_note）
        self.vector = None
        try:
            from .vector import VectorIndex
            self.vector = VectorIndex(self.index_docs)
        except Exception:
            self.vector = None

    def retrieve(self, query: str, section: str | None = None, top_k: int = 5,
                 min_score: float = 1.0, max_per_eid: int = 1) -> list:
        bm25_scores = self.index.score(query)
        if self.vector is not None:
            # 混合检索：BM25 按 query 内最大值归一后与余弦相似度等权融合；
            # min_score 阈值仍作用在 BM25 分上（保证词面证据地板不变），向量只改变排序
            cos = self.vector.score(query)
            peak = max(bm25_scores) or 1.0
            scores = [0.5 * (s / peak) + 0.5 * c for s, c in zip(bm25_scores, cos)]
        else:
            peak = max(bm25_scores) or 1.0
            scores = [s / peak for s in bm25_scores]
        # 证据级别由硬排序改为小幅加分（SOP Step 2 的柔性实现）：
        # L1 最高 +0.25，保证相关性为主、同级时高可信证据优先
        scores = [s + 0.05 * LEVEL_PRIORITY.get(u["level"], 0)
                  for s, u in zip(scores, self.units)]
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        seen, out = {}, []
        for i in ranked:
            u = self.units[i]
            if bm25_scores[i] < min_score:
                break
            if section and section not in u["sections"]:
                continue
            if seen.get(u["eid"], 0) >= max_per_eid:  # 控制同一证据占比，保证来源多样性
                continue
            seen[u["eid"]] = seen.get(u["eid"], 0) + 1
            out.append({**u, "score": round(bm25_scores[i], 3),
                        "hybrid": round(scores[i], 3)})
            if len(out) >= top_k:
                break
        return out
