# -*- coding: utf-8 -*-
"""向量检索后端（可选能力，target_v2 风格：不可用时显式降级为能力缺口，不静默）。
模型优先级：
  1. 环境变量 TARGET_RAG_EMBED（=off 强制关闭；=模型名/路径 指定模型）；
  2. 项目内置模型 models/bge-small-zh-v1.5（随交接包分发，离线可用）；
  3. HuggingFace 下载 BAAI/bge-small-zh-v1.5（512 维，约 100MB，需网络或镜像）。
"""
import os
from pathlib import Path

_BUNDLED = Path(__file__).resolve().parent.parent / "models" / "bge-small-zh-v1.5"
_env = os.environ.get("TARGET_RAG_EMBED")
if _env:
    _MODEL_NAME = _env
elif _BUNDLED.exists():
    _MODEL_NAME = str(_BUNDLED)          # 内置模型优先：开箱即用，无需下载
else:
    _MODEL_NAME = "BAAI/bge-small-zh-v1.5"
_backend = None
_capability_note = None


def capability_note() -> str | None:
    """None 表示向量能力可用；否则返回缺口说明（写入报告/拒答，不静默）。"""
    return _capability_note


def _load():
    global _backend, _capability_note
    if _MODEL_NAME.lower() == "off":
        _capability_note = "vector backend disabled by TARGET_RAG_EMBED=off"
        return None
    if _backend is not None or _capability_note is not None:
        return _backend
    try:
        from sentence_transformers import SentenceTransformer
        _backend = SentenceTransformer(_MODEL_NAME)
    except Exception as e:  # 无网络/无依赖 → 能力缺口，系统退回纯 BM25
        _capability_note = f"vector backend unavailable ({type(e).__name__}: {e}); fell back to BM25-only"
    return _backend


class VectorIndex:
    """对同一批索引文档计算归一化 embedding，余弦相似度 = 点积。"""

    def __init__(self, docs: list):
        import numpy as np
        model = _load()
        if model is None:
            raise RuntimeError(_capability_note)
        self.np = np
        self.emb = model.encode(docs, normalize_embeddings=True,
                                show_progress_bar=False).astype("float32")

    def score(self, query: str) -> "list[float]":
        model = _load()
        q = model.encode([query], normalize_embeddings=True,
                         show_progress_bar=False).astype("float32")[0]
        return (self.emb @ q).tolist()


def available() -> bool:
    return _load() is not None
