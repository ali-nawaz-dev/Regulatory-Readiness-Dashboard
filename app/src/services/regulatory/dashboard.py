"""Static HTML dashboard renderer for :class:`ReadinessReport`.

The dashboard is a single self-contained HTML document with inlined CSS
and no JavaScript. This keeps the POC:

- deterministic (same input → byte-identical HTML) so it can live inside
  a signed run snapshot,
- archivable (one file, no runtime),
- zero extra dependencies (pure stdlib, no templating engine).

Rendered sections mirror the regulatory-dossier metaphor:

- Header band with overall readiness score and pass/borderline/fail label.
- Blocking issues banner (red) when any issue is present.
- Major risks, recommended next experiments, regulatory engagement
  questions.
- Tier-separated evidence inventory so the three tiers (observed human,
  retrospective observational, in-silico/synthetic) stay visually
  distinct.
- Contradictions with severity badges.
- Post-market monitoring plan summary.
"""

from __future__ import annotations

from html import escape
from typing import Any, Iterable

from app.src.services.regulatory.schemas import (
    AdvisoryReview,
    Contradiction,
    EvidenceBlock,
    EvidenceBundle,
    PostMarketPlan,
    ReadinessReport,
)

_CSS = """
:root {
  color-scheme: light;
  --bg: #f7f8fa;
  --card: #ffffff;
  --ink: #1b2430;
  --ink-muted: #5a6473;
  --accent: #2a5fb0;
  --good: #1e8d4e;
  --warn: #b5861e;
  --bad: #b22222;
  --border: #d7dbe0;
  --chip-bg: #eef2f7;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 32px;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: var(--bg);
  color: var(--ink);
}
h1, h2, h3 { margin: 0 0 12px 0; }
h1 { font-size: 22px; font-weight: 600; }
h2 { font-size: 16px; font-weight: 600; color: var(--ink); margin-top: 24px; }
h3 { font-size: 14px; font-weight: 600; color: var(--ink-muted); }
.card {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 20px;
  margin-bottom: 16px;
}
.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 24px;
  flex-wrap: wrap;
}
.score {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.score .value {
  font-size: 42px;
  font-weight: 700;
  letter-spacing: -0.5px;
}
.label {
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}
.label.pass { background: #dff5e6; color: var(--good); }
.label.borderline { background: #fbf0d6; color: var(--warn); }
.label.fail { background: #fbe0e0; color: var(--bad); }
.banner {
  border-left: 4px solid var(--bad);
  background: #fbe0e0;
  color: #5b1212;
  padding: 12px 16px;
  border-radius: 6px;
  margin-bottom: 16px;
}
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 16px;
}
ul.plain { list-style: none; padding: 0; margin: 0; }
ul.plain li {
  padding: 8px 0;
  border-bottom: 1px solid var(--border);
  font-size: 13.5px;
  line-height: 1.5;
}
ul.plain li:last-child { border-bottom: none; }
.empty { color: var(--ink-muted); font-style: italic; font-size: 13px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td {
  text-align: left;
  padding: 8px 10px;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}
th { color: var(--ink-muted); font-weight: 600; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; }
.chip {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  background: var(--chip-bg);
  color: var(--ink);
}
.chip.sev-high { background: #fbe0e0; color: var(--bad); }
.chip.sev-medium { background: #fbf0d6; color: var(--warn); }
.chip.sev-low { background: #e0eef7; color: var(--accent); }
.meta {
  color: var(--ink-muted);
  font-size: 12px;
  margin-top: 4px;
}
.tier-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
}
.footer {
  color: var(--ink-muted);
  font-size: 11px;
  margin-top: 24px;
  text-align: center;
}
.advisory-banner {
  background: #fff7e6;
  border: 1px dashed #b5861e;
  border-radius: 6px;
  padding: 10px 14px;
  font-size: 12px;
  color: #6b4e0b;
  margin-bottom: 12px;
}
.advisory-meta {
  color: var(--ink-muted);
  font-size: 11px;
  margin-bottom: 12px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.strength-strong { background: #dff5e6; color: var(--good); }
.strength-moderate { background: #e0eef7; color: var(--accent); }
.strength-weak { background: #fbe0e0; color: var(--bad); }
.strength-unknown { background: var(--chip-bg); color: var(--ink-muted); }
"""


def _score_label(score: float, blocking_issues: list[str]) -> tuple[str, str]:
    if blocking_issues:
        return ("fail", "blocked")
    if score >= 0.8:
        return ("pass", "submission-ready")
    if score >= 0.5:
        return ("borderline", "borderline")
    return ("fail", "not ready")


def _render_list(items: Iterable[str], empty_message: str) -> str:
    items = list(items)
    if not items:
        return f'<div class="empty">{escape(empty_message)}</div>'
    rows = "".join(f"<li>{escape(item)}</li>" for item in items)
    return f'<ul class="plain">{rows}</ul>'


