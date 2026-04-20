"""HTTP integration tests for the readiness dashboard web app."""

from __future__ import annotations

import copy
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.src.services.regulatory.policy import DEFAULT_POLICY_PATH
from app.src.services.regulatory.web import create_app


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    app = create_app(runs_dir=tmp_path / "runs")
    return TestClient(app)


def _file_bytes(payload: dict) -> bytes:
    return json.dumps(payload).encode("utf-8")


def _upload_files(artifacts: dict[str, dict]) -> list[tuple[str, tuple[str, io.BytesIO, str]]]:
    return [
        (
            slot,
            (f"{slot}.json", io.BytesIO(_file_bytes(artifact)), "application/json"),
        )
        for slot, artifact in artifacts.items()
    ]


def test_index_shows_upload_form(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.text
    assert "Regulatory Readiness Dashboard" in body
    assert 'name="discovery"' in body
    assert 'name="retrospective"' in body
    assert 'name="simulation"' in body
    assert 'name="trial_design"' in body


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_happy_path_analyze_writes_snapshot(
    client: TestClient,
    discovery_artifact: dict,
    retrospective_artifact: dict,
    simulation_artifact: dict,
    trial_design_artifact: dict,
) -> None:
    files = _upload_files(
        {
            "discovery": discovery_artifact,
            "retrospective": retrospective_artifact,
            "simulation": simulation_artifact,
            "trial_design": trial_design_artifact,
        }
    )
    response = client.post(
        "/analyze", data={"run_id": "test-run-001"}, files=files
    )
    assert response.status_code == 200
    assert "Run test-run-001" in response.text
    assert "readiness" in response.text.lower()
    assert 'href="/runs/test-run-001/report.json"' in response.text

    # Download each snapshot file.
    for path in (
        "/runs/test-run-001/report.json",
        "/runs/test-run-001/manifest.json",
        "/runs/test-run-001/dashboard.html",
    ):
        download = client.get(path)
        assert download.status_code == 200, path

    report = client.get("/runs/test-run-001/report.json").json()
    assert "overall_readiness_score" in report
    assert "blocking_issues" in report
    assert "evidence_bundle" in report


def test_missing_provenance_returns_friendly_error(
    client: TestClient,
    discovery_missing_provenance_artifact: dict,
    retrospective_artifact: dict,
    simulation_artifact: dict,
    trial_design_artifact: dict,
) -> None:
    files = _upload_files(
        {
            "discovery": discovery_missing_provenance_artifact,
            "retrospective": retrospective_artifact,
            "simulation": simulation_artifact,
            "trial_design": trial_design_artifact,
        }
    )
    response = client.post("/analyze", files=files)
    assert response.status_code == 400
    assert "Missing required provenance" in response.text


def test_invalid_json_rejected(
    client: TestClient,
    retrospective_artifact: dict,
    simulation_artifact: dict,
    trial_design_artifact: dict,
) -> None:
    files = [
        ("discovery", ("discovery.json", io.BytesIO(b"not json at all"), "application/json")),
        *_upload_files(
            {
                "retrospective": retrospective_artifact,
                "simulation": simulation_artifact,
                "trial_design": trial_design_artifact,
            }
        ),
    ]
    response = client.post("/analyze", files=files)
    assert response.status_code == 400
    assert "not valid JSON" in response.text


def test_duplicate_run_id_is_rejected(
    client: TestClient,
    happy_path_artifacts: list[dict],
) -> None:
    by_slot = {
        "discovery": happy_path_artifacts[0],
        "retrospective": happy_path_artifacts[1],
        "simulation": happy_path_artifacts[2],
        "trial_design": happy_path_artifacts[3],
    }
    first = client.post(
        "/analyze", data={"run_id": "dupe-run"}, files=_upload_files(by_slot)
    )
    assert first.status_code == 200

    second = client.post(
        "/analyze",
        data={"run_id": "dupe-run"},
        files=_upload_files({k: copy.deepcopy(v) for k, v in by_slot.items()}),
    )
    assert second.status_code == 409
    assert "already exists" in second.text


def test_custom_policy_upload(
    client: TestClient,
    happy_path_artifacts: list[dict],
) -> None:
    by_slot = {
        "discovery": happy_path_artifacts[0],
        "retrospective": happy_path_artifacts[1],
        "simulation": happy_path_artifacts[2],
        "trial_design": happy_path_artifacts[3],
    }
    policy_payload = json.loads(DEFAULT_POLICY_PATH.read_text())
    policy_payload["weights"] = {
        name: (1.0 if name == "preclinical_rationale" else 0.0)
        for name in policy_payload["weights"]
    }
    policy_bytes = json.dumps(policy_payload).encode("utf-8")

    files = _upload_files(by_slot) + [
        ("policy", ("policy.json", io.BytesIO(policy_bytes), "application/json"))
    ]
    response = client.post(
        "/analyze", data={"run_id": "policy-run"}, files=files
    )
    assert response.status_code == 200


def test_empty_policy_field_is_treated_as_omitted(
    client: TestClient, happy_path_artifacts: list[dict]
) -> None:
    """Browsers submit empty policy parts when the input is left blank;
    the app must treat that as 'use default policy', not as an error."""

    by_slot = {
        "discovery": happy_path_artifacts[0],
        "retrospective": happy_path_artifacts[1],
        "simulation": happy_path_artifacts[2],
        "trial_design": happy_path_artifacts[3],
    }
    files = _upload_files(by_slot) + [
        ("policy", ("", io.BytesIO(b""), "application/octet-stream"))
    ]
    response = client.post(
        "/analyze", data={"run_id": "empty-policy-run"}, files=files
    )
    assert response.status_code == 200
    assert "Run empty-policy-run" in response.text


def test_invalid_run_id_rejected(
    client: TestClient, happy_path_artifacts: list[dict]
) -> None:
    by_slot = {
        "discovery": happy_path_artifacts[0],
        "retrospective": happy_path_artifacts[1],
        "simulation": happy_path_artifacts[2],
        "trial_design": happy_path_artifacts[3],
    }
    response = client.post(
        "/analyze",
        data={"run_id": "spaces are bad"},
        files=_upload_files(by_slot),
    )
    assert response.status_code == 400
    assert "Run identifier" in response.text


def test_missing_run_snapshot_404(client: TestClient) -> None:
    response = client.get("/runs/does-not-exist/report.json")
    assert response.status_code == 404


def test_upload_form_shows_advisory_checkbox(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert 'name="enable_advisory"' in response.text
    assert 'type="checkbox"' in response.text
    assert "LLM advisory" in response.text
    assert "Does" in response.text or "affect scoring" in response.text


def test_advisory_without_api_key_returns_friendly_error(
    client: TestClient,
    happy_path_artifacts: list[dict],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    by_slot = {
        "discovery": happy_path_artifacts[0],
        "retrospective": happy_path_artifacts[1],
        "simulation": happy_path_artifacts[2],
        "trial_design": happy_path_artifacts[3],
    }
    response = client.post(
        "/analyze",
        data={"run_id": "adv-no-key", "enable_advisory": "1"},
        files=_upload_files(by_slot),
    )
    assert response.status_code == 400
    assert "OPENAI_API_KEY" in response.text


def test_advisory_off_by_default_produces_no_advisory_artifact(
    client: TestClient,
    happy_path_artifacts: list[dict],
    tmp_path: Path,
) -> None:
    by_slot = {
        "discovery": happy_path_artifacts[0],
        "retrospective": happy_path_artifacts[1],
        "simulation": happy_path_artifacts[2],
        "trial_design": happy_path_artifacts[3],
    }
    response = client.post(
        "/analyze",
        data={"run_id": "no-adv"},
        files=_upload_files(by_slot),
    )
    assert response.status_code == 200
    advisory_dl = client.get("/runs/no-adv/advisory.json")
    assert advisory_dl.status_code == 404
    manifest = client.get("/runs/no-adv/manifest.json").json()
    paths = {entry["path"] for entry in manifest["files"]}
    assert "advisory_review.json" not in paths
