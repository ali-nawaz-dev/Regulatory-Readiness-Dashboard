"""Contradiction detection tests (TASK5 required test #2)."""

from __future__ import annotations

from app.src.services.regulatory import (
    assemble_evidence_bundle,
    check_contradictions,
)


def test_happy_path_has_no_contradictions(happy_path_artifacts: list[dict]) -> None:
    bundle = assemble_evidence_bundle(happy_path_artifacts)
    contradictions = check_contradictions(bundle)
    assert contradictions == []


def test_effect_direction_conflict_is_detected(
    happy_path_artifacts: list[dict],
    retrospective_contradiction_artifact: dict,
) -> None:
    # The extra retrospective block disagrees with the simulation block on
    # overall_survival effect direction.
    bundle = assemble_evidence_bundle(
        [*happy_path_artifacts, retrospective_contradiction_artifact]
    )
    contradictions = check_contradictions(bundle)

    kinds = {c.kind for c in contradictions}
    assert "effect_direction_conflict" in kinds

    direction_conflicts = [
        c for c in contradictions if c.kind == "effect_direction_conflict"
    ]
    assert all(c.severity == "high" for c in direction_conflicts)
    involved_ids = {bid for c in direction_conflicts for bid in c.block_ids}
    assert "retro-contradiction-001" in involved_ids
    # Both the simulation and the trial-design block are on overall_survival
    # with positive effect, so both should be flagged against the new
    # contradictory retrospective block.
    assert "sim-001" in involved_ids
    assert "trial-001" in involved_ids


def test_tier_overreach_flagged_when_human_and_synthetic_disagree(
    happy_path_artifacts: list[dict],
) -> None:
    # Flip the simulation block to contradict the observed-human trial.
    artifacts = [dict(a) for a in happy_path_artifacts]
    for artifact in artifacts:
        if artifact["block_id"] == "sim-001":
            artifact["effect_direction"] = "negative"

    bundle = assemble_evidence_bundle(artifacts)
    contradictions = check_contradictions(bundle)
    kinds = {c.kind for c in contradictions}
    assert "tier_overreach" in kinds


def test_dose_range_disagreement_flagged(
    happy_path_artifacts: list[dict],
) -> None:
    # Move the trial's dose range entirely outside the simulation range.
    artifacts = [dict(a) for a in happy_path_artifacts]
    for artifact in artifacts:
        if artifact["block_id"] == "trial-001":
            artifact["dose_range"] = [100.0, 200.0]

    bundle = assemble_evidence_bundle(artifacts)
    contradictions = check_contradictions(bundle)
    kinds = {c.kind for c in contradictions}
    assert "dose_range_disagreement" in kinds


def test_contradiction_output_is_stable(
    happy_path_artifacts: list[dict],
    retrospective_contradiction_artifact: dict,
) -> None:
    bundle = assemble_evidence_bundle(
        [*happy_path_artifacts, retrospective_contradiction_artifact]
    )
    first = check_contradictions(bundle)
    second = check_contradictions(bundle)
    assert [c.model_dump() for c in first] == [c.model_dump() for c in second]
