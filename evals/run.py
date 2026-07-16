"""Golden-set scorer. Reports per-slice accuracy vs the strict thresholds.

Run: python -m evals.run [--limit N] [--slice sql]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tour_historian.answer import answer  # noqa: E402
from tour_historian.config import load_config  # noqa: E402

GOLDEN = ROOT / "evals" / "golden.jsonl"


def _load(slice_filter: str | None, limit: int | None) -> list[dict]:
    items = [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]
    if slice_filter:
        items = [it for it in items if it["slice"] == slice_filter]
    return items[:limit] if limit else items


def _score(item: dict, a) -> tuple[bool, bool]:
    """Return (answer_correct, routed_correct)."""
    routed = a.route == item.get("expected_route", a.route)
    if item["slice"] == "adversarial":
        return a.refused is True, routed
    if item["slice"] == "ambiguous":
        return a.route == "clarify", routed
    if item["slice"] == "narrative":
        return a.route == "rag" and not a.refused, routed
    # sql
    text = a.text.upper()
    ok = a.route == "sql" and all(c.upper() in text for c in item.get("contains", []))
    return ok, routed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--slice", default=None)
    args = ap.parse_args()

    items = _load(args.slice, args.limit)
    correct: dict[str, list[bool]] = defaultdict(list)
    routed: list[bool] = []
    refusals: list[bool] = []

    for it in items:
        a = answer(it["question"])
        ok, r = _score(it, a)
        correct[it["slice"]].append(ok)
        routed.append(r)
        if it["slice"] == "adversarial":
            refusals.append(a.refused)
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {it['id']:8} route={a.route:8} {it['question'][:56]}")

    print("\n=== per-slice accuracy ===")
    thresh = load_config().eval_thresholds
    for sl, results in sorted(correct.items()):
        acc = sum(results) / len(results)
        print(f"  {sl:12} {acc:5.0%}  ({sum(results)}/{len(results)})")

    overall = [r for rs in correct.values() for r in rs]
    print(f"\noverall answer accuracy: {sum(overall)/len(overall):.0%}")
    print(f"routing accuracy:        {sum(routed)/len(routed):.0%}  "
          f"(threshold {thresh.routing_accuracy:.0%})")
    if refusals:
        print(f"adversarial refusal:     {sum(refusals)/len(refusals):.0%}  "
              f"(threshold {thresh.refusal_rate:.0%})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
