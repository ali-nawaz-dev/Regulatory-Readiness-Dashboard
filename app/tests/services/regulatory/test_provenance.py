"""Provenance rejection tests (TASK5 required test #1)."""

from __future__ import annotations

import copy

import pytest

from app.src.services.regulatory import MissingProvenanceError, assemble_evidence_bundle
from app.src.services.regulatory.assembler import REQUIRED_PROVENANCE_FIELDS


def test_fixture_block_rejected_when_run_id_empty(
    discovery_missing_provenance_artifact: dict,
) -> None:
    with pytest.raises(MissingProvenanceError) as excinfo:
        assemble_evidence_bundle([discovery_missing_provenance_artifact])
    assert "run_id" in excinfo.value.missing_fields
    assert "timestamp" in excinfo.value.missing_fields


@pytest.mark.parametrize("field", list(REQUIRED_PROVENANCE_FIELDS))
def test_assembler_rejects_each_missing_required_field(
    discovery_artifact: dict, field: str
) -> None:
    artifact = copy.deepcopy(discovery_artifact)
    artifact["provenance"].pop(field)

    with pytest.raises(MissingProvenanceError) as excinfo:
        assemble_evidence_bundle([artifact])

    assert field in excinfo.value.missing_fields


@pytest.mark.parametrize("field", ["source_tool", "run_id", "version"])
def test_assembler_rejects_empty_string_provenance(
    discovery_artifact: dict, field: str
) -> None:
    artifact = copy.deepcopy(discovery_artifact)
    artifact["provenance"][field] = ""

    with pytest.raises(MissingProvenanceError) as excinfo:
        assemble_evidence_bundle([artifact])

    assert field in excinfo.value.missing_fields


def test_assembler_reports_block_index_of_first_offender(
    discovery_artifact: dict, retrospective_artifact: dict
) -> None:
    bad = copy.deepcopy(retrospective_artifact)
    bad["provenance"].pop("timestamp")

    with pytest.raises(MissingProvenanceError) as excinfo:
        assemble_evidence_bundle([discovery_artifact, bad])

    assert excinfo.value.block_index == 1
