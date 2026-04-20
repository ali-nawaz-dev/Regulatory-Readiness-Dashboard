"""Generate the example end-to-end readiness report from the mock evidence.

Running this script is the canonical way to (re)produce
``app/simulations/datasets/mock_evidence/readiness_report.example.json``.

Usage::

    python -m app.simulations.scripts.generate_readiness_example

The script is deterministic: re-running it on the same mock inputs must
produce byte-identical output.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.src.services.regulatory import (
    assemble_evidence_bundle,
    build_readiness_report,
    canonical_json,
    check_contradictions,
    draft_postmarket_plan,
    generate_deficiency_report,
    render_dashboard,
    score_readiness,
)

MOCK_DIR = (
    Path(__file__).resolve().parents[1] / "datasets" / "mock_evidence"
)
INCLUDED_FIXTURES = (
    "discovery.json",
    "retrospective.json",
    "simulation.json",
    "trial_design.json",
)
OUTPUT_FILE = MOCK_DIR / "readiness_report.example.json"
DASHBOARD_FILE = MOCK_DIR / "readiness_report.example.html"


def _load_artifacts() -> list[dict]:
    artifacts: list[dict] = []
    for name in INCLUDED_FIXTURES:
        with (MOCK_DIR / name).open("r", encoding="utf-8") as fh:
            artifacts.append(json.load(fh))
    return artifacts


def main() -> Path:
    artifacts = _load_artifacts()
    bundle = assemble_evidence_bundle(artifacts)
    contradictions = check_contradictions(bundle)
    score = score_readiness(bundle, contradictions)
    deficiencies = generate_deficiency_report(bundle, contradictions, score)
    postmarket = draft_postmarket_plan(bundle, score)
    report = build_readiness_report(
        bundle, contradictions, score, deficiencies, postmarket
    )
    OUTPUT_FILE.write_text(canonical_json(report) + "\n", encoding="utf-8")
    DASHBOARD_FILE.write_text(
        render_dashboard(report, title="CureForge Readiness Dashboard"),
        encoding="utf-8",
    )
    return OUTPUT_FILE, DASHBOARD_FILE


if __name__ == "__main__":
    report_path, dashboard_path = main()
    print(f"Wrote example readiness report to {report_path}")
    print(f"Wrote example dashboard to {dashboard_path}")
