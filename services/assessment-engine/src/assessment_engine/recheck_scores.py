"""Human-vs-human agreement from review-desk's weekly blind re-checks (TR-2).

Input: ``GET /rechecks/pairs`` of review-desk (IDs and verdicts only). Output: a score
block labelled ``human-recheck``, written on its own and never mixed with the
human-labelled golden-set scores, the synthetic scores or any model score.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

VERDICTS = ("met", "partially-met", "not-met", "not-applicable", "unable-to-determine")


def scores(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    usable = [
        p
        for p in pairs
        if p.get("first_verdict") in VERDICTS and p.get("second_verdict") in VERDICTS
    ]
    agree = sum(p["first_verdict"] == p["second_verdict"] for p in usable)
    by_first: dict[str, dict[str, int]] = {}
    for p in usable:
        entry = by_first.setdefault(p["first_verdict"], {"pairs": 0, "agree": 0})
        entry["pairs"] += 1
        entry["agree"] += p["first_verdict"] == p["second_verdict"]
    confusion = Counter(f"{p['first_verdict']} -> {p['second_verdict']}" for p in usable)
    return {
        "label_source": "human-recheck",
        "note": "Blind second review of accepted findings: human-vs-human agreement, "
        "reported on its own (never mixed with golden-set, synthetic or model scores).",
        "pairs": len(usable),
        "agreement": round(agree / len(usable), 4) if usable else None,
        "by_first_verdict": dict(sorted(by_first.items())),
        "disagreements": {
            k: v
            for k, v in sorted(confusion.items())
            if "->" in k and k.split(" -> ")[0] != k.split(" -> ")[1]
        },
    }


def markdown(block: dict[str, Any]) -> str:
    agreement = "-" if block["agreement"] is None else f"{block['agreement']:.0%}"
    lines = [
        "# Blind re-check: human-vs-human agreement",
        "",
        f"{block['note']}",
        "",
        f"- Pairs: {block['pairs']}",
        f"- Agreement: {agreement}",
        "",
        "| First verdict | Pairs | Same second verdict |",
        "|---|---|---|",
        *[f"| {v} | {e['pairs']} | {e['agree']} |" for v, e in block["by_first_verdict"].items()],
    ]
    return "\n".join(lines) + "\n"
