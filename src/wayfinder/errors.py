"""Wayfinder's own exception types."""

from __future__ import annotations


class GovernanceError(Exception):
    """Raised when a human decision at the governance gate cannot be accepted.

    The gate is the point of the whole system, so it fails closed: a decision
    that is malformed, unrecognised, or missing a reviewer note that a CRITICAL
    finding requires raises rather than being coerced into an approval. A
    governance gate that guesses is not a governance gate.
    """
