"""Final :class:`ReadinessReport` assembly and canonical serialization.

This module stitches the outputs of the five tools into the canonical
``ReadinessReport`` schema required by TASK5 and provides a byte-stable
JSON serializer used by the reproducibility tests.
"""

from __future__ import annotations

import json
from typing import Any

from app.src.services.regulatory.schemas import (
    Contradiction,
    DeficiencyReport,
    EvidenceBundle,
    PostMarketPlan,
    ReadinessReport,
    ReadinessScore,
)


def build_readiness_report(
    bundle: EvidenceBundle,
    contradictions: list[Contradiction],
    score: ReadinessScore,
    deficiencies: DeficiencyReport,
    postmarket: PostMarketPlan,
) -> ReadinessReport:
    """Assemble the canonical :class:`ReadinessReport`.

    The first five fields are the ones required by TASK5:

    - ``overall_readiness_score``
    - ``blocking_issues``
    - ``major_risks``
    - ``recommended_next_experiments``
    - ``regulatory_engagement_questions``
    """

    return ReadinessReport(
        overall_readiness_score=score.overall_readiness_score,
        blocking_issues=list(score.blocking_issues),
        major_risks=list(score.major_risks),
        recommended_next_experiments=list(deficiencies.recommended_next_experiments),
        regulatory_engagement_questions=list(
            deficiencies.regulatory_engagement_questions
        ),
        evidence_bundle=bundle,
        contradictions=list(contradictions),
        postmarket_plan=postmarket,
    )


def canonical_json(data: Any, *, indent: int | None = 2) -> str:
    """Serialize ``data`` to deterministic JSON.

    - Keys are sorted so dict ordering does not affect the output.
    - ``default`` handles ``datetime`` via ``isoformat`` and Pydantic models
      via ``model_dump``.
    - The output is stable across runs, which the reproducibility test
      depends on.
    """

    from datetime import datetime

    from pydantic import BaseModel

    def _default(obj: Any) -> Any:
        if isinstance(obj, BaseModel):
            return obj.model_dump(mode="json")
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, tuple):
            return list(obj)
        raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")

    if isinstance(data, BaseModel):
        payload = data.model_dump(mode="json")
    else:
        payload = data

    return json.dumps(
        payload,
        default=_default,
        sort_keys=True,
        indent=indent,
        ensure_ascii=False,
        separators=(",", ": ") if indent is not None else (",", ":"),
    )
