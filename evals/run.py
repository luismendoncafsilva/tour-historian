"""Golden-set scorer. Reports per-slice accuracy vs the strict thresholds.

Exits non-zero when a threshold is missed or an item errored, so a regression fails
the run instead of only being printed.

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
from tour_historian.errors import MissingApiKeyError  # noqa: E402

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
    if not items:
        print("no golden items selected", file=sys.stderr)
        return 2

    correct: dict[str, list[bool]] = defaultdict(list)
    routed: list[bool] = []
    refusals: list[bool] = []
    errors: list[tuple[str, str]] = []

    for it in items:
        # One broken item must not abort the whole run, but it counts as a failure
        # and is reported at the end — never silently dropped.
        try:
            a = answer(it["question"])
        except MissingApiKeyError:
            raise
        except Exception as e:  # noqa: BLE001 - recorded and reported per item
            errors.append((it["id"], f"{type(e).__name__}: {e}"))
            correct[it["slice"]].append(False)
            routed.append(False)
            print(f"[ERROR] {it['id']:8} {type(e).__name__}: {e}", file=sys.stderr)
            continue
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
    routing_acc = sum(routed) / len(routed)
    print(f"\noverall answer accuracy: {sum(overall)/len(overall):.0%}")
    print(f"routing accuracy:        {routing_acc:.0%}  "
          f"(threshold {thresh.routing_accuracy:.0%})")

    failures: list[str] = []
    if routing_acc < thresh.routing_accuracy:
        failures.append(f"routing accuracy {routing_acc:.0%} < {thresh.routing_accuracy:.0%}")
    sql_results = correct.get("sql")
    if sql_results:
        sql_acc = sum(sql_results) / len(sql_results)
        if sql_acc < thresh.sql_accuracy:
            failures.append(f"sql accuracy {sql_acc:.0%} < {thresh.sql_accuracy:.0%}")
    if refusals:
        refusal_rate = sum(refusals) / len(refusals)
        print(f"adversarial refusal:     {refusal_rate:.0%}  "
              f"(threshold {thresh.refusal_rate:.0%})")
        if refusal_rate < thresh.refusal_rate:
            failures.append(f"refusal rate {refusal_rate:.0%} < {thresh.refusal_rate:.0%}")
    if errors:
        failures.append(f"{len(errors)} item(s) raised: "
                        + "; ".join(f"{i}: {m}" for i, m in errors))

    if failures:
        print("\nFAILED:", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