def _render_blocks(
    blocks: list[EvidenceBlock], tier_label: str, empty_hint: str
) -> str:
    if not blocks:
        return (
            f'<div class="tier-heading"><h3>{escape(tier_label)}</h3></div>'
            f'<div class="empty">{escape(empty_hint)}</div>'
        )
    rows: list[str] = []
    for block in blocks:
        dose = (
            f"{block.dose_range[0]}–{block.dose_range[1]}"
            if block.dose_range is not None
            else "—"
        )
        safety = "yes" if block.safety_signal else "no"
        rows.append(
            "<tr>"
            f"<td><strong>{escape(block.block_id)}</strong><div class=\"meta\">"
            f"{escape(block.provenance.source_tool)} · v"
            f"{escape(block.provenance.version)} · run "
            f"{escape(block.provenance.run_id)}</div></td>"
            f"<td>{escape(block.endpoint)}</td>"
            f"<td>{escape(block.effect_direction)}</td>"
            f"<td>{dose}</td>"
            f"<td>{safety}</td>"
            f"<td>{block.provenance.confidence_level:.2f}</td>"
            f"<td>{escape(block.claim)}</td>"
            "</tr>"
        )
    body = "".join(rows)
    return (
        f'<div class="tier-heading"><h3>{escape(tier_label)}</h3>'
        f'<span class="chip">{len(blocks)} block'
        f'{"s" if len(blocks) != 1 else ""}</span></div>'
        "<table><thead><tr>"
        "<th>Block</th><th>Endpoint</th><th>Effect</th>"
        "<th>Dose range</th><th>Safety signal</th>"
        "<th>Confidence</th><th>Claim</th>"
        "</tr></thead>"
        f"<tbody>{body}</tbody></table>"
    )


def _render_bundle(bundle: EvidenceBundle) -> str:
    return (
        _render_blocks(
            bundle.observed_human,
            "Observed human",
            "No observed-human evidence.",
        )
        + _render_blocks(
            bundle.retrospective_observational,
            "Retrospective observational",
            "No retrospective observational evidence.",
        )
        + _render_blocks(
            bundle.in_silico_synthetic,
            "In-silico / synthetic",
            "No in-silico / synthetic evidence.",
        )
    )


def _render_contradictions(contradictions: list[Contradiction]) -> str:
    if not contradictions:
        return '<div class="empty">No contradictions detected.</div>'
    rows: list[str] = []
    for contradiction in contradictions:
        block_ids = ", ".join(escape(bid) for bid in contradiction.block_ids)
        rows.append(
            "<tr>"
            f'<td><span class="chip sev-{contradiction.severity}">'
            f"{escape(contradiction.severity)}</span></td>"
            f"<td>{escape(contradiction.kind)}</td>"
            f"<td>{block_ids}</td>"
            f"<td>{escape(contradiction.explanation)}</td>"
            "</tr>"
        )
    body = "".join(rows)
    return (
        "<table><thead><tr>"
        "<th>Severity</th><th>Kind</th><th>Blocks</th><th>Explanation</th>"
        "</tr></thead>"
        f"<tbody>{body}</tbody></table>"
    )


