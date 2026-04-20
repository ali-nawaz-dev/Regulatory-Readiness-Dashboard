"""Policy loader and policy-driven scoring tests (TASK5 bonus)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from app.src.services.regulatory import (
    assemble_evidence_bundle,
    check_contradictions,
    load_policy,
    score_readiness,
)
from app.src.services.regulatory.policy import DEFAULT_POLICY_PATH


def test_default_policy_loads() -> None:
    policy = load_policy()
    assert policy.policy_version == "1.0.0"
    assert pytest.approx(sum(policy.weights.values()), rel=1e-9) == 1.0


def test_policy_version_allowlisted(tmp_path: Path) -> None:
    raw = json.loads(DEFAULT_POLICY_PATH.read_text())
    raw["policy_version"] = "99.99.99"
    bad_path = tmp_path / "bad_policy.json"
    bad_path.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        load_policy(bad_path)


def test_missing_policy_fails_loudly(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_policy(tmp_path / "does_not_exist.json")


def test_policy_weight_change_changes_score(
    happy_path_artifacts: list[dict], tmp_path: Path
) -> None:
    bundle = assemble_evidence_bundle(copy.deepcopy(happy_path_artifacts))
    contradictions = check_contradictions(bundle)

    default_policy = load_policy()
    default_score = score_readiness(bundle, contradictions, policy=default_policy)

    skewed = json.loads(DEFAULT_POLICY_PATH.read_text())
    skewed["weights"] = {
        name: (1.0 if name == "preclinical_rationale" else 0.0)
        for name in skewed["weights"]
    }
    skewed_path = tmp_path / "skewed_policy.json"
    skewed_path.write_text(json.dumps(skewed))
    skewed_policy = load_policy(skewed_path)

    skewed_score = score_readiness(bundle, contradictions, policy=skewed_policy)
    assert (
        default_score.overall_readiness_score != skewed_score.overall_readiness_score
    )


def test_policy_hard_gates_can_be_relaxed(
    happy_path_artifacts: list[dict], tmp_path: Path
) -> None:
    # Remove the observed-human block from the bundle, then load a policy
    # that does not require one. Score should not collapse to 0.
    reduced = [
        a for a in copy.deepcopy(happy_path_artifacts) if a["tier"] != "observed_human"
    ]
    bundle = assemble_evidence_bundle(reduced)
    contradictions = check_contradictions(bundle)

    relaxed = json.loads(DEFAULT_POLICY_PATH.read_text())
    relaxed["hard_gates"]["require_observed_human_evidence"] = False
    relaxed["hard_gates"]["require_safety_update"] = False
    relaxed_path = tmp_path / "relaxed_policy.json"
    relaxed_path.write_text(json.dumps(relaxed))
    relaxed_policy = load_policy(relaxed_path)

    score = score_readiness(bundle, contradictions, policy=relaxed_policy)
    assert "missing_observed_human_evidence" not in score.blocking_issues
    assert "missing_safety_update" not in score.blocking_issues
