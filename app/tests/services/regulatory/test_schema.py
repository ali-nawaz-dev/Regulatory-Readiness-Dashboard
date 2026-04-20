"""Schema integrity tests (TASK5 deliverables clause: schema integrity)."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from app.src.services.regulatory import (
    assemble_evidence_bundle,
    build_readiness_report,
    check_contradictions,
    draft_postmarket_plan,
    generate_deficiency_report,
    score_readiness,
)
from app.src.services.regulatory.schemas import (
    EvidenceBlock,
    Provenance,
    ReadinessReport,
)

REQUIRED_TOP_LEVEL_FIELDS = (
    "overall_readiness_score",
    "blocking_issues",
    "major_risks",
    "recommended_next_experiments",
    "regulatory_engagement_questions",
)


def _build_report(artifacts: list[dict]) -> ReadinessReport:
    bundle = assemble_evidence_bundle(artifacts)
    contradictions = check_contradictions(bundle)
    score = score_readiness(bundle, contradictions)
    deficiencies = generate_deficiency_report(bundle, contradictions, score)
    postmarket = draft_postmarket_plan(bundle, score)
    return build_readiness_report(
        bundle, contradictions, score, deficiencies, postmarket
    )


def test_report_exposes_the_five_required_fields(
    happy_path_artifacts: list[dict],
) -> None:
    report = _build_report(copy.deepcopy(happy_path_artifacts))
    data = report.model_dump()
    for field in REQUIRED_TOP_LEVEL_FIELDS:
        assert field in data


def test_report_round_trips_through_pydantic(
    happy_path_artifacts: list[dict],
) -> None:
    report = _build_report(copy.deepcopy(happy_path_artifacts))
    roundtripped = ReadinessReport.model_validate(report.model_dump(mode="json"))
    assert roundtripped.model_dump(mode="json") == report.model_dump(mode="json")


@pytest.mark.parametrize("field", list(REQUIRED_TOP_LEVEL_FIELDS))
def test_report_rejected_when_required_field_missing(
    happy_path_artifacts: list[dict], field: str
) -> None:
    report = _build_report(copy.deepcopy(happy_path_artifacts))
    payload = report.model_dump(mode="json")
    payload.pop(field)
    with pytest.raises(ValidationError):
        ReadinessReport.model_validate(payload)


def test_confidence_level_range_enforced() -> None:
    base = {
        "source_tool": "t",
        "run_id": "r",
        "version": "1",
        "timestamp": "2026-01-01T00:00:00+00:00",
        "confidence_level": 0.5,
    }
    Provenance.model_validate(base)
    with pytest.raises(ValidationError):
        Provenance.model_validate({**base, "confidence_level": 1.5})
    with pytest.raises(ValidationError):
        Provenance.model_validate({**base, "confidence_level": -0.1})


def test_tier_must_be_one_of_three() -> None:
    with pytest.raises(ValidationError):
        EvidenceBlock.model_validate(
            {
                "block_id": "b1",
                "tier": "not_a_tier",
                "endpoint": "x",
                "claim": "y",
                "provenance": {
                    "source_tool": "t",
                    "run_id": "r",
                    "version": "1",
                    "timestamp": "2026-01-01T00:00:00+00:00",
                    "confidence_level": 0.5,
                },
            }
        )


def test_bundle_exposes_three_separated_tiers(
    happy_path_artifacts: list[dict],
) -> None:
    bundle = assemble_evidence_bundle(copy.deepcopy(happy_path_artifacts))
    data = bundle.model_dump()
    assert set(data.keys()) == {
        "observed_human",
        "retrospective_observational",
        "in_silico_synthetic",
    }
    # The happy-path fixtures place blocks in all three tiers.
    assert len(data["observed_human"]) >= 1
    assert len(data["retrospective_observational"]) >= 1
    assert len(data["in_silico_synthetic"]) >= 1
