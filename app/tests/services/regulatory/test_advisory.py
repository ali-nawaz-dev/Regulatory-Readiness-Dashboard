"""Tests for the optional LLM advisory layer.

The advisory module sits outside the deterministic scoring path. These
tests pin three properties:

1. Graceful skipping when no LLM is available (no OPENAI_API_KEY, no
   injected client) — the system must still return a valid
   :class:`AdvisoryReview`.
2. Full provenance on every advisory (model, temperature, prompt hash,
   timestamp, status).
3. Most importantly: running (or not running) the advisory must never
   change the canonical :class:`ReadinessReport` JSON — this is the
   boundary that preserves TASK5's reproducibility guarantee.
"""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace

import pytest

from app.src.services.regulatory import (
    AdvisoryReview,
    assemble_evidence_bundle,
    build_readiness_report,
    canonical_json,
    check_contradictions,
    draft_postmarket_plan,
    generate_deficiency_report,
    render_dashboard,
    review_endpoint_rationale,
    score_readiness,
    sign_and_snapshot,
)


class _StubLLMClient:
    """Minimal LangChain-style client returning a pre-baked JSON string."""

    def __init__(self, payload: dict | str) -> None:
        if isinstance(payload, dict):
            payload = json.dumps(payload)
        self._payload = payload
        self.calls: list[list[dict[str, str]]] = []

    def invoke(self, messages):
        self.calls.append(messages)
        return SimpleNamespace(content=self._payload)


class _BrokenLLMClient:
    def invoke(self, messages):
        raise RuntimeError("upstream LLM unavailable")


def _build_report(artifacts: list[dict]):
    bundle = assemble_evidence_bundle(artifacts)
    contradictions = check_contradictions(bundle)
    score = score_readiness(bundle, contradictions)
    deficiencies = generate_deficiency_report(bundle, contradictions, score)
    postmarket = draft_postmarket_plan(bundle, score)
    report = build_readiness_report(
        bundle, contradictions, score, deficiencies, postmarket
    )
    return bundle, report


