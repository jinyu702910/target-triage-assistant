"""Auditable numeric extraction. No effect inference from unrelated studies."""
import re

METRICS = {
    "sample_size": ["样本量", "样本数", "入组人数", "入组多少", "多少例", "多少人"],
    "pfs": ["pfs", "无进展生存"],
    "os": ["os", "总生存"],
    "orr": ["orr", "客观缓解率"],
    "dcr": ["dcr", "疾病控制率"],
    "half_life": ["半衰期", "half-life"],
    "bioavailability": ["生物利用度", "bioavailability"],
}


def has_form(form, text):
    if re.fullmatch(r"[a-z0-9.+/\-]+", form, re.I):
        return bool(re.search(r"(?<![a-z0-9])m?" + re.escape(form) + r"(?![a-z0-9])", text, re.I))
    return form.lower() in text.lower()


def requested_metrics(question):
    return [k for k, forms in METRICS.items() if any(has_form(f, question) for f in forms)]


def extract(entries):
    rows = []
    patterns = [
        ("sample_size", r"(?:(?:n\s*=\s*)(\d+)|(\d+)例)", "人"),
        ("orr", r"(?<![a-z])ORR\s*(约|≥|≤|>|<)?\s*(\d+(?:\.\d+)?)%?(?:\s*(?:对|vs\.?|versus)\s*(\d+(?:\.\d+)?)%?)?", "%"),
        ("dcr", r"(?<![a-z])DCR\s*(约|≥|≤|>|<)?\s*(\d+(?:\.\d+)?)%?(?:\s*(?:对|vs\.?)\s*(\d+(?:\.\d+)?)%?)?", "%"),
        ("pfs", r"(?<![a-z])m?PFS\s*(约|≥|≤|>|<)?\s*(\d+(?:\.\d+)?)(?:\s*(?:对|vs\.?)\s*(\d+(?:\.\d+)?))?\s*个月", "月"),
        ("os", r"(?<![a-z])m?OS\s*(约|≥|≤|>|<)?\s*(\d+(?:\.\d+)?)(?:\s*(?:对|vs\.?)\s*(\d+(?:\.\d+)?))?\s*个月", "月"),
    ]
    for e in entries:
        for ci, claim in enumerate(e["claims"]):
            for metric, pattern, unit in patterns:
                for match in re.finditer(pattern, claim, re.I):
                    if metric == "sample_size":
                        value, comparator, qualifier = float(match[1] or match[2]), None, ""
                    else:
                        qualifier, value, comparator = match[1] or "", float(match[2]), float(match[3]) if match[3] else None
                    row = {"eid": e["id"], "claim_index": ci, "metric": metric,
                           "value": value, "comparator": comparator, "unit": unit,
                           "qualifier": qualifier, "quote": match[0],
                           "start": match.start(), "end": match.end(),
                           "context": claim, "title": e["title"], "ref": e["ref"],
                           "source_verification": e.get("source_verification", "pending_external_review"),
                           "population": None, "line_of_therapy": None,
                           "ci95": None, "ci_status": "not_extracted",
                           "interpretation": "语料摘编数值；人群与组别以完整上下文为准；不可跨试验直接排名"}
                    # Pair is within a single claim; descriptive difference only.
                    if comparator is not None and not qualifier and metric in {"pfs", "os"}:
                        row["descriptive_difference"] = round(value-comparator, 6)
                        row["difference_note"] = "同一句所报中位数之差，不是HR、不代表显著性或因果效应"
                    rows.append(row)
    return rows


def summarize(entries):
    rows = extract(entries)
    return {"evidence_count": len(entries), "claim_count": sum(len(e["claims"]) for e in entries),
            "numeric_record_count": len(rows), "numeric_evidence_count": len({r["eid"] for r in rows}),
            "externally_verified_count": sum(e.get("source_verification") == "human_verified" for e in entries),
            "records": rows}
