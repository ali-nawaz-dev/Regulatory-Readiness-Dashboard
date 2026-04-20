"""Immutable snapshot + signed manifest tests (TASK5 bonus)."""

from __future__ import annotations

import copy
import json
import os
import stat
from pathlib import Path

import pytest

from app.src.services.regulatory import (
    assemble_evidence_bundle,
    build_readiness_report,
    check_contradictions,
    draft_postmarket_plan,
    generate_deficiency_report,
    score_readiness,
    sign_and_snapshot,
    verify_snapshot,
)


def _build(artifacts: list[dict]):
    bundle = assemble_evidence_bundle(artifacts)
    contradictions = check_contradictions(bundle)
    score = score_readiness(bundle, contradictions)
    deficiencies = generate_deficiency_report(bundle, contradictions, score)
    postmarket = draft_postmarket_plan(bundle, score)
    return build_readiness_report(
        bundle, contradictions, score, deficiencies, postmarket
    )


def test_snapshot_writes_manifest_and_is_read_only(
    happy_path_artifacts: list[dict], tmp_path: Path
) -> None:
    report = _build(copy.deepcopy(happy_path_artifacts))
    sources = {
        artifact["block_id"]: artifact for artifact in happy_path_artifacts
    }
    snapshot_dir = sign_and_snapshot(
        report, run_id="run-0001", out_dir=tmp_path, source_artifacts=sources
    )

    assert (snapshot_dir / "readiness_report.json").is_file()
    assert (snapshot_dir / "MANIFEST.json").is_file()
    source_dir = snapshot_dir / "source_artifacts"
    assert source_dir.is_dir()
    assert {p.name for p in source_dir.iterdir()} == {
        f"{block_id}.json" for block_id in sources
    }

    for file_path in snapshot_dir.rglob("*"):
        if file_path.is_file():
            mode = os.stat(file_path).st_mode
            assert not mode & stat.S_IWUSR
            assert not mode & stat.S_IWGRP
            assert not mode & stat.S_IWOTH


def test_snapshot_manifest_digests_match_file_contents(
    happy_path_artifacts: list[dict], tmp_path: Path
) -> None:
    report = _build(copy.deepcopy(happy_path_artifacts))
    snapshot_dir = sign_and_snapshot(
        report, run_id="run-0002", out_dir=tmp_path
    )
    assert verify_snapshot(snapshot_dir) is True

    manifest = json.loads((snapshot_dir / "MANIFEST.json").read_text("utf-8"))
    assert manifest["run_id"] == "run-0002"
    assert manifest["merkle_root"]
    assert any(
        entry["path"] == "readiness_report.json" for entry in manifest["files"]
    )


def test_snapshot_is_write_once(
    happy_path_artifacts: list[dict], tmp_path: Path
) -> None:
    report = _build(copy.deepcopy(happy_path_artifacts))
    sign_and_snapshot(report, run_id="run-0003", out_dir=tmp_path)
    with pytest.raises(FileExistsError):
        sign_and_snapshot(report, run_id="run-0003", out_dir=tmp_path)
