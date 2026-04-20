"""Signed artifact manifest and immutable run snapshot writer.

Given a generated :class:`ReadinessReport`, ``sign_and_snapshot`` writes:

- ``readiness_report.json`` — canonical JSON of the report
- ``source_artifacts/<name>.json`` — copies of the raw upstream artifacts
  that went into the bundle (if provided)
- ``MANIFEST.json`` — each written file plus its SHA-256 digest, and a
  Merkle-style overall root computed from the sorted digests

All files are chmod'd read-only after writing so the snapshot is
immutable by convention (on a cooperating filesystem).
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Iterable

from app.src.services.regulatory.dashboard import render_dashboard
from app.src.services.regulatory.report import canonical_json
from app.src.services.regulatory.schemas import AdvisoryReview, ReadinessReport


def _sha256_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _merkle_root(digests: Iterable[str]) -> str:
    joined = "\n".join(sorted(digests)).encode("utf-8")
    return _sha256_of_bytes(joined)


def _chmod_readonly(path: Path) -> None:
    mode = os.stat(path).st_mode
    read_only = mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    os.chmod(path, read_only)


def sign_and_snapshot(
    report: ReadinessReport,
    run_id: str,
    out_dir: Path | str,
    source_artifacts: dict[str, dict] | None = None,
    *,
    include_dashboard: bool = True,
    advisory: AdvisoryReview | None = None,
) -> Path:
    """Write an immutable, signed snapshot of ``report`` under ``out_dir``.

    Parameters
    ----------
    report:
        The assembled :class:`ReadinessReport`.
    run_id:
        Stable identifier for this run. Must not already exist under
        ``out_dir`` — snapshots are write-once.
    out_dir:
        Parent directory; the snapshot is written to ``out_dir/<run_id>/``.
    source_artifacts:
        Optional mapping of ``{logical_name: raw_artifact_dict}``. When
        provided, each artifact is persisted under ``source_artifacts/``
        and included in the manifest, preserving full traceability.
    include_dashboard:
        When ``True`` (default), a rendered HTML dashboard is written
        alongside the report and included in the signed manifest.
    advisory:
        Optional :class:`AdvisoryReview` produced by
        :func:`~app.src.services.regulatory.advisory.review_endpoint_rationale`.
        When provided, it is persisted as ``advisory_review.json``, its
        SHA-256 is added to the manifest, and the rendered dashboard
        includes a clearly-marked advisory section. The advisory is
        **not** merged into the canonical report — canonical JSON and
        its digest are byte-identical regardless of this argument.

    Returns
    -------
    Path
        The path to the snapshot directory.
    """

    out_dir = Path(out_dir)
    snapshot_dir = out_dir / run_id
    if snapshot_dir.exists():
        raise FileExistsError(
            f"Snapshot directory already exists: {snapshot_dir}. "
            "Snapshots are immutable and write-once."
        )
    snapshot_dir.mkdir(parents=True)

    manifest_entries: list[dict[str, str]] = []

    report_bytes = (canonical_json(report) + "\n").encode("utf-8")
    report_path = snapshot_dir / "readiness_report.json"
    report_path.write_bytes(report_bytes)
    manifest_entries.append(
        {
            "path": "readiness_report.json",
            "sha256": _sha256_of_bytes(report_bytes),
            "size_bytes": str(len(report_bytes)),
        }
    )

    if advisory is not None:
        advisory_bytes = (
            advisory.model_dump_json(indent=2) + "\n"
        ).encode("utf-8")
        advisory_path = snapshot_dir / "advisory_review.json"
        advisory_path.write_bytes(advisory_bytes)
        manifest_entries.append(
            {
                "path": "advisory_review.json",
                "sha256": _sha256_of_bytes(advisory_bytes),
                "size_bytes": str(len(advisory_bytes)),
            }
        )

    if include_dashboard:
        dashboard_bytes = render_dashboard(
            report,
            title=f"Readiness Dashboard · {run_id}",
            advisory=advisory,
        ).encode("utf-8")
        dashboard_path = snapshot_dir / "readiness_report.html"
        dashboard_path.write_bytes(dashboard_bytes)
        manifest_entries.append(
            {
                "path": "readiness_report.html",
                "sha256": _sha256_of_bytes(dashboard_bytes),
                "size_bytes": str(len(dashboard_bytes)),
            }
        )

    if source_artifacts:
        sources_dir = snapshot_dir / "source_artifacts"
        sources_dir.mkdir()
        for logical_name, artifact in sorted(source_artifacts.items()):
            payload = (canonical_json(artifact) + "\n").encode("utf-8")
            filename = f"{logical_name}.json"
            (sources_dir / filename).write_bytes(payload)
            manifest_entries.append(
                {
                    "path": f"source_artifacts/{filename}",
                    "sha256": _sha256_of_bytes(payload),
                    "size_bytes": str(len(payload)),
                }
            )

    manifest_entries.sort(key=lambda entry: entry["path"])
    merkle_root = _merkle_root(entry["sha256"] for entry in manifest_entries)

    manifest = {
        "run_id": run_id,
        "files": manifest_entries,
        "merkle_root": merkle_root,
    }
    manifest_bytes = (
        json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    manifest_path = snapshot_dir / "MANIFEST.json"
    manifest_path.write_bytes(manifest_bytes)

    for file_path in sorted(snapshot_dir.rglob("*")):
        if file_path.is_file():
            _chmod_readonly(file_path)

    return snapshot_dir


def verify_snapshot(snapshot_dir: Path | str) -> bool:
    """Re-hash every file under ``snapshot_dir`` and verify the manifest.

    Returns ``True`` if every file's stored digest matches the file bytes
    and the recomputed Merkle root matches the stored one.
    """

    snapshot_dir = Path(snapshot_dir)
    manifest = json.loads((snapshot_dir / "MANIFEST.json").read_text("utf-8"))

    for entry in manifest["files"]:
        file_path = snapshot_dir / entry["path"]
        actual = _sha256_of_bytes(file_path.read_bytes())
        if actual != entry["sha256"]:
            return False

    recomputed = _merkle_root(entry["sha256"] for entry in manifest["files"])
    return recomputed == manifest["merkle_root"]
