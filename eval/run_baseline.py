"""T6: critic-off vs critic-on baseline — the proof the critic does something.

Runs the SAME pipeline twice on a stage (only the critic toggled), scores both arms
with the same verifier, prints the delta, and writes the Markdown grounding report.
One command regenerates everything end-to-end (success criterion).

Usage (from repo root, venv active):
    python eval/run_baseline.py                      # default stage
    python eval/run_baseline.py --stage tdf2024-s14
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dotenv import find_dotenv, load_dotenv  # noqa: E402

load_dotenv(find_dotenv(usecwd=True))

from tdf_analyst.data import REPO_ROOT, load_stage  # noqa: E402
from tdf_analyst.graph import run_pipeline  # noqa: E402
from tdf_analyst.report import render_report  # noqa: E402
from tdf_analyst.retrieval import KBRetriever  # noqa: E402

REPORTS_DIR = REPO_ROOT / "reports"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", default="tdf2024-s14")
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()

    use_cache = not args.no_cache
    stage = load_stage(args.stage)
    retriever = KBRetriever()  # build the KB index once, share across arms

    print(f"running critic-OFF baseline on {args.stage} ...")
    off = run_pipeline(args.stage, critic_enabled=False,
                       retriever=retriever, use_cache=use_cache)
    print(f"  grounding {off.grounding_pass_rate:.0%} | insight {off.insight_score:.0%} "
          f"| {len(off.flagged)} unsupported")

    print(f"running critic-ON pipeline on {args.stage} ...")
    on = run_pipeline(args.stage, critic_enabled=True,
                      retriever=retriever, use_cache=use_cache)
    print(f"  grounding {on.grounding_pass_rate:.0%} | insight {on.insight_score:.0%} "
          f"| {on.rewrite_rounds} rewrites | {len(on.flagged)} flagged"
          f"{' | LOW CONFIDENCE' if on.low_confidence else ''}")

    delta = on.grounding_pass_rate - off.grounding_pass_rate
    print(f"\nBASELINE DELTA: {off.grounding_pass_rate:.0%} -> "
          f"{on.grounding_pass_rate:.0%} ({delta:+.0%}) grounding with the critic")

    REPORTS_DIR.mkdir(exist_ok=True)
    out_path = REPORTS_DIR / f"{args.stage}.md"
    out_path.write_text(render_report(stage, on, off), encoding="utf-8")
    print(f"report written: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
