"""Regulatory evidence packaging and readiness auditing toolchain.

Public API:

- ``assemble_evidence_bundle`` — merge upstream artifacts into a typed bundle.
- ``check_contradictions`` — rule-based contradiction detection across the bundle.
- ``score_readiness`` — deterministic weighted scoring with hard gates.
- ``generate_deficiency_report`` — actionable remediation and engagement questions.
- ``draft_postmarket_plan`` — post-market surveillance plan draft.
- ``build_readiness_report`` — assemble the canonical ``ReadinessReport``.
- ``review_endpoint_rationale`` — advisory LLM review (optional, never part of
  the canonical report and therefore never affects scoring or gating).

Every evidence block must carry provenance (``source_tool``, ``run_id``,
``version``, ``timestamp``, ``confidence_level``). Blocks are separated into
three tiers: observed human, retrospective observational, and
in-silico / synthetic.
"""

from app.src.services.regulatory.advisory import review_endpoint_rationale
from app.src.services.regulatory.assembler import assemble_evidence_bundle
from app.src.services.regulatory.consistency import check_contradictions
from app.src.services.regulatory.dashboard import render_dashboard
from app.src.services.regulatory.deficiency import generate_deficiency_report
from app.src.services.regulatory.errors import (
    ContradictionError,
    MissingProvenanceError,
)
from app.src.services.regulatory.policy import Policy, load_policy
from app.src.services.regulatory.postmarket import draft_postmarket_plan
from app.src.services.regulatory.report import build_readiness_report, canonical_json
from app.src.services.regulatory.snapshot import sign_and_snapshot, verify_snapshot
from app.src.services.regulatory.schemas import (
    AdvisoryProvenance,
    AdvisoryReview,
    Contradiction,
    DeficiencyReport,
    EvidenceBlock,
    EvidenceBundle,
    EvidenceTier,
    PostMarketPlan,
    Provenance,
    RationaleAssessment,
    ReadinessReport,
    ReadinessScore,
)
from app.src.services.regulatory.scoring import score_readiness

__all__ = [
    "assemble_evidence_bundle",
    "check_contradictions",
    "score_readiness",
    "generate_deficiency_report",
    "draft_postmarket_plan",
    "build_readiness_report",
    "canonical_json",
    "Policy",
    "load_policy",
    "sign_and_snapshot",
    "verify_snapshot",
    "render_dashboard",
    "MissingProvenanceError",
    "ContradictionError",
    "Provenance",
    "EvidenceBlock",
    "EvidenceBundle",
    "EvidenceTier",
    "Contradiction",
    "ReadinessScore",
    "DeficiencyReport",
    "PostMarketPlan",
    "ReadinessReport",
    "review_endpoint_rationale",
    "AdvisoryReview",
    "AdvisoryProvenance",
    "RationaleAssessment",
]
