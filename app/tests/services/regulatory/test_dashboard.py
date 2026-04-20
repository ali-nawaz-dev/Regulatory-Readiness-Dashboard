"""Dashboard rendering tests (POC dashboard)."""

from __future__ import annotations

import copy

from app.src.services.regulatory import (
    assemble_evidence_bundle,
    build_readiness_report,
    check_contradictions,
    draft_postmarket_plan,
    generate_deficiency_report,
    render_dashboard,
    score_readiness,
)


def _build(artifacts: list[dict]):
    bundle = assemble_evidence_bundle(artifacts)
    contradictions = check_contradictions(bundle)
    score = score_readiness(bundle, contradictions)
    deficiencies = generate_deficiency_report(bundle, contradictions, score)
    postmarket = draft_postmarket_plan(bundle, score)
    return build_readiness_report(
        bundle, contradictions, score, deficiencies, postmarket
    )


def test_dashboard_is_self_contained_html(happy_path_artifacts: list[dict]) -> None:
    report = _build(copy.deepcopy(happy_path_artifacts))
    html = render_dashboard(report)
    assert html.startswith("<!doctype html>")
    assert "</html>" in html
    assert "<style>" in html
    assert "<script" not in html.lower()


def test_dashboard_exposes_required_sections(
    happy_path_artifacts: list[dict],
) -> None:
    report = _build(copy.deepcopy(happy_path_artifacts))
    html = render_dashboard(report)
    for marker in (
        "Major risks",
        "Recommended next experiments",
        "Regulatory engagement questions",
        "Evidence bundle",
        "Contradictions",
        "Post-market monitoring plan",
        "Observed human",
        "Retrospective observational",
        "In-silico / synthetic",
    ):
        assert marker in html


def test_dashboard_includes_overall_score(happy_path_artifacts: list[dict]) -> None:
    report = _build(copy.deepcopy(happy_path_artifacts))
    html = render_dashboard(report)
    # The score is rendered as a percentage with one decimal.
    expected = f"{report.overall_readiness_score * 100:.1f}%"
    assert expected in html


def test_dashboard_renders_blocking_banner_only_when_blocked(
    happy_path_artifacts: list[dict],
) -> None:
    report = _build(copy.deepcopy(happy_path_artifacts))
    html_ok = render_dashboard(report)
    assert "Blocking issues:" not in html_ok

    report_blocked = report.model_copy(
        update={"blocking_issues": ["missing_safety_update"]}
    )
    html_blocked = render_dashboard(report_blocked)
    assert "Blocking issues:" in html_blocked
    assert "missing_safety_update" in html_blocked


def test_dashboard_is_deterministic(happy_path_artifacts: list[dict]) -> None:
    report_a = _build(copy.deepcopy(happy_path_artifacts))
    report_b = _build(copy.deepcopy(happy_path_artifacts))
    assert render_dashboard(report_a) == render_dashboard(report_b)


def test_dashboard_escapes_user_content(happy_path_artifacts: list[dict]) -> None:
    artifacts = copy.deepcopy(happy_path_artifacts)
    for artifact in artifacts:
        if artifact["block_id"] == "trial-001":
            artifact["claim"] = "<script>alert('xss')</script>"
    report = _build(artifacts)
    html = render_dashboard(report)
    assert "<script>alert('xss')</script>" not in html
    assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;" in html
