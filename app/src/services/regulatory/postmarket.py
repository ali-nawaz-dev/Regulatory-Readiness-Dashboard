"""Post-market monitoring plan draft generator.

Post-market surveillance must be planned before submission because
safety interpretation evolves after approval. This module drafts an
active-surveillance plan anchored to the safety signals, endpoints, and
data sources visible in the assembled bundle.

The plan is a *draft* (to be refined with the pharmacovigilance team)
and is fully deterministic given the inputs.
"""

from __future__ import annotations

from app.src.services.regulatory.schemas import (
    EvidenceBundle,
    PostMarketPlan,
    ReadinessScore,
)


def _signals_from_bundle(bundle: EvidenceBundle) -> list[str]:
    signals: set[str] = set()
    for block in bundle.iter_blocks():
        if block.safety_signal:
            signals.add(f"{block.endpoint}: investigator-flagged safety signal")
        payload_signals = block.payload.get("monitor_signals")
        if isinstance(payload_signals, list):
            for signal in payload_signals:
                if isinstance(signal, str) and signal.strip():
                    signals.add(signal.strip())
    if not signals:
        signals.update(
            {
                "serious adverse events",
                "treatment-emergent adverse events of special interest",
                "mortality attributable to indication",
            }
        )
    return sorted(signals)


def _data_sources_from_bundle(bundle: EvidenceBundle) -> list[str]:
    sources: set[str] = set()
    for block in bundle.iter_blocks():
        declared = block.payload.get("data_sources")
        if isinstance(declared, list):
            for source in declared:
                if isinstance(source, str) and source.strip():
                    sources.add(source.strip())
    if bundle.retrospective_observational:
        sources.add("electronic health records")
        sources.add("claims database")
    if bundle.observed_human:
        sources.add("post-market registry")
        sources.add("spontaneous adverse event reports")
    if not sources:
        sources.update(
            {
                "spontaneous adverse event reports",
                "post-market registry",
            }
        )
    return sorted(sources)


def _cadence(score: ReadinessScore) -> str:
    if score.blocking_issues:
        return "monthly until blocking issues are resolved"
    if score.overall_readiness_score < 0.6:
        return "monthly for the first year, quarterly thereafter"
    if score.overall_readiness_score < 0.8:
        return "quarterly for the first two years, semi-annually thereafter"
    return "semi-annually with annual aggregate safety reports"


def _escalation_thresholds(
    bundle: EvidenceBundle, score: ReadinessScore
) -> dict[str, object]:
    has_high_risk_population = any(
        block.payload.get("high_risk_population") is True
        for block in bundle.iter_blocks()
    )
    base_serious_ae_rate = 0.005 if has_high_risk_population else 0.01
    penalty = 0.5 if score.blocking_issues else 1.0
    return {
        "serious_ae_rate_per_patient_year": round(
            base_serious_ae_rate * penalty, 6
        ),
        "signal_confirmation_threshold_events": 3 if has_high_risk_population else 5,
        "mortality_escalation_threshold": "any treatment-related death",
        "review_board_convention": (
            "convene safety review board if any escalation threshold is met "
            "for two consecutive reporting periods"
        ),
    }


def draft_postmarket_plan(
    bundle: EvidenceBundle, score: ReadinessScore
) -> PostMarketPlan:
    """Draft a :class:`PostMarketPlan` from bundle context and readiness score."""

    return PostMarketPlan(
        signals_to_monitor=_signals_from_bundle(bundle),
        data_sources=_data_sources_from_bundle(bundle),
        cadence=_cadence(score),
        escalation_thresholds=_escalation_thresholds(bundle, score),
    )
