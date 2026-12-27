"""Mechanical fidelity checks; these do not establish external factual truth."""
import re


def check_text(text, entries):
    # Full claim spans, not sentence fragments: a citation cannot validate only
    # a short suffix after a fabricated leading sentence.
    by_id = {e["id"]: e for e in entries}
    refs = re.findall(r"\[(E\d+)\]", text)
    unknown = sorted(set(refs)-set(by_id))
    residual = text
    matched = []
    pairs = sorted(((c, e["id"]) for e in entries for c in e["claims"]), key=lambda x: -len(x[0]))
    for claim, eid in pairs:
        pattern = re.escape(claim) + r"\s*\[" + eid + r"\]"
        n = len(re.findall(pattern, residual))
        if n:
            matched.extend([eid]*n)
            residual = re.sub(pattern, "", residual)
    residual = re.sub(r"[\s；。;，,]+", "", residual)
    return {"ok": not unknown and not residual and bool(matched),
            "citation_count": len(refs), "matched_claim_count": len(matched),
            "unknown_refs": unknown, "residual": residual,
            "scope": "internal_corpus_fidelity_only"}


def check_card(card, entries):
    checks = [check_text(s["body"], entries) for s in card["sections"] if s.get("hits")]
    # Audit all rendered metadata, not only six body paragraphs.
    full = str({k: card.get(k) for k in ("verdict", "scores", "score_rationale", "go_nogo", "drugs", "sections")})
    ids = {e["id"] for e in entries}
    missing = sorted(set(re.findall(r"\[(E\d+)\]", full))-ids)
    for drug in card.get("drugs", []):
        missing.extend(e for e in drug.get("refs", []) if e not in ids)
    return {"ok": all(c["ok"] for c in checks) and not missing,
            "sections": checks, "missing_refs": sorted(set(missing)),
            "external_factual_accuracy": None, "external_review_status": "pending"}