def test_advisory_skipped_when_no_client_and_no_api_key(
    monkeypatch: pytest.MonkeyPatch, happy_path_artifacts: list[dict]
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    bundle, _ = _build_report(copy.deepcopy(happy_path_artifacts))

    advisory = review_endpoint_rationale(bundle)

    assert isinstance(advisory, AdvisoryReview)
    assert advisory.provenance.status == "skipped_no_api_key"
    assert advisory.assessments == []
    assert advisory.provenance.model
    assert advisory.provenance.temperature == 0.0
    assert len(advisory.provenance.prompt_sha256) == 64


def test_advisory_runs_with_stub_client_and_populates_assessments(
    happy_path_artifacts: list[dict],
) -> None:
    bundle, _ = _build_report(copy.deepcopy(happy_path_artifacts))
    block_ids = [b.block_id for b in bundle.iter_blocks()]

    client = _StubLLMClient(
        {
            "overall_comment": "Rationale is broadly defensible across tiers.",
            "assessments": [
                {
                    "block_id": block_ids[0],
                    "endpoint": bundle.iter_blocks()[0].endpoint,
                    "rationale_strength": "strong",
                    "reasoning": "The endpoint is clinically validated and "
                    "pre-specified.",
                    "suggested_improvements": ["Document blinding procedures"],
                },
                {
                    "block_id": block_ids[1],
                    "endpoint": bundle.iter_blocks()[1].endpoint,
                    "rationale_strength": "moderate",
                    "reasoning": "Retrospective design limits causal strength.",
                    "suggested_improvements": [],
                },
                {
                    "block_id": "does-not-exist",
                    "endpoint": "bogus",
                    "rationale_strength": "weak",
                    "reasoning": "Hallucinated block id — should be dropped.",
                    "suggested_improvements": [],
                },
            ],
        }
    )

    advisory = review_endpoint_rationale(bundle, client=client)

    assert advisory.provenance.status == "ok"
    assert advisory.overall_comment.startswith("Rationale is broadly")
    assert len(advisory.assessments) == 2
    returned_ids = {a.block_id for a in advisory.assessments}
    assert returned_ids == {block_ids[0], block_ids[1]}
    assert len(client.calls) == 1


def test_advisory_handles_client_errors_without_raising(
    happy_path_artifacts: list[dict],
) -> None:
    bundle, _ = _build_report(copy.deepcopy(happy_path_artifacts))

    advisory = review_endpoint_rationale(bundle, client=_BrokenLLMClient())

    assert advisory.provenance.status == "error"
    assert advisory.provenance.error_message
    assert advisory.assessments == []


def test_advisory_handles_malformed_json_gracefully(
    happy_path_artifacts: list[dict],
) -> None:
    bundle, _ = _build_report(copy.deepcopy(happy_path_artifacts))
    client = _StubLLMClient("this is not JSON at all")

    advisory = review_endpoint_rationale(bundle, client=client)

    assert advisory.provenance.status == "error"
    assert "JSONDecodeError" in (advisory.provenance.error_message or "")


def test_advisory_tolerates_markdown_fenced_json(
    happy_path_artifacts: list[dict],
) -> None:
    bundle, _ = _build_report(copy.deepcopy(happy_path_artifacts))
    block_id = bundle.iter_blocks()[0].block_id
    endpoint = bundle.iter_blocks()[0].endpoint
    fenced = (
        "```json\n"
        + json.dumps(
            {
                "overall_comment": "ok",
                "assessments": [
                    {
                        "block_id": block_id,
                        "endpoint": endpoint,
                        "rationale_strength": "strong",
                        "reasoning": "fine",
                        "suggested_improvements": [],
                    }
                ],
            }
        )
        + "\n```"
    )
    advisory = review_endpoint_rationale(bundle, client=_StubLLMClient(fenced))

    assert advisory.provenance.status == "ok"
    assert len(advisory.assessments) == 1


def test_prompt_hash_is_deterministic_for_same_bundle(
    happy_path_artifacts: list[dict],
) -> None:
    bundle_a, _ = _build_report(copy.deepcopy(happy_path_artifacts))
    bundle_b, _ = _build_report(copy.deepcopy(happy_path_artifacts))

    a = review_endpoint_rationale(bundle_a, client=_BrokenLLMClient())
    b = review_endpoint_rationale(bundle_b, client=_BrokenLLMClient())

    assert a.provenance.prompt_sha256 == b.provenance.prompt_sha256


def test_readiness_report_canonical_json_is_unchanged_by_advisory(
    happy_path_artifacts: list[dict],
) -> None:
    """The whole point: the advisory must not touch the canonical report."""

    _, report_without = _build_report(copy.deepcopy(happy_path_artifacts))

    bundle_with, report_with = _build_report(copy.deepcopy(happy_path_artifacts))
    client = _StubLLMClient(
        {
            "overall_comment": "fine",
            "assessments": [
                {
                    "block_id": bundle_with.iter_blocks()[0].block_id,
                    "endpoint": bundle_with.iter_blocks()[0].endpoint,
                    "rationale_strength": "strong",
                    "reasoning": "r",
                    "suggested_improvements": [],
                }
            ],
        }
    )
    review_endpoint_rationale(bundle_with, client=client)

    assert canonical_json(report_without) == canonical_json(report_with)


def test_snapshot_includes_advisory_file_and_manifest_entry(
    tmp_path, happy_path_artifacts: list[dict]
) -> None:
    bundle, report = _build_report(copy.deepcopy(happy_path_artifacts))
    advisory = review_endpoint_rationale(
        bundle,
        client=_StubLLMClient(
            {
                "overall_comment": "ok",
                "assessments": [
                    {
                        "block_id": bundle.iter_blocks()[0].block_id,
                        "endpoint": bundle.iter_blocks()[0].endpoint,
                        "rationale_strength": "moderate",
                        "reasoning": "fine",
                        "suggested_improvements": [],
                    }
                ],
            }
        ),
    )

    snap_dir = sign_and_snapshot(
        report, run_id="r-advisory", out_dir=tmp_path, advisory=advisory
    )
    advisory_path = snap_dir / "advisory_review.json"
    assert advisory_path.exists()

    manifest = json.loads((snap_dir / "MANIFEST.json").read_text("utf-8"))
    paths = {entry["path"] for entry in manifest["files"]}
    assert "advisory_review.json" in paths
    assert "readiness_report.json" in paths


def test_snapshot_without_advisory_omits_advisory_file(
    tmp_path, happy_path_artifacts: list[dict]
) -> None:
    _, report = _build_report(copy.deepcopy(happy_path_artifacts))
    snap_dir = sign_and_snapshot(report, run_id="r-no-adv", out_dir=tmp_path)
    assert not (snap_dir / "advisory_review.json").exists()
    manifest = json.loads((snap_dir / "MANIFEST.json").read_text("utf-8"))
    paths = {entry["path"] for entry in manifest["files"]}
    assert "advisory_review.json" not in paths


def test_dashboard_renders_advisory_section_with_warning_banner(
    happy_path_artifacts: list[dict],
) -> None:
    bundle, report = _build_report(copy.deepcopy(happy_path_artifacts))
    advisory = review_endpoint_rationale(
        bundle,
        client=_StubLLMClient(
            {
                "overall_comment": "A short overall comment.",
                "assessments": [
                    {
                        "block_id": bundle.iter_blocks()[0].block_id,
                        "endpoint": bundle.iter_blocks()[0].endpoint,
                        "rationale_strength": "weak",
                        "reasoning": "Endpoint may not reflect clinical benefit.",
                        "suggested_improvements": ["Pre-register MID threshold"],
                    }
                ],
            }
        ),
    )

    html = render_dashboard(report, advisory=advisory)
    assert "AI-generated advisory" in html
    assert "not part of the canonical readiness report" in html
    assert "Endpoint may not reflect clinical benefit." in html
    assert "strength-weak" in html


def test_dashboard_without_advisory_is_unchanged(
    happy_path_artifacts: list[dict],
) -> None:
    _, report = _build_report(copy.deepcopy(happy_path_artifacts))
    a = render_dashboard(report)
    b = render_dashboard(report, advisory=None)
    assert a == b
    assert "AI-generated advisory" not in a
