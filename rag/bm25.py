# -*- coding: utf-8 -*-
"""极简 BM25 检索器（无第三方依赖）。
中文按字 unigram+bigram 切分，英文/数字按词切分，足够支撑演示语料的段落级检索。
"""
import math
import re
from collections import Counter

_LATIN = re.compile(r"[a-z0-9\.\-\+/]+", re.I)
_CJK = re.compile(r"[一-鿿]")


def tokenize(text: str) -> list:
    text = text.lower()
    toks = _LATIN.findall(text)
    chars = _CJK.findall(text)
    toks.extend(chars)
    toks.extend(a + b for a, b in zip(chars, chars[1:]))
    return toks


class BM25:
    def __init__(self, docs: list, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = docs
        self.tf = [Counter(tokenize(d)) for d in docs]
        self.dl = [sum(t.values()) for t in self.tf]
        self.avgdl = sum(self.dl) / max(len(self.dl), 1)
        df = Counter()
        for t in self.tf:
            df.update(t.keys())
        self.idf = {k: math.log(1 + (len(docs) - v + 0.5) / (v + 0.5))
                    for k, v in df.items()}

    def score(self, query: str) -> list:
        q = Counter(tokenize(query))
        out = []
        for i, tf in enumerate(self.tf):
            s = 0.0
            for term, qf in q.items():
                f = tf.get(term, 0)
                if not f:
                    continue
                idf = self.idf.get(term, 0.0)
                denom = f + self.k1 * (1 - self.b + self.b * self.dl[i] / max(self.avgdl, 1e-9))
                s += idf * f * (self.k1 + 1) / denom
            out.append(s)
        return out
