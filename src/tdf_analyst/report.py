"""Markdown grounding report (T9).

Renders the verified analysis with per-sentence labels + citations, the two-axis
score, and the critic-off vs critic-on baseline delta — the headline number that
proves the critic does something.
"""

from __future__ import annotations

from .schemas import AnalysisResult, ClaimLabel, Stage

_BADGE = {
    ClaimLabel.DIRECTLY_SUPPORTED: "FACT",
    ClaimLabel.REASONABLE_INFERENCE: "INSIGHT",
    ClaimLabel.SPECULATIVE: "UNSUPPORTED",
    ClaimLabel.CONTRADICTED: "CONTRADICTED",
}


def _pct(x: float) -> str:
    return f"{x:.0%}"


def _axis_line(result: AnalysisResult) -> str:
    line = (f"grounding **{_pct(result.grounding_pass_rate)}** | "
            f"insight **{_pct(result.insight_score)}** "
            f"({len(result.verdicts)} sentences, {result.rewrite_rounds} rewrites)")
    if result.is_bland:
        line += " — **BLAND: grounded restatement, no tactical insight**"
    return line


def render_analysis(result: AnalysisResult, stage: Stage) -> str:
    lines: list[str] = []
    if result.low_confidence:
        lines.append("> **LOW CONFIDENCE** — the critic exhausted its rewrites; "
                     "flagged sentences below could not be verified against the sources.\n")
    for v in result.verdicts:
        badge = _BADGE[v.label]
        cite = f" `[{v.cited_fact_id}]`" if v.cited_fact_id else ""
        if v.is_grounded:
            lines.append(f"{v.text} **`{badge}`**{cite}")
        else:
            lines.append(f"~~{v.text}~~ **`{badge}`** — {v.rationale}")
    return "\n\n".join(lines)


def render_report(stage: Stage, with_critic: AnalysisResult,
                  without_critic: AnalysisResult | None = None) -> str:
    """Full stage report; pass the critic-off arm to include the baseline delta."""
    out: list[str] = [f"# Grounding report — {stage.name}", ""]

    if without_critic is not None:
        delta = with_critic.grounding_pass_rate - without_critic.grounding_pass_rate
        out += [
            "## The number",
            "",
            f"**Grounding pass rate: {_pct(without_critic.grounding_pass_rate)} without "
            f"the critic → {_pct(with_critic.grounding_pass_rate)} with it "
            f"({delta:+.0%}).**",
            "",
            "| arm | grounding | insight | sentences | rewrites | flagged |",
            "|---|---|---|---|---|---|",
        ]
        for name, r in (("critic OFF (baseline)", without_critic),
                        ("critic ON", with_critic)):
            out.append(f"| {name} | {_pct(r.grounding_pass_rate)} | "
                       f"{_pct(r.insight_score)} | {len(r.verdicts)} | "
                       f"{r.rewrite_rounds} | {len(r.flagged)} |")
        out.append("")

    out += ["## Verified analysis (critic ON)", "", _axis_line(with_critic), "",
            render_analysis(with_critic, stage), ""]

    if without_critic is not None:
        out += ["## Baseline draft (critic OFF)", "", _axis_line(without_critic), "",
                render_analysis(without_critic, stage), ""]

    out += ["## Sources", ""]
    for s in stage.sources:
        out.append(f"- `{s.id}` — {s.name} (authority {int(s.authority)})")
    out += ["", "_Every sentence above carries a per-sentence verdict; grounded "
            "sentences cite the source id that supports them. Labels: FACT = "
            "directly supported; INSIGHT = reasonable inference from the sources; "
            "UNSUPPORTED / CONTRADICTED are shown struck through, never hidden._"]
    return "\n".join(out)
