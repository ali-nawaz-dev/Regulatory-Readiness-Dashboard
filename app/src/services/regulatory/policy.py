"""Machine-readable policy loader for the readiness scorer.

The default policy lives at :data:`DEFAULT_POLICY_PATH` and encodes:

- criterion ``weights``
- ``hard_gates`` that force blocking issues when violated
- ``thresholds`` used for categorisation of the overall score
- a ``policy_version`` which the scorer records for audit purposes

Externalising these values is the bonus requested by TASK5. Consumers
that do not load a policy get the built-in defaults from
``scoring.DEFAULT_WEIGHTS`` — behaviour is unchanged for the
non-bonus path.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_POLICY_PATH = Path(__file__).resolve().parent / "policy.json"
SUPPORTED_POLICY_VERSIONS = frozenset({"1.0.0"})


class HardGates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    require_observed_human_evidence: bool = True
    require_safety_update: bool = True
    max_unresolved_high_severity_contradictions: int = Field(..., ge=0)


class Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_readiness: dict[str, float]


class Policy(BaseModel):
    """Validated view of a loaded policy file."""

    model_config = ConfigDict(extra="forbid")

    policy_version: str
    weights: dict[str, float]
    hard_gates: HardGates
    thresholds: Thresholds


def load_policy(path: Path | str | None = None) -> Policy:
    """Load and validate a policy file.

    Parameters
    ----------
    path:
        Optional path to the policy JSON file. Defaults to
        :data:`DEFAULT_POLICY_PATH`.

    Raises
    ------
    FileNotFoundError
        If the policy file does not exist.
    ValueError
        If ``policy_version`` is not in the allowlist, or if weights do
        not sum to a positive value.
    """

    policy_path = Path(path) if path else DEFAULT_POLICY_PATH
    if not policy_path.exists():
        raise FileNotFoundError(f"Policy file not found: {policy_path}")

    with policy_path.open("r", encoding="utf-8") as fh:
        raw: dict[str, Any] = json.load(fh)

    policy = Policy.model_validate(raw)

    if policy.policy_version not in SUPPORTED_POLICY_VERSIONS:
        raise ValueError(
            f"Unsupported policy_version '{policy.policy_version}'. "
            f"Supported: {sorted(SUPPORTED_POLICY_VERSIONS)}"
        )

    if sum(policy.weights.values()) <= 0:
        raise ValueError("Policy weights must sum to a positive value.")

    return policy
