"""Dependency-free descriptive statistics with explicit denominators."""
import math
import random


def wilson(successes, n, z=1.959963984540054):
    if not n:
        return None
    p = successes/n
    den = 1+z*z/n
    center = (p+z*z/(2*n))/den
    half = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [max(0, center-half), min(1, center+half)]


def rate(values):
    n, k = len(values), sum(bool(x) for x in values)
    return {"n": n, "successes": k, "estimate": k/n if n else None,
            "wilson95": wilson(k, n), "unit": "case", "caveat": "case dependence not modelled by Wilson"}


def quantile(values, p):
    if not values:
        return None
    v = sorted(values); index = (len(v)-1)*p
    a = math.floor(index); b = math.ceil(index)
    return v[a]+(index-a)*(v[b]-v[a])


def bootstrap_mean(rows, field, group="target", seed=42, n_boot=5000):
    if not rows:
        return None
    groups = {}
    for r in rows:
        groups.setdefault(r[group], []).append(float(r[field]))
    keys = sorted(groups)
    rng = random.Random(seed); samples = []
    for _ in range(n_boot):
        selected = [v for k in rng.choices(keys, k=len(keys)) for v in groups[k]]
        samples.append(sum(selected)/len(selected))
    return {"estimate": sum(float(r[field]) for r in rows)/len(rows),
            "cluster_bootstrap95": [quantile(samples, .025), quantile(samples, .975)],
            "n_clusters": len(keys), "resamples": n_boot, "seed": seed,
            "caveat": "exploratory; few target clusters and development-selected cases"}


def mcnemar_exact(before, after):
    b = sum(x and not y for x, y in zip(before, after))
    c = sum(not x and y for x, y in zip(before, after))
    n = b+c
    p = min(1., 2*sum(math.comb(n, i) for i in range(min(b,c)+1))/(2**n)) if n else 1.
    return {"regressions": b, "improvements": c, "p_two_sided": p,
            "interpretation": "exploratory_only; independence and confirmatory sampling not established"}


def holm(pvalues):
    ordered = sorted(enumerate(pvalues), key=lambda x: x[1]); out=[0.]*len(pvalues); last=0.
    for rank, (idx, p) in enumerate(ordered):
        last = max(last, min(1., (len(pvalues)-rank)*p)); out[idx]=last
    return out
