"""Rule-based contradiction detection across an assembled evidence bundle.

These are deterministic detectors. Each inspects the bundle for a specific
class of inconsistency, emits zero or more :class:`Contradiction` records,
and never reads wall-clock time or external state.

Detectors implemented (mapping to the plan):

- ``_detect_effect_direction_conflicts``: two blocks on the same endpoint
  disagree on effect direction (e.g. ``positive`` vs ``negative``).
- ``_detect_endpoint_definition_mismatch``: blocks whose endpoint labels
  collide under a normalised form but whose ``payload.endpoint_definition``
  values differ.
- ``_detect_dose_range_disagreement``: preclinical (in-silico/synthetic)
  dose ranges disjoint from clinical (observed-human) dose ranges on the
  same endpoint.
- ``_detect_tier_overreach``: an in-silico claim contradicted by an
  observed-human block on the same endpoint (highest-severity class).
"""

from __future__ import annotations

from itertools import combinations

from app.src.services.regulatory.schemas import (
    Contradiction,
    EvidenceBlock,
    EvidenceBundle,
)

_CONFLICTING_DIRECTIONS = {"positive", "negative"}


def _normalise_endpoint(endpoint: str) -> str:
    return endpoint.strip().lower()


def _group_by_endpoint(
    blocks: list[EvidenceBlock],
) -> dict[str, list[EvidenceBlock]]:
    grouped: dict[str, list[EvidenceBlock]] = {}
    for block in blocks:
        grouped.setdefault(_normalise_endpoint(block.endpoint), []).append(block)
    return grouped


def _ranges_overlap(
    a: tuple[float, float] | None, b: tuple[float, float] | None
) -> bool:
    if a is None or b is None:
        return True
    return not (a[1] < b[0] or b[1] < a[0])


def _detect_effect_direction_conflicts(
    bundle: EvidenceBundle,
) -> list[Contradiction]:
    findings: list[Contradiction] = []
    grouped = _group_by_endpoint(bundle.iter_blocks())
    for endpoint, blocks in grouped.items():
        for left, right in combinations(blocks, 2):
            directions = {left.effect_direction, right.effect_direction}
            if directions == _CONFLICTING_DIRECTIONS:
                findings.append(
                    Contradiction(
                        kind="effect_direction_conflict",
                        severity="high",
                        block_ids=sorted([left.block_id, right.block_id]),
                        explanation=(
                            f"Blocks disagree on effect direction for endpoint "
                            f"'{endpoint}': {left.block_id}={left.effect_direction}, "
                            f"{right.block_id}={right.effect_direction}."
                        ),
                    )
                )
    return findings


def _detect_endpoint_definition_mismatch(
    bundle: EvidenceBundle,
) -> list[Contradiction]:
    findings: list[Contradiction] = []
    grouped = _group_by_endpoint(bundle.iter_blocks())
    for endpoint, blocks in grouped.items():
        defs: dict[str, list[str]] = {}
        for block in blocks:
            definition = block.payload.get("endpoint_definition")
            if not definition:
                continue
            defs.setdefault(str(definition).strip().lower(), []).append(block.block_id)
        if len(defs) > 1:
            all_ids = sorted({bid for ids in defs.values() for bid in ids})
            findings.append(
                Contradiction(
                    kind="endpoint_definition_mismatch",
                    severity="medium",
                    block_ids=all_ids,
                    explanation=(
                        f"Blocks reference endpoint '{endpoint}' under multiple "
                        f"definitions: {sorted(defs.keys())}."
                    ),
                )
            )
    return findings


def _detect_dose_range_disagreement(
    bundle: EvidenceBundle,
) -> list[Contradiction]:
    findings: list[Contradiction] = []
    for clinical in bundle.observed_human:
        if clinical.dose_range is None:
            continue
        for preclinical in bundle.in_silico_synthetic:
            if preclinical.dose_range is None:
                continue
            if _normalise_endpoint(clinical.endpoint) != _normalise_endpoint(
                preclinical.endpoint
            ):
                continue
            if not _ranges_overlap(clinical.dose_range, preclinical.dose_range):
                findings.append(
                    Contradiction(
                        kind="dose_range_disagreement",
                        severity="medium",
                        block_ids=sorted([clinical.block_id, preclinical.block_id]),
                        explanation=(
                            f"Clinical dose range {clinical.dose_range} disjoint from "
                            f"preclinical dose range {preclinical.dose_range} for "
                            f"endpoint '{clinical.endpoint}'."
                        ),
                    )
                )
    return findings


def _detect_tier_overreach(bundle: EvidenceBundle) -> list[Contradiction]:
    findings: list[Contradiction] = []
    for human in bundle.observed_human:
        if human.effect_direction not in _CONFLICTING_DIRECTIONS:
            continue
        for synthetic in bundle.in_silico_synthetic:
            if synthetic.effect_direction not in _CONFLICTING_DIRECTIONS:
                continue
            if _normalise_endpoint(human.endpoint) != _normalise_endpoint(
                synthetic.endpoint
            ):
                continue
            if human.effect_direction != synthetic.effect_direction:
                findings.append(
                    Contradiction(
                        kind="tier_overreach",
                        severity="high",
                        block_ids=sorted([human.block_id, synthetic.block_id]),
                        explanation=(
                            f"In-silico block '{synthetic.block_id}' claims effect "
                            f"'{synthetic.effect_direction}' on endpoint "
                            f"'{human.endpoint}' but observed-human block "
                            f"'{human.block_id}' observes "
                            f"'{human.effect_direction}'."
                        ),
                    )
                )
    return findings


def _deduplicate(findings: list[Contradiction]) -> list[Contradiction]:
    """Stable-deduplicate findings by (kind, tuple(block_ids))."""
    seen: set[tuple[str, tuple[str, ...]]] = set()
    unique: list[Contradiction] = []
    for finding in findings:
        key = (finding.kind, tuple(finding.block_ids))
        if key in seen:
            continue
        seen.add(key)
        unique.append(finding)
    return unique


def check_contradictions(bundle: EvidenceBundle) -> list[Contradiction]:
    """Run all detectors against ``bundle`` and return a stable list of findings.

    The output is deterministic: detectors are run in a fixed order, the
    per-detector output is order-preserving, and duplicates are removed using
    a stable pass.
    """

    findings: list[Contradiction] = []
    findings.extend(_detect_effect_direction_conflicts(bundle))
    findings.extend(_detect_endpoint_definition_mismatch(bundle))
    findings.extend(_detect_dose_range_disagreement(bundle))
    findings.extend(_detect_tier_overreach(bundle))
    return _deduplicate(findings)
