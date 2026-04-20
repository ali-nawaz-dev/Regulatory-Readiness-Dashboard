"""Readiness score reproducibility tests (TASK5 required test #3)."""

from __future__ import annotations

import copy

from app.src.services.regulatory import (
    assemble_evidence_bundle,
    build_readiness_report,
    canonical_json,
    check_contradictions,
    draft_postmarket_plan,
    generate_deficiency_report,
    score_readiness,
)


def _run_pipeline(artifacts: list[dict]):
    bundle = assemble_evidence_bundle(artifacts)
    contradictions = check_contradictions(bundle)
    score = score_readiness(bundle, contradictions)
    deficiencies = generate_deficiency_report(bundle, contradictions, score)
    postmarket = draft_postmarket_plan(bundle, score)
    report = build_readiness_report(
        bundle, contradictions, score, deficiencies, postmarket
    )
    return score, report


def test_score_is_identical_across_runs(happy_path_artifacts: list[dict]) -> None:
    score_a, _ = _run_pipeline(copy.deepcopy(happy_path_artifacts))
    score_b, _ = _run_pipeline(copy.deepcopy(happy_path_artifacts))
    assert score_a.model_dump() == score_b.model_dump()
    assert score_a.overall_readiness_score == score_b.overall_readiness_score


def test_canonical_report_is_byte_identical(happy_path_artifacts: list[dict]) -> None:
    _, report_a = _run_pipeline(copy.deepcopy(happy_path_artifacts))
    _, report_b = _run_pipeline(copy.deepcopy(happy_path_artifacts))
    assert canonical_json(report_a) == canonical_json(report_b)


def test_score_invariant_under_input_order(happy_path_artifacts: list[dict]) -> None:
    # Reversing the artifact list should not change the score, because the
    # scorer sees tier-separated buckets and its criterion scorers do not
    # depend on intra-bucket order.
    original = copy.deepcopy(happy_path_artifacts)
    reversed_artifacts = list(reversed(copy.deepcopy(happy_path_artifacts)))
    score_original, _ = _run_pipeline(original)
    score_reversed, _ = _run_pipeline(reversed_artifacts)
    assert (
        score_original.overall_readiness_score
        == score_reversed.overall_readiness_score
    )
    assert score_original.criterion_scores == score_reversed.criterion_scores


def test_weight_change_changes_score(happy_path_artifacts: list[dict]) -> None:
    bundle = assemble_evidence_bundle(copy.deepcopy(happy_path_artifacts))
    contradictions = check_contradictions(bundle)
    default_score = score_readiness(bundle, contradictions)
    skewed_weights = {
        "preclinical_rationale": 1.0,
        "trial_methods": 0.0,
        "statistical_analysis": 0.0,
        "safety_update": 0.0,
        "labeling_logic": 0.0,
        "rwe_support": 0.0,
        "midd_support": 0.0,
    }
    skewed_score = score_readiness(bundle, contradictions, weights=skewed_weights)
    # The two overall scores must differ when weights differ materially.
    assert (
        default_score.overall_readiness_score != skewed_score.overall_readiness_score
    )
