"""Shared fixtures for the Wayfinder test suite.

Everything here is offline: `MockNarrator` only, no network, no API key. The
graph is compiled fresh per run with a unique thread id so a paused run in one
test can never be resumed by another.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
import yaml

from wayfinder.graph import Command, build_graph
from wayfinder.llm import MockNarrator
from wayfinder.models import Constraints, CurrentStack, Scale, SystemProfile

EXAMPLES_DIR = Path(__file__).parent.parent / "examples"


def load_profile(path: Path) -> SystemProfile:
    """Load a SystemProfile from a YAML file, the same way the CLI does."""
    return SystemProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@pytest.fixture
def narrator() -> MockNarrator:
    return MockNarrator()


@pytest.fixture
def trading_profile() -> SystemProfile:
    return load_profile(EXAMPLES_DIR / "legacy_trading_platform.yaml")


@pytest.fixture
def retail_profile() -> SystemProfile:
    return load_profile(EXAMPLES_DIR / "retail_order_platform.yaml")


@pytest.fixture
def run_graph(narrator):
    """Run the graph to the governance gate, resume it with `decision`, and
    return the final state.

    Asserting on `__interrupt__` here rather than in each test means a change
    that stops the graph pausing at the gate fails every test that uses this,
    not just a dedicated one -- the gate is the project's whole premise.
    """

    def _run(profile: SystemProfile, decision) -> dict:
        app = build_graph(narrator=narrator)
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        paused = app.invoke({"profile": profile, "escalated": False}, config=config)
        assert "__interrupt__" in paused, "graph should pause at the governance gate"
        return app.invoke(Command(resume=decision), config=config)

    return _run


@pytest.fixture
def make_profile():
    """Factory for a modern, clean, non-escalating profile.

    Scores 100/100 with zero complexity signals and zero dependency risks, so a
    test can add exactly one field and attribute the whole change to it. SOX is
    declared (rather than nothing) so the profile does not pick up either the
    unscoped-compliance deduction or the unscoped-compliance risk, and SOX is
    only MEDIUM so the profile never escalates.
    """

    def _make(**overrides) -> SystemProfile:
        base = dict(
            name="Reference System",
            description="A modern reference system used as a test baseline.",
            industry="general",
            current_stack=CurrentStack(
                languages=["Java"],
                frameworks=["Spring Boot"],
                database="PostgreSQL 16",
                deployment="cloud_kubernetes",
                integration=["REST"],
            ),
            scale=Scale(daily_transactions=10_000, peak_tps=50, users=100),
            constraints=Constraints(
                data_residency="EU",
                regulatory=["SOX"],
                uptime_sla=None,
                change_window=None,
            ),
            business_drivers=["reduce operating cost"],
        )
        base.update(overrides)
        return SystemProfile(**base)

    return _make
