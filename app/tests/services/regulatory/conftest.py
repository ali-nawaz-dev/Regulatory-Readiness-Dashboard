"""Shared fixtures for the regulatory toolchain tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

MOCK_DIR = (
    Path(__file__).resolve().parents[3]
    / "simulations"
    / "datasets"
    / "mock_evidence"
)


def _load(name: str) -> dict:
    with (MOCK_DIR / name).open("r", encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture
def discovery_artifact() -> dict:
    return copy.deepcopy(_load("discovery.json"))


@pytest.fixture
def retrospective_artifact() -> dict:
    return copy.deepcopy(_load("retrospective.json"))


@pytest.fixture
def simulation_artifact() -> dict:
    return copy.deepcopy(_load("simulation.json"))


@pytest.fixture
def trial_design_artifact() -> dict:
    return copy.deepcopy(_load("trial_design.json"))


@pytest.fixture
def discovery_missing_provenance_artifact() -> dict:
    return copy.deepcopy(_load("discovery_missing_provenance.json"))


@pytest.fixture
def retrospective_contradiction_artifact() -> dict:
    return copy.deepcopy(_load("retrospective_contradiction.json"))


@pytest.fixture
def happy_path_artifacts(
    discovery_artifact: dict,
    retrospective_artifact: dict,
    simulation_artifact: dict,
    trial_design_artifact: dict,
) -> list[dict]:
    return [
        discovery_artifact,
        retrospective_artifact,
        simulation_artifact,
        trial_design_artifact,
    ]
