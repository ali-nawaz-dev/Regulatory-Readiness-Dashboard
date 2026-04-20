"""Canonical Pydantic schemas for the regulatory evidence packager.

The schemas in this module define the contract that upstream tools must
satisfy before their outputs can be merged into a regulatory dossier.

The central object is :class:`ReadinessReport`, whose first five fields
match the canonical ``readiness_report`` schema required by TASK5:

- ``overall_readiness_score``
- ``blocking_issues``
- ``major_risks``
- ``recommended_next_experiments``
- ``regulatory_engagement_questions``

Supporting sections (``evidence_bundle``, ``contradictions``,
``postmarket_plan``) follow after the required five so that the contract
is visible at a glance.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EvidenceTier = Literal[
    "observed_human",
    "retrospective_observational",
    "in_silico_synthetic",
]

ContradictionSeverity = Literal["low", "medium", "high"]


class Provenance(BaseModel):
    """Audit-anchor metadata attached to every evidence block."""

    model_config = ConfigDict(extra="forbid")

    source_tool: str = Field(..., min_length=1)
    run_id: str = Field(..., min_length=1)
    version: str = Field(..., min_length=1)
    timestamp: datetime
    confidence_level: float = Field(..., ge=0.0, le=1.0)


class EvidenceBlock(BaseModel):
    """A single unit of evidence contributed by an upstream tool."""

    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(..., min_length=1)
    tier: EvidenceTier
    endpoint: str = Field(..., min_length=1)
    claim: str = Field(..., min_length=1)
    effect_direction: Literal["positive", "negative", "null", "unknown"] = "unknown"
    dose_range: tuple[float, float] | None = None
    safety_signal: bool = False
    payload: dict[str, Any] = Field(default_factory=dict)
    provenance: Provenance

    @field_validator("dose_range")
    @classmethod
    def _validate_dose_range(
        cls, value: tuple[float, float] | None
    ) -> tuple[float, float] | None:
        if value is None:
            return None
        low, high = value
        if low > high:
            raise ValueError("dose_range low must be <= high")
        return (float(low), float(high))


class EvidenceBundle(BaseModel):
    """Typed, tier-separated container for all assembled evidence."""

    model_config = ConfigDict(extra="forbid")

    observed_human: list[EvidenceBlock] = Field(default_factory=list)
    retrospective_observational: list[EvidenceBlock] = Field(default_factory=list)
    in_silico_synthetic: list[EvidenceBlock] = Field(default_factory=list)

    def iter_blocks(self) -> list[EvidenceBlock]:
        return [
            *self.observed_human,
            *self.retrospective_observational,
            *self.in_silico_synthetic,
        ]


class Contradiction(BaseModel):
    """A detected inconsistency across two or more evidence blocks."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(..., min_length=1)
    severity: ContradictionSeverity
    block_ids: list[str] = Field(..., min_length=2)
    explanation: str = Field(..., min_length=1)


class ReadinessScore(BaseModel):
    """Intermediate scoring artifact produced by :func:`score_readiness`."""

    model_config = ConfigDict(extra="forbid")

    overall_readiness_score: float = Field(..., ge=0.0, le=1.0)
    blocking_issues: list[str] = Field(default_factory=list)
    major_risks: list[str] = Field(default_factory=list)
    criterion_scores: dict[str, float] = Field(default_factory=dict)


class DeficiencyReport(BaseModel):
    """Actionable remediation derived from bundle + contradictions + score."""

    model_config = ConfigDict(extra="forbid")

    recommended_next_experiments: list[str] = Field(default_factory=list)
    regulatory_engagement_questions: list[str] = Field(default_factory=list)


class PostMarketPlan(BaseModel):
    """Draft active-surveillance plan for the post-market phase."""

    model_config = ConfigDict(extra="forbid")

    signals_to_monitor: list[str] = Field(default_factory=list)
    data_sources: list[str] = Field(default_factory=list)
    cadence: str = Field(..., min_length=1)
    escalation_thresholds: dict[str, Any] = Field(default_factory=dict)


class RationaleAssessment(BaseModel):
    """LLM-produced assessment of the rationale strength for one endpoint."""

    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(..., min_length=1)
    endpoint: str = Field(..., min_length=1)
    rationale_strength: Literal["strong", "moderate", "weak", "unknown"]
    reasoning: str = Field(..., min_length=1)
    suggested_improvements: list[str] = Field(default_factory=list)


class AdvisoryProvenance(BaseModel):
    """Audit-anchor metadata for an LLM-generated advisory."""

    model_config = ConfigDict(extra="forbid")

    model: str = Field(..., min_length=1)
    temperature: float = Field(..., ge=0.0, le=2.0)
    prompt_sha256: str = Field(..., min_length=64, max_length=64)
    timestamp: datetime
    status: Literal["ok", "skipped_no_api_key", "skipped_no_blocks", "error"]
    error_message: str | None = None


class AdvisoryReview(BaseModel):
    """LLM-generated advisory review of endpoint rationale.

    This artifact is explicitly *outside* the canonical
    :class:`ReadinessReport`. It is informational only; the deterministic
    scoring, contradiction detection, and gating in the readiness report
    do not consume or depend on it. Keeping LLM output here (rather than
    on :class:`ReadinessReport`) preserves the byte-for-byte
    reproducibility required by TASK5.
    """

    model_config = ConfigDict(extra="forbid")

    provenance: AdvisoryProvenance
    overall_comment: str = ""
    assessments: list[RationaleAssessment] = Field(default_factory=list)


class ReadinessReport(BaseModel):
    """The canonical final artifact returned to regulatory stakeholders.

    The first five fields are the canonical ``readiness_report`` schema
    required by TASK5 and are declared without defaults so that a report
    missing any of them is rejected at validation time. Empty lists are
    allowed for the list-typed fields; absence is not.
    """

    model_config = ConfigDict(extra="forbid")

    overall_readiness_score: float = Field(..., ge=0.0, le=1.0)
    blocking_issues: list[str]
    major_risks: list[str]
    recommended_next_experiments: list[str]
    regulatory_engagement_questions: list[str]

    evidence_bundle: EvidenceBundle
    contradictions: list[Contradiction] = Field(default_factory=list)
    postmarket_plan: PostMarketPlan
