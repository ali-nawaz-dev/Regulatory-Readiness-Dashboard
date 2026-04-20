"""Advisory LLM layer that reviews endpoint rationale for semantic weakness.

This module exists to close the one gap in TASK5 that cannot be closed
by deterministic rules alone: judging whether an endpoint's *scientific*
rationale is weak (separate from structural checks like
"endpoint_definition_mismatch" or "labeling_rationale is empty", which
are already covered in the deterministic pipeline).

Strict boundaries enforced here to preserve the TASK5 reproducibility
guarantee:

- The LLM output is produced as an :class:`AdvisoryReview`, which is a
  **separate** artifact from :class:`ReadinessReport`. Nothing in
  ``scoring.py``, ``consistency.py``, or ``report.py`` consumes the
  advisory. The canonical readiness report and its SHA-256 digest are
  byte-identical whether the advisory ran or not.
- The advisory is opt-in. With no API key or no client injected, the
  module returns an empty advisory with status
  ``skipped_no_api_key`` — callers can always rely on getting a valid
  :class:`AdvisoryReview` object back.
- Full provenance is recorded on every advisory: model name,
  temperature, prompt SHA-256, timestamp, status, and error message if
  applicable. The advisory file itself is hashed into the snapshot
  manifest by ``snapshot.sign_and_snapshot``.

The implementation uses the existing OpenAI provider scaffolding at
``app.src.core.providers.openai`` so we don't fork a second client.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any, Protocol

from pydantic import ValidationError

from app.src.services.regulatory.schemas import (
    AdvisoryProvenance,
    AdvisoryReview,
    EvidenceBundle,
    RationaleAssessment,
)

DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_TEMPERATURE = 0.0

_SYSTEM_PROMPT = """\
You are a regulatory affairs reviewer assessing the scientific rationale for \
each clinical endpoint declared by an evidence block. For each block you are \
given, decide whether the endpoint's rationale is 'strong', 'moderate', \
'weak', or 'unknown' based on the claim, the endpoint definition, the tier of \
evidence, and the labeling rationale. Consider regulatory norms such as those \
used by the FDA: clinical relevance, measurement validity, pre-specification, \
and translational defensibility. Be concise and fair; default to 'unknown' if \
you have insufficient information. Output strict JSON only, matching the \
schema you are given. Do not invent facts that are not present in the input."""

_USER_INSTRUCTION = """\
Produce a JSON object with two top-level keys:

  - "overall_comment": 1-3 sentences summarising the portfolio-level \
rationale strength.
  - "assessments": an array with one object per input block, each having \
block_id, endpoint, rationale_strength (strong|moderate|weak|unknown), \
reasoning (<=3 sentences), and suggested_improvements (array of short \
strings, possibly empty).

Respond with JSON only."""


class LLMClient(Protocol):
    """Minimal interface the advisory module needs from any LLM client."""

    def invoke(self, messages: list[dict[str, str]]) -> Any:  # pragma: no cover
        ...


def _prompt_payload(bundle: EvidenceBundle) -> dict[str, Any]:
    """Stable JSON payload sent to the LLM. Iteration order is fixed so
    the prompt hash is deterministic for a given bundle."""

    blocks: list[dict[str, Any]] = []
    for block in bundle.iter_blocks():
        blocks.append(
            {
                "block_id": block.block_id,
                "tier": block.tier,
                "endpoint": block.endpoint,
                "endpoint_definition": block.payload.get("endpoint_definition") or "",
                "claim": block.claim,
                "labeling_rationale": block.payload.get("labeling_rationale") or "",
                "effect_direction": block.effect_direction,
                "provenance_confidence": block.provenance.confidence_level,
            }
        )
    return {
        "instruction": _USER_INSTRUCTION,
        "blocks": blocks,
    }


def _hash_prompt(system_prompt: str, user_payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"system": system_prompt, "user": user_payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _skipped(
    status: str,
    *,
    model: str,
    temperature: float,
    prompt_sha256: str,
    error_message: str | None = None,
    timestamp: datetime | None = None,
) -> AdvisoryReview:
    return AdvisoryReview(
        provenance=AdvisoryProvenance(
            model=model,
            temperature=temperature,
            prompt_sha256=prompt_sha256,
            timestamp=timestamp or _now(),
            status=status,  # type: ignore[arg-type]
            error_message=error_message,
        ),
        overall_comment="",
        assessments=[],
    )


def _extract_json_object(raw: str) -> dict[str, Any]:
    """Extract the first top-level JSON object from ``raw``.

    LangChain model wrappers usually return clean JSON when
    ``response_format={"type": "json_object"}`` is set, but some fallback
    models wrap the JSON in markdown fences. This helper tolerates both.
    """

    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:].strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise
        return json.loads(raw[start : end + 1])


