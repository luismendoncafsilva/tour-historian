"""Measure the verifier's agreement against the hand-labeled gold set.

This is the eval-of-the-eval: before any writer/agent code exists, the verifier itself
must hit the agreement bar on claims a human labeled. Iterate freely against --split
tune; score --split holdout EXACTLY ONCE at the end (the reported number).

Usage (from repo root, venv active):
    python eval/run_verifier_eval.py --split tune
    python eval/run_verifier_eval.py --split holdout   # once, at the end
"""

from __future__ import annotations

import argparse
import io
import sys
from collections import Counter
from pathlib import Path

# Windows consoles default to cp1252, which can't encode accented rider names
# (Pogačar, etc.) — force UTF-8 stdout so the eval never crashes on its own output.
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dotenv import find_dotenv, load_dotenv  # noqa: E402

load_dotenv(find_dotenv(usecwd=True))  # picks up .env from repo or parent dir

from tdf_analyst.data import gold_by_split, load_gold_set, load_stage  # noqa: E402
from tdf_analyst.judge import Judge  # noqa: E402
from tdf_analyst.schemas import ClaimLabel, Split  # noqa: E402
from tdf_analyst.verify import verify_sentence  # noqa: E402

AGREEMENT_BAR = 0.80  # gate: verifier must reach this on tune before the writer exists


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["tune", "holdout"], default="tune")
    parser.add_argument("--no-cache", action="store_true", help="bypass the fixture cache")
    args = parser.parse_args()

    split = Split(args.split)
    claims = gold_by_split(load_gold_set(), split)
    stages = {c.stage_id: load_stage(c.stage_id) for c in claims}
    judge = Judge(use_cache=not args.no_cache)

    agree = 0
    confusion: Counter[tuple[str, str]] = Counter()
    misses: list[str] = []

    for claim in claims:
        verdict = verify_sentence(claim.sentence, stages[claim.stage_id], judge=judge)
        expected, got = claim.expected_label, verdict.label
        confusion[(expected.value, got.value)] += 1
        if got == expected:
            agree += 1
        else:
            misses.append(f"  [{claim.id}] expected {expected.value}, got {got.value}\n"
                          f"        \"{claim.sentence}\"\n"
                          f"        judge: {verdict.rationale[:160]}")

    total = len(claims)
    rate = agree / total if total else 0.0

    print(f"\nVERIFIER EVAL — split={split.value}  ({total} claims)")
    print(f"agreement: {agree}/{total} = {rate:.0%}   (bar: {AGREEMENT_BAR:.0%})")
    print("\nconfusion (expected -> got):")
    for (exp, got), n in sorted(confusion.items()):
        marker = " " if exp == got else "X"
        print(f"  {marker} {exp:22} -> {got:22} {n}")
    if misses:
        print("\nmisses:")
        print("\n".join(misses))

    if split == Split.HOLDOUT:
        print("\nNOTE: holdout is scored ONCE. This number is the reported one; do not tune against it.")

    ok = rate >= AGREEMENT_BAR
    print(f"\nGATE: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
