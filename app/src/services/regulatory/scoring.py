"""Deterministic readiness scoring.

``score_readiness`` is a pure function of ``(bundle, contradictions)``:

- no wall-clock reads,
- no randomness,
- no network access,
- identical inputs produce identical outputs (byte-for-byte when
  serialised via ``canonical_json``).

The scoring logic is intentionally simple and transparent so that the
output is auditable:

- Criterion scores are each in ``[0.0, 1.0]`` and are computed from
  counts / flags on the bundle and contradictions.
- The overall score is a weighted mean of criterion scores, then clipped
  to ``[0.0, 1.0]`` and rounded to 6 decimal places.
- Hard gates produce entries in ``blocking_issues``; each blocking issue
  forces the overall score to ``0.0``.
- Borderline problems (e.g. medium-severity contradictions) appear in
  ``major_risks`` without zeroing the score.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Mapping

from app.src.services.regulatory.schemas import (
    Contradiction,
    EvidenceBundle,
    ReadinessScore,
)

if TYPE_CHECKING:
    from app.src.services.regulatory.policy import Policy

# Weights are fixed in code for the required-path implementation. They sum to
# 1.0 to keep the overall score in [0, 1]. Externalising these to a policy
# file is the bonus described in the plan.
DEFAULT_WEIGHTS: dict[str, float] = {
    "preclinical_rationale": 0.15,
    "trial_methods": 0.20,
    "statistical_analysis": 0.15,
    "safety_update": 0.20,
    "labeling_logic": 0.10,
    "rwe_support": 0.10,
    "midd_support": 0.10,
}


def _clip(value: float) -> float:
    return max(0.0, min(1.0, value))


def _round(value: float) -> float:
    return round(value, 6)


def _has_safety_block(bundle: EvidenceBundle) -> bool:
    for block in bundle.observed_human:
        if block.safety_signal or "safety" in block.endpoint.lower():
            return True
        if block.payload.get("safety_reviewed") is True:
            return True
    return False


def _score_preclinical_rationale(bundle: EvidenceBundle) -> float:
    preclinical = bundle.in_silico_synthetic
    if not preclinical:
        return 0.0
    qualified = [
        b
        for b in preclinical
        if b.payload.get("qualified") is True
        or b.provenance.confidence_level >= 0.6
    ]
    return _clip(len(qualified) / max(len(preclinical), 1))


def _score_trial_methods(bundle: EvidenceBundle) -> float:
    human = bundle.observed_human
    if not human:
        return 0.0
    well_described = [
        b
        for b in human
        if b.payload.get("protocol_registered") is True
        and b.payload.get("primary_endpoint_defined") is True
    ]
    return _clip(len(well_described) / max(len(human), 1))


def _score_statistical_analysis(bundle: EvidenceBundle) -> float:
    human = bundle.observed_human
    if not human:
        return 0.0
    with_plan = [
        b for b in human if b.payload.get("analysis_plan_prespecified") is True
    ]
    return _clip(len(with_plan) / max(len(human), 1))


def _score_safety_update(bundle: EvidenceBundle) -> float:
    if not _has_safety_block(bundle):
        return 0.0
    human = bundle.observed_human
    reviewed = [b for b in human if b.payload.get("safety_reviewed") is True]
    base = 0.5 if reviewed else 0.2
    bonus = min(0.5, 0.1 * len(reviewed))
    return _clip(base + bonus)


def _score_labeling_logic(bundle: EvidenceBundle) -> float:
    labeled = [
        b
        for b in bundle.iter_blocks()
        if b.payload.get("labeling_rationale") not in (None, "")
    ]
    if not bundle.iter_blocks():
        return 0.0
    return _clip(len(labeled) / len(bundle.iter_blocks()))


def _score_rwe_support(bundle: EvidenceBundle) -> float:
    retro = bundle.retrospective_observational
    if not retro:
        return 0.0
    bias_checked = [
        b
        for b in retro
        if b.payload.get("bias_diagnostics_run") is True
    ]
    return _clip(len(bias_checked) / max(len(retro), 1))


def _score_midd_support(bundle: EvidenceBundle) -> float:
    synthetic = bundle.in_silico_synthetic
    if not synthetic:
        return 0.0
    midd_blocks = [
        b
        for b in synthetic
        if b.payload.get("midd_qualified") is True
        or b.payload.get("model_informed") is True
    ]
    return _clip(len(midd_blocks) / max(len(synthetic), 1))


_CRITERIA_SCORERS = {
    "preclinical_rationale": _score_preclinical_rationale,
    "trial_methods": _score_trial_methods,
    "statistical_analysis": _score_statistical_analysis,
    "safety_update": _score_safety_update,
    "labeling_logic": _score_labeling_logic,
    "rwe_support": _score_rwe_support,
    "midd_support": _score_midd_support,
}


def _identify_blocking_issues(
    bundle: EvidenceBundle,
    contradictions: list[Contradiction],
    policy: "Policy | None" = None,
) -> list[str]:
    require_human = True
    require_safety = True
    max_high_contradictions = 0
    if policy is not None:
        require_human = policy.hard_gates.require_observed_human_evidence
        require_safety = policy.hard_gates.require_safety_update
        max_high_contradictions = (
            policy.hard_gates.max_unresolved_high_severity_contradictions
        )

    issues: list[str] = []
    if require_human and not bundle.observed_human:
        issues.append("missing_observed_human_evidence")
    if require_safety and not _has_safety_block(bundle):
        issues.append("missing_safety_update")
    high_severity = [c for c in contradictions if c.severity == "high"]
    if len(high_severity) > max_high_contradictions:
        issues.append(
            "unresolved_high_severity_contradictions:"
            f"{len(high_severity)}"
        )
    return issues


def _identify_major_risks(
    bundle: EvidenceBundle, contradictions: list[Contradiction]
) -> list[str]:
    risks: list[str] = []
    medium = [c for c in contradictions if c.severity == "medium"]
    if medium:
        risks.append(f"medium_severity_contradictions:{len(medium)}")
    if not bundle.retrospective_observational:
        risks.append("no_retrospective_observational_evidence")
    unqualified_synth = [
        b
        for b in bundle.in_silico_synthetic
        if b.payload.get("qualified") is not True
        and b.provenance.confidence_level < 0.6
    ]
    if unqualified_synth:
        risks.append(f"unqualified_synthetic_evidence:{len(unqualified_synth)}")
    low_conf_human = [
        b for b in bundle.observed_human if b.provenance.confidence_level < 0.5
    ]
    if low_conf_human:
        risks.append(f"low_confidence_human_evidence:{len(low_conf_human)}")
    return risks


def score_readiness(
    bundle: EvidenceBundle,
    contradictions: list[Contradiction],
    weights: Mapping[str, float] | None = None,
    policy: "Policy | None" = None,
) -> ReadinessScore:
    """Compute a deterministic :class:`ReadinessScore` for the given inputs.

    Parameters
    ----------
    bundle:
        Assembled evidence bundle.
    contradictions:
        Findings from :func:`check_contradictions`. Passing an empty list is
        valid and represents "no detected contradictions".
    weights:
        Optional override of criterion weights. Defaults to
        :data:`DEFAULT_WEIGHTS`. Ignored if ``policy`` is provided.
    policy:
        Optional :class:`Policy` (loaded via
        :func:`app.src.services.regulatory.policy.load_policy`). When
        provided, its weights and hard-gate thresholds replace the
        in-code defaults. This is the machine-readable policy-file bonus
        from TASK5.
    """

    if policy is not None:
        active_weights: dict[str, float] = dict(policy.weights)
    elif weights is not None:
        active_weights = dict(weights)
    else:
        active_weights = dict(DEFAULT_WEIGHTS)

    total_weight = sum(active_weights.values())
    if total_weight <= 0:
        raise ValueError("Sum of scoring weights must be positive.")

    criterion_scores: dict[str, float] = {}
    weighted_sum = 0.0
    for name, scorer in _CRITERIA_SCORERS.items():
        raw = _clip(scorer(bundle))
        criterion_scores[name] = _round(raw)
        weighted_sum += raw * active_weights.get(name, 0.0)

    base_score = weighted_sum / total_weight

    blocking_issues = _identify_blocking_issues(bundle, contradictions, policy)
    major_risks = _identify_major_risks(bundle, contradictions)

    overall = 0.0 if blocking_issues else _clip(base_score)

    return ReadinessScore(
        overall_readiness_score=_round(overall),
        blocking_issues=blocking_issues,
        major_risks=major_risks,
        criterion_scores=criterion_scores,
    )
