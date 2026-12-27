"""Conservative identity resolution: aliases never erase explicit variants."""
import re
import unicodedata


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).lower()).replace("_", "")


def resolve(query, meta):
    q = normalize(query)
    if not q:
        return None
    # A gene-level request cannot stand in for a particular mutant / isoform.
    forbidden = {"kras", "cldn18", "claudin18"}
    if q in forbidden:
        return None
    variants = re.findall(r"(?:kras)?(?:p\.)?([a-z]\d{1,4}[a-z])", q)
    isoforms = re.findall(r"(?:cldn|claudin)18[.\-]?(\d+)", q)
    names = {}
    for key, m in meta.items():
        forms = [normalize(v) for v in [m["name"], key, *m["aliases"]]]
        forms = [v for v in forms if v and v not in forbidden]
        if key == "kras_g12c" and variants and any(v != "g12c" for v in variants):
            continue
        if key == "cldn18_2" and isoforms and any(v != "2" for v in isoforms):
            continue
        names[key] = forms
    exact = [k for k, forms in names.items() if q in forms]
    if len(exact) == 1:
        return exact[0]
    # Whole Latin tokens, never arbitrary substring prefixes. Chinese aliases
    # are allowed in a sentence; multiple identities require user disambiguation.
    found = set()
    for k, forms in names.items():
        for form in forms:
            pattern = r"(?<![a-z0-9])" + re.escape(form) + r"(?![a-z0-9])"
            if (re.search(pattern, q) if re.fullmatch(r"[a-z0-9.+/\-]+", form)
                    else form in q):
                found.add(k)
    return next(iter(found)) if len(found) == 1 else None
