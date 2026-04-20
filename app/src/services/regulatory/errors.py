"""Domain errors raised by the regulatory toolchain."""

from __future__ import annotations


class RegulatoryError(Exception):
    """Base class for all regulatory toolchain errors."""


class MissingProvenanceError(RegulatoryError):
    """Raised when an evidence block is missing one or more required provenance fields.

    Provenance is the non-negotiable audit anchor for every evidence block. A
    block is rejected if any of ``source_tool``, ``run_id``, ``version``,
    ``timestamp``, or ``confidence_level`` is absent or empty.
    """

    def __init__(self, missing_fields: list[str], block_index: int | None = None) -> None:
        self.missing_fields = list(missing_fields)
        self.block_index = block_index
        location = (
            f"block #{block_index}" if block_index is not None else "evidence block"
        )
        super().__init__(
            f"Missing required provenance field(s) on {location}: "
            f"{', '.join(self.missing_fields)}"
        )


class ContradictionError(RegulatoryError):
    """Raised when contradiction detection is asked to operate on malformed input."""