def _invoke_chat(client: Any, messages: list[dict[str, str]]) -> str:
    """Tolerant caller that works with both langchain ``ChatOpenAI`` and a
    plain OpenAI client stub injected by tests."""

    if hasattr(client, "invoke"):
        response = client.invoke(messages)
        content = getattr(response, "content", response)
        if isinstance(content, list):
            parts = [
                str(p.get("text", "")) if isinstance(p, dict) else str(p)
                for p in content
            ]
            return "".join(parts)
        return str(content)
    if hasattr(client, "chat") and hasattr(client.chat, "completions"):
        completion = client.chat.completions.create(
            model=getattr(client, "_model", DEFAULT_MODEL),
            messages=messages,
            temperature=DEFAULT_TEMPERATURE,
            response_format={"type": "json_object"},
        )
        return completion.choices[0].message.content or ""
    raise TypeError(
        f"Unsupported LLM client type: {type(client).__name__}. "
        "Expected an object with .invoke(messages) or .chat.completions.create()."
    )


def _build_langchain_client(model: str, temperature: float) -> Any:
    """Build a ``ChatOpenAI`` client configured for deterministic JSON.

    Returns ``None`` if no ``OPENAI_API_KEY`` is set.
    """

    if not os.getenv("OPENAI_API_KEY"):
        return None
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=model,
        temperature=temperature,
        model_kwargs={"response_format": {"type": "json_object"}},
    )


def review_endpoint_rationale(
    bundle: EvidenceBundle,
    *,
    client: Any | None = None,
    model: str = DEFAULT_MODEL,
    temperature: float = DEFAULT_TEMPERATURE,
) -> AdvisoryReview:
    """Run an LLM review of endpoint rationale for the given bundle.

    Parameters
    ----------
    bundle:
        Assembled evidence bundle.
    client:
        Optional LLM client. Tests inject a stub here. If ``None``, the
        function tries to build a ``ChatOpenAI`` client using the
        ``OPENAI_API_KEY`` environment variable. If no key is available,
        returns an advisory with ``status='skipped_no_api_key'`` — never
        raises.
    model:
        Model name recorded in provenance and used when building the
        default client.
    temperature:
        Temperature recorded in provenance and used when building the
        default client. Defaults to ``0.0`` for maximal determinism
        within a single model version.

    Returns
    -------
    AdvisoryReview
        Always returns a valid object. Callers should inspect
        ``review.provenance.status`` to distinguish successful reviews
        from graceful skips or errors.
    """

    payload = _prompt_payload(bundle)
    prompt_hash = _hash_prompt(_SYSTEM_PROMPT, payload)

    if not bundle.iter_blocks():
        return _skipped(
            "skipped_no_blocks",
            model=model,
            temperature=temperature,
            prompt_sha256=prompt_hash,
        )

    if client is None:
        client = _build_langchain_client(model, temperature)
    if client is None:
        return _skipped(
            "skipped_no_api_key",
            model=model,
            temperature=temperature,
            prompt_sha256=prompt_hash,
        )

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(payload, sort_keys=True, ensure_ascii=False),
        },
    ]

    try:
        raw = _invoke_chat(client, messages)
        parsed = _extract_json_object(raw)
        assessments_raw = parsed.get("assessments") or []
        overall = str(parsed.get("overall_comment", "")).strip()

        valid_block_ids = {b.block_id for b in bundle.iter_blocks()}
        assessments: list[RationaleAssessment] = []
        for item in assessments_raw:
            if not isinstance(item, dict):
                continue
            block_id = str(item.get("block_id", "")).strip()
            if block_id not in valid_block_ids:
                continue
            try:
                assessments.append(RationaleAssessment.model_validate(item))
            except ValidationError:
                continue

        return AdvisoryReview(
            provenance=AdvisoryProvenance(
                model=model,
                temperature=temperature,
                prompt_sha256=prompt_hash,
                timestamp=_now(),
                status="ok",
            ),
            overall_comment=overall,
            assessments=assessments,
        )
    except Exception as exc:  # noqa: BLE001 — we deliberately never propagate
        return _skipped(
            "error",
            model=model,
            temperature=temperature,
            prompt_sha256=prompt_hash,
            error_message=f"{type(exc).__name__}: {exc}"[:500],
        )
