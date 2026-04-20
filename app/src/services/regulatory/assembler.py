"""Evidence bundle assembler.

Takes a list of raw artifact dictionaries (as produced by upstream
discovery, retrospective, simulation, and trial-design tools) and merges
them into a typed :class:`~app.src.services.regulatory.schemas.EvidenceBundle`
with the three tiers separated.

Every block must carry complete provenance; any block missing one of the
five required provenance fields causes the whole assembly to fail with
:class:`MissingProvenanceError`. This is intentional: a dossier with
silently-dropped blocks is unauditable.
"""

from __future__ import annotations

from typing import Any, Iterable

from pydantic import ValidationError

from app.src.services.regulatory.errors import MissingProvenanceError
from app.src.services.regulatory.schemas import (
    EvidenceBlock,
    EvidenceBundle,
    EvidenceTier,
)

REQUIRED_PROVENANCE_FIELDS = (
    "source_tool",
    "run_id",
    "version",
    "timestamp",
    "confidence_level",
)


def _missing_provenance_fields(provenance: Any) -> list[str]:
    if not isinstance(provenance, dict):
        return list(REQUIRED_PROVENANCE_FIELDS)
    missing: list[str] = []
    for field in REQUIRED_PROVENANCE_FIELDS:
        value = provenance.get(field, None)
        if value is None:
            missing.append(field)
            continue
        if isinstance(value, str) and value.strip() == "":
            missing.append(field)
    return missing


def _validate_block(raw: dict[str, Any], index: int) -> EvidenceBlock:
    provenance = raw.get("provenance")
    missing = _missing_provenance_fields(provenance)
    if missing:
        raise MissingProvenanceError(missing_fields=missing, block_index=index)
    try:
        return EvidenceBlock.model_validate(raw)
    except ValidationError as exc:
        # Re-check in case the underlying validator caught something that
        # structurally maps to a missing provenance field (e.g. empty string
        # that made it past the dict-level check).
        prov_errors = [
            e for e in exc.errors() if e.get("loc", (None,))[0] == "provenance"
        ]
        if prov_errors:
            fields = [
                str(e["loc"][1])
                for e in prov_errors
                if len(e.get("loc", ())) > 1
            ]
            raise MissingProvenanceError(
                missing_fields=fields or list(REQUIRED_PROVENANCE_FIELDS),
                block_index=index,
            ) from exc
        raise


def assemble_evidence_bundle(artifacts: Iterable[dict[str, Any]]) -> EvidenceBundle:
    """Merge raw artifacts into a tier-separated :class:`EvidenceBundle`.

    Parameters
    ----------
    artifacts:
        Iterable of raw artifact dictionaries. Each must follow the
        :class:`EvidenceBlock` schema, including a complete ``provenance``
        sub-object with the five required fields.

    Raises
    ------
    MissingProvenanceError
        If any block is missing one or more required provenance fields.
    pydantic.ValidationError
        If a block is structurally invalid for any other reason (e.g. unknown
        tier value, invalid ``confidence_level`` range).
    """

    buckets: dict[EvidenceTier, list[EvidenceBlock]] = {
        "observed_human": [],
        "retrospective_observational": [],
        "in_silico_synthetic": [],
    }

    for index, raw in enumerate(artifacts):
        block = _validate_block(raw, index)
        buckets[block.tier].append(block)

    return EvidenceBundle(
        observed_human=buckets["observed_human"],
        retrospective_observational=buckets["retrospective_observational"],
        in_silico_synthetic=buckets["in_silico_synthetic"],
    )