def _render_postmarket(plan: PostMarketPlan) -> str:
    thresholds_rows = "".join(
        f"<tr><td>{escape(str(key))}</td><td>{escape(_fmt(value))}</td></tr>"
        for key, value in sorted(plan.escalation_thresholds.items())
    )
    return (
        '<div class="grid">'
        "<div>"
        "<h3>Signals to monitor</h3>"
        f"{_render_list(plan.signals_to_monitor, 'No signals declared.')}"
        "</div>"
        "<div>"
        "<h3>Data sources</h3>"
        f"{_render_list(plan.data_sources, 'No data sources declared.')}"
        "</div>"
        "<div>"
        "<h3>Cadence</h3>"
        f'<div style="font-size:13.5px">{escape(plan.cadence)}</div>'
        "</div>"
        "<div>"
        "<h3>Escalation thresholds</h3>"
        f"<table><tbody>{thresholds_rows or ''}</tbody></table>"
        "</div>"
        "</div>"
    )


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def _render_advisory(advisory: AdvisoryReview) -> str:
    prov = advisory.provenance
    meta = (
        f"model={escape(prov.model)} · temperature={prov.temperature:g} · "
        f"prompt_sha256={escape(prov.prompt_sha256[:16])}… · "
        f"generated={escape(prov.timestamp.isoformat())} · "
        f"status={escape(prov.status)}"
    )
    status_banner = (
        '<div class="advisory-banner"><strong>AI-generated advisory.</strong> '
        "Informational only — not part of the canonical readiness report, "
        "not used in scoring or gating. Reviewers should treat this as "
        "commentary, not evidence."
        "</div>"
    )

    if prov.status == "skipped_no_api_key":
        body = (
            '<div class="empty">Advisory review was not run '
            "(no LLM client available).</div>"
        )
    elif prov.status == "skipped_no_blocks":
        body = (
            '<div class="empty">Advisory review was not run '
            "(no evidence blocks to assess).</div>"
        )
    elif prov.status == "error":
        body = (
            '<div class="empty">Advisory review failed: '
            f"{escape(prov.error_message or 'unknown error')}.</div>"
        )
    elif not advisory.assessments and not advisory.overall_comment:
        body = '<div class="empty">Advisory returned no assessments.</div>'
    else:
        rows: list[str] = []
        for assessment in advisory.assessments:
            improvements = (
                "<ul class=\"plain\">"
                + "".join(
                    f"<li>{escape(item)}</li>"
                    for item in assessment.suggested_improvements
                )
                + "</ul>"
                if assessment.suggested_improvements
                else '<div class="empty">None.</div>'
            )
            rows.append(
                "<tr>"
                f"<td><strong>{escape(assessment.block_id)}</strong></td>"
                f"<td>{escape(assessment.endpoint)}</td>"
                f'<td><span class="chip strength-{escape(assessment.rationale_strength)}">'
                f"{escape(assessment.rationale_strength)}</span></td>"
                f"<td>{escape(assessment.reasoning)}</td>"
                f"<td>{improvements}</td>"
                "</tr>"
            )
        overall_html = (
            f'<p style="font-size:13.5px; margin:8px 0 12px 0">'
            f"{escape(advisory.overall_comment)}</p>"
            if advisory.overall_comment
            else ""
        )
        table = (
            "<table><thead><tr>"
            "<th>Block</th><th>Endpoint</th><th>Rationale</th>"
            "<th>Reasoning</th><th>Suggested improvements</th>"
            "</tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>"
        )
        body = overall_html + table

    return (
        status_banner
        + f'<div class="advisory-meta">{meta}</div>'
        + body
    )


def render_dashboard(
    report: ReadinessReport,
    *,
    title: str = "Readiness Report",
    advisory: AdvisoryReview | None = None,
) -> str:
    """Render ``report`` to a self-contained HTML document.

    The output is deterministic: the same ``report`` always produces the
    same string. This makes the HTML safe to place inside a signed run
    snapshot.

    The optional ``advisory`` argument renders an additional
    **informational** section derived from an LLM review. It is always
    visually separated and clearly marked as advisory; it never
    influences scoring and, being optional with a default of ``None``,
    does not affect deterministic output for callers that don't pass it.
    """

    severity, label_text = _score_label(
        report.overall_readiness_score, report.blocking_issues
    )
    score_pct = f"{report.overall_readiness_score * 100:.1f}%"

    blocking_html = ""
    if report.blocking_issues:
        items = ", ".join(escape(i) for i in report.blocking_issues)
        blocking_html = (
            f'<div class="banner"><strong>Blocking issues:</strong> {items}</div>'
        )

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{escape(title)}</title>
  <style>{_CSS}</style>
</head>
<body>
  <div class="card header">
    <div>
      <h1>{escape(title)}</h1>
      <div class="meta">Regulatory readiness dashboard · {len(report.evidence_bundle.iter_blocks())} evidence block(s) across three tiers</div>
    </div>
    <div class="score">
      <span class="value">{score_pct}</span>
      <span class="label {severity}">{escape(label_text)}</span>
    </div>
  </div>

  {blocking_html}

  <div class="grid">
    <div class="card">
      <h2>Major risks</h2>
      {_render_list(report.major_risks, 'No major risks flagged.')}
    </div>
    <div class="card">
      <h2>Recommended next experiments</h2>
      {_render_list(report.recommended_next_experiments, 'No further experiments recommended.')}
    </div>
    <div class="card">
      <h2>Regulatory engagement questions</h2>
      {_render_list(report.regulatory_engagement_questions, 'No open engagement questions.')}
    </div>
  </div>

  <div class="card">
    <h2>Evidence bundle</h2>
    {_render_bundle(report.evidence_bundle)}
  </div>

  <div class="card">
    <h2>Contradictions</h2>
    {_render_contradictions(report.contradictions)}
  </div>

  <div class="card">
    <h2>Post-market monitoring plan</h2>
    {_render_postmarket(report.postmarket_plan)}
  </div>

  {('<div class="card"><h2>Advisory: endpoint rationale (LLM-generated)</h2>' + _render_advisory(advisory) + '</div>') if advisory is not None else ''}

  <div class="footer">Generated deterministically from the readiness report. Open this file directly in a browser.</div>
</body>
</html>
"""
    return html
