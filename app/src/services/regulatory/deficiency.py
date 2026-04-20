"""Deficiency report generator.

Produces an actionable remediation list and the set of open regulatory
engagement questions implied by the combination of bundle gaps,
unresolved contradictions, and readiness-score blocking issues.

Like the scorer, this module is deterministic: output depends only on the
inputs and the iteration order is stable.
"""

from __future__ import annotations

from app.src.services.regulatory.schemas import (
    Contradiction,
    DeficiencyReport,
    EvidenceBundle,
    ReadinessScore,
)


def _experiments_from_bundle_gaps(bundle: EvidenceBundle) -> list[str]:
    experiments: list[str] = []
    if not bundle.observed_human:
        experiments.append(
            "Conduct at least one controlled human study with a registered "
            "protocol and pre-specified primary endpoint."
        )
    if not bundle.retrospective_observational:
        experiments.append(
            "Run a retrospective observational analysis on an independent "
            "real-world cohort with documented bias diagnostics."
        )
    if not bundle.in_silico_synthetic:
        experiments.append(
            "Generate a model-informed in-silico evaluation (e.g. exposure-"
            "response or QSP) and qualify the model before use."
        )
    unqualified = [
        b
        for b in bundle.in_silico_synthetic
        if b.payload.get("qualified") is not True
    ]
    if unqualified:
        experiments.append(
            "Qualify the unqualified in-silico evidence blocks: "
            + ", ".join(sorted(b.block_id for b in unqualified))
        )
    missing_analysis_plan = [
        b
        for b in bundle.observed_human
        if b.payload.get("analysis_plan_prespecified") is not True
    ]
    if missing_analysis_plan:
        experiments.append(
            "Pre-specify and lock statistical analysis plans for: "
            + ", ".join(sorted(b.block_id for b in missing_analysis_plan))
        )
    return experiments


def _experiments_from_contradictions(
    contradictions: list[Contradiction],
) -> list[str]:
    actions: list[str] = []
    for contradiction in contradictions:
        if contradiction.severity == "high":
            actions.append(
                f"Resolve high-severity {contradiction.kind} across blocks "
                f"{contradiction.block_ids} with a confirmatory experiment."
            )
        elif contradiction.severity == "medium":
            actions.append(
                f"Reconcile {contradiction.kind} across blocks "
                f"{contradiction.block_ids} via sensitivity analysis or data "
                "harmonisation."
            )
    return actions


def _engagement_questions(
    bundle: EvidenceBundle,
    contradictions: list[Contradiction],
    score: ReadinessScore,
) -> list[str]:
    questions: list[str] = []
    if score.blocking_issues:
        questions.append(
            "Given the blocking issues identified "
            f"({sorted(score.blocking_issues)}), what pre-submission pathway "
            "does the agency recommend?"
        )
    if any(c.kind == "tier_overreach" for c in contradictions):
        questions.append(
            "How should we qualify in-silico predictions that currently "
            "disagree with observed human evidence before referencing them in "
            "labeling?"
        )
    if any(c.kind == "effect_direction_conflict" for c in contradictions):
        questions.append(
            "What is the agency's expected evidentiary standard to resolve "
            "conflicting effect-direction findings across studies?"
        )
    if not bundle.retrospective_observational:
        questions.append(
            "Would the agency accept an RWE-supported labeling claim in the "
            "absence of retrospective observational evidence, and under what "
            "conditions?"
        )
    if score.overall_readiness_score < 0.5 and not score.blocking_issues:
        questions.append(
            "Is a Type B meeting appropriate at the current readiness level "
            f"({score.overall_readiness_score}) to align on remaining "
            "evidence requirements?"
        )
    if not questions:
        questions.append(
            "Confirm that the current evidence package meets the agency's "
            "expectations for submission readiness."
        )
    return questions


def generate_deficiency_report(
    bundle: EvidenceBundle,
    contradictions: list[Contradiction],
    score: ReadinessScore,
) -> DeficiencyReport:
    """Derive a :class:`DeficiencyReport` from the assembled state.

    The output is deterministic; given the same inputs, the same lists are
    produced in the same order.
    """

    experiments = [
        *_experiments_from_bundle_gaps(bundle),
        *_experiments_from_contradictions(contradictions),
    ]
    questions = _engagement_questions(bundle, contradictions, score)

    return DeficiencyReport(
        recommended_next_experiments=experiments,
        regulatory_engagement_questions=questions,
    )
