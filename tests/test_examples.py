"""Golden tests for the shipped example profiles.

Every number asserted here is quoted in README.md. They are pinned before any
Stage A change so that a heuristic edit which moves a documented number fails
immediately, rather than silently making the README wrong.

Source of truth: the design doc's section 6 baseline table,
docs/superpowers/specs/2026-12-03-wayfinder-skills-and-tests-design.md
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from wayfinder.models import SystemProfile

# Declared here rather than imported from conftest: `parametrize` runs at
# collection time, so this cannot be a fixture, and importing from conftest
# would require making `tests/` a package.
EXAMPLES_DIR = Path(__file__).parent.parent / "examples"

# Both shipped example profiles carry a CRITICAL risk (PCI DSS), and the
# governance gate now refuses to approve one without a documented reviewer
# note. Tests that only need a successful approval supply one here.
APPROVE = {"status": "approved", "note": "test reviewer: CRITICAL risk reviewed and accepted"}


def load_profile(path: Path) -> SystemProfile:
    return SystemProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def test_trading_platform_golden(run_graph, trading_profile):
    s = run_graph(trading_profile, APPROVE)

    assert s["discovery"].readiness_score == 5
    assert len(s["discovery"].complexity_signals) == 8
    assert len(s["discovery"].dependency_risks) == 3

    assert s["architecture"].migration_pattern.value == "refactor"
    assert s["architecture"].target_cloud == (
        "AWS (primary) with IBM Cloud for the data-residency-constrained region(s)"
    )
    assert len(s["architecture"].candidate_services) == 7

    assert [(r.id, r.severity.value) for r in s["risk"].risks] == [
        ("REG-01", "high"),
        ("REG-02", "critical"),
        ("REG-03", "high"),
        ("OPS-01", "medium"),
    ]

    assert s["cost"].cost_tier.value == "XL"
    assert s["cost"].estimated_duration_months == 14
    assert s["cost"].projected_efficiency_gain_pct == 45

    assert s["escalated"] is True
    assert [p.duration_weeks for p in s["report"].phases] == [8, 31, 8, 9]


def test_retail_platform_golden(run_graph, retail_profile):
    s = run_graph(retail_profile, APPROVE)

    assert s["discovery"].readiness_score == 82
    assert len(s["discovery"].complexity_signals) == 1
    assert len(s["discovery"].dependency_risks) == 1

    assert s["architecture"].migration_pattern.value == "replatform"
    assert s["architecture"].target_cloud == "AWS"
    assert len(s["architecture"].candidate_services) == 4

    assert [(r.id, r.severity.value) for r in s["risk"].risks] == [("REG-01", "critical")]

    assert s["cost"].cost_tier.value == "L"
    assert s["cost"].estimated_duration_months == 9
    assert s["cost"].projected_efficiency_gain_pct == 18

    assert s["escalated"] is True
    assert [p.duration_weeks for p in s["report"].phases] == [5, 20, 5, 6]


def test_phase_weeks_sum_to_the_estimated_duration(run_graph, trading_profile, retail_profile):
    """The roadmap must account for the whole programme, with nothing lost to
    rounding -- a plan whose phases sum to less than its own estimate is the
    kind of error a reviewer would catch and lose trust over."""
    for profile in (trading_profile, retail_profile):
        s = run_graph(profile, APPROVE)
        weeks = sum(p.duration_weeks for p in s["report"].phases)
        assert weeks == s["cost"].estimated_duration_months * 4


@pytest.mark.parametrize("path", sorted(EXAMPLES_DIR.glob("*.yaml")), ids=lambda p: p.name)
def test_every_example_yaml_is_a_valid_profile(path):
    profile = load_profile(path)
    assert isinstance(profile, SystemProfile)
    assert profile.name.strip(), f"{path.name} declares an empty name"


def test_examples_directory_holds_the_documented_profiles():
    names = {p.name for p in EXAMPLES_DIR.glob("*.yaml")}
    assert {"legacy_trading_platform.yaml", "retail_order_platform.yaml"} <= names


def test_internal_reporting_tool_golden(run_graph):
    """The non-escalating example. Every value below was derived by hand from
    the heuristics before being pinned:

    - 0 complexity signals: Go and Gin are not legacy, the deployment is not
      on-premises, and REST is not a tightly-coupled channel.
    - 1 dependency risk: the declared change window. Note this is the Stage A
      inconsistency recorded in spec 13.2 -- discovery flags ANY declared
      window, including this plainly permissive one, while the data-migration
      agent correctly reads it as permissive. Stage B fixes discovery.
    - 94/100 = 100 - 6, with no unscoped-compliance deduction since SOX is
      declared. Not floored.
    - replatform: 94 >= 75.
    - 3 services: gateway, domain service, one REST adapter; no read replica
      because 40 TPS is below the 500 threshold.
    - 1 MEDIUM risk: SOX. "99.0%" does not contain "99.9", so no error-budget
      risk fires.
    - S / 2 months: 1 complexity point (one dependency risk, no signals, no
      high or critical risks).
    - 15% efficiency: 100 - 94 = 6, clamped up to the floor of 15.
    """
    profile = load_profile(EXAMPLES_DIR / "internal_reporting_tool.yaml")
    s = run_graph(profile, APPROVE)

    assert s["discovery"].readiness_score == 94
    assert s["discovery"].raw_score == 94
    assert s["discovery"].score_floored is False
    assert len(s["discovery"].complexity_signals) == 0
    assert len(s["discovery"].dependency_risks) == 1

    assert s["architecture"].migration_pattern.value == "replatform"
    assert s["architecture"].target_cloud == "AWS"
    assert len(s["architecture"].candidate_services) == 3

    assert [(r.id, r.severity.value) for r in s["risk"].risks] == [("REG-01", "medium")]
    assert s["risk"].has_critical is False
    assert s["escalated"] is False

    assert s["cost"].cost_tier.value == "S"
    assert s["cost"].estimated_duration_months == 2
    assert s["cost"].projected_efficiency_gain_pct == 15
    assert [p.duration_weeks for p in s["report"].phases] == [2, 4, 1, 1]

    assert s["data_migration"].end_of_support is False
    assert s["data_migration"].mechanism.value == "dump_restore"
    assert s["operating_model"].squad_count == 1
    assert s["operating_model"].on_call_model == "business-hours"


def test_the_example_set_demonstrates_escalation_both_ways(run_graph):
    """The README claims the tool discriminates. With only the two original
    profiles it could not be shown: both declare PCI DSS, so both escalate."""
    outcomes = {}
    for name in (
        "legacy_trading_platform.yaml",
        "retail_order_platform.yaml",
        "internal_reporting_tool.yaml",
    ):
        s = run_graph(load_profile(EXAMPLES_DIR / name), APPROVE)
        outcomes[name] = s["escalated"]
    assert outcomes["legacy_trading_platform.yaml"] is True
    assert outcomes["retail_order_platform.yaml"] is True
    assert outcomes["internal_reporting_tool.yaml"] is False


def test_the_examples_span_more_than_one_migration_pattern(run_graph):
    """A set of examples that all get the same recommendation demonstrates
    nothing about the tool's judgement."""
    patterns = set()
    for name in (
        "legacy_trading_platform.yaml",
        "retail_order_platform.yaml",
        "internal_reporting_tool.yaml",
    ):
        s = run_graph(load_profile(EXAMPLES_DIR / name), APPROVE)
        patterns.add(s["architecture"].migration_pattern.value)
    assert len(patterns) >= 2
    assert "refactor" in patterns and "replatform" in patterns


def test_the_non_escalating_example_is_not_named_for_a_commodity_capability(run_graph):
    """Spec 12.4 in practice: if the system were named "Internal Reporting
    Tool", every component would contain "reporting" and the whole system would
    classify as repurchase."""
    profile = load_profile(EXAMPLES_DIR / "internal_reporting_tool.yaml")
    s = run_graph(profile, APPROVE)
    patterns = set(s["architecture"].component_patterns.values())
    assert patterns == {s["architecture"].migration_pattern}


# --- the README's own claims ----------------------------------------------
#
# The README quotes concrete figures for all three examples. Every one of them
# was wrong or stale before this stage, including a claim ("the governance
# interrupt survives a process restart") that the same file's limitations
# section contradicted. Pinning them here is what stops that recurring: a
# heuristic change that moves a documented number now fails the build.

README = Path(__file__).parent.parent / "README.md"


def _readme() -> str:
    return README.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "example,score,pattern,tier,escalates",
    [
        ("legacy_trading_platform.yaml", 5, "refactor", "XL", True),
        ("retail_order_platform.yaml", 82, "replatform", "L", True),
        ("internal_reporting_tool.yaml", 94, "replatform", "S", False),
    ],
)
def test_the_readme_quotes_the_real_values(run_graph, example, score, pattern, tier, escalates):
    """Each tuple here is also quoted verbatim in the README's example block."""
    s = run_graph(load_profile(EXAMPLES_DIR / example), APPROVE)
    assert s["discovery"].readiness_score == score
    assert s["architecture"].migration_pattern.value == pattern
    assert s["cost"].cost_tier.value == tier
    assert s["escalated"] is escalates

    # Anchored to the whole README line, not to loose substrings.
    #
    # The previous version asserted `f"{score}/100" in body` and
    # `f"{tier}," in body`. A mutation proved that vacuous: "L," is a substring
    # of the trading line's "XL,", so every tier satisfied itself from any
    # line; "82/100" matched anywhere in the file; and the pattern and the
    # escalation verdict were never compared to the README at all. Rewriting
    # the retail line to the triple-wrong "82/100, REHOST, single-cloud, XL,
    # CRITICAL -> does NOT escalate" still passed. The real "retail is L not S"
    # error this test claimed to pin would also have passed, because "S,"
    # appears on the third example's line.
    import re

    escalation = "escalates" if escalates else "does NOT escalate"
    line = re.compile(
        "^# "
        + re.escape(f"{score}/100")
        + ".*?, "
        + re.escape(pattern)
        + ",.*?, "
        + re.escape(tier)
        + ", .*?"
        + re.escape(escalation)
        + "$",
        re.M,
    )
    assert line.search(_readme()), (
        f"the README has no example line reading "
        f"'{score}/100 ... {pattern} ... {tier} ... {escalation}'"
    )


def test_the_readme_example_lines_are_not_satisfied_by_a_wrong_tier():
    """Guards the guard: proves the anchoring actually discriminates, so this
    test cannot quietly revert to a substring match."""
    import re

    body = _readme()
    # "L," must not be found by a pattern looking for tier "S" on the retail
    # line, which is what the loose version did.
    wrong = re.compile("^# " + re.escape("82/100") + ".*?, replatform,.*?, S, ", re.M)
    assert not wrong.search(body), "the README's retail line claims tier S; it is L"


def test_the_readme_does_not_claim_the_pause_survives_a_restart():
    """`MemorySaver` is in-process. The README asserted this and then denied it
    two sections later; the denial was the true half."""
    body = _readme().lower()
    assert "interrupt survives a process restart" not in body
    assert "memorysaver" in body and "in-process" in body


def test_the_readme_test_count_matches_the_suite(request):
    """A documented test count is a claim like any other -- the README said six
    when the directory held none.

    Counted from the live collected session, not from the README's own table:
    comparing the README to itself would pass while both were stale.
    """
    import re
    from collections import Counter

    items = request.session.items
    if len(items) < 100:
        pytest.skip("partial run: the count is only meaningful over the whole suite")

    match = re.search(r"\*\*(\d+) tests, all offline\*\*", _readme())
    assert match, "the README no longer states a test count"
    assert int(match.group(1)) == len(items), (
        f"README claims {match.group(1)} tests; the suite collects {len(items)}"
    )

    per_file = Counter(Path(str(i.fspath)).name for i in items)
    for name, claimed in re.findall(r"^\| `(test_\w+\.py)` \| +(\d+) \|", _readme(), re.M):
        assert per_file[name] == int(claimed), (
            f"README claims {claimed} tests in {name}; it has {per_file[name]}"
        )
    assert set(re.findall(r"^\| `(test_\w+\.py)` \|", _readme(), re.M)) == set(per_file), (
        "the README's test-file table does not list exactly the suite's files"
    )


def test_the_readme_eol_verification_date_matches_the_code():
    from wayfinder.agents.data_migration import EOL_VERIFIED_ON

    assert EOL_VERIFIED_ON in _readme()


def test_every_readme_eol_row_matches_the_knowledge_base():
    """A date in prose that disagrees with the table in code is the failure
    mode this whole stage exists to remove."""
    import re

    from wayfinder.agents.data_migration import DATABASE_EOL

    rows = re.findall(r"^\| (Oracle Database|SQL Server|PostgreSQL) \| (\S+) \| (\d{4}-\d{2}-\d{2}) \|", _readme(), re.M)
    assert rows, "the README's end-of-support table is gone"
    for product, version, date in rows:
        assert DATABASE_EOL[product][version] == date, f"{product} {version}"
    assert len(rows) == sum(len(v) for v in DATABASE_EOL.values()), "README omits an entry"


def test_every_example_file_is_documented_in_the_readme():
    body = _readme()
    for path in sorted(EXAMPLES_DIR.glob("*.yaml")):
        assert path.name in body, f"{path.name} is shipped but not documented"


def test_the_readme_documents_every_exit_code():
    from wayfinder import cli

    body = _readme()
    for code in (cli.EXIT_BAD_PROFILE, cli.EXIT_NO_TTY, cli.EXIT_GOVERNANCE):
        assert f"| {code} |" in body, f"exit code {code} is undocumented"


def test_the_readme_documents_every_shipped_skill():
    body = _readme()
    skills = sorted(p.name for p in (README.parent / ".claude" / "skills").iterdir() if p.is_dir())
    for name in skills:
        assert f"`{name}`" in body, f"{name} is shipped but not documented"


def test_the_readme_regulation_count_matches_the_knowledge_base():
    from wayfinder.agents.risk_compliance import REGULATION_KNOWLEDGE_BASE

    assert f"covers {len(REGULATION_KNOWLEDGE_BASE)} regimes" in _readme()


def test_the_readme_agent_count_matches_the_graph():
    """The README said "five specialized agents" eight lines above its own
    Mermaid diagram showing eight. Counted from the graph, not from prose."""
    from wayfinder.graph import _make_nodes
    from wayfinder.llm import MockNarrator

    nodes = _make_nodes(MockNarrator())
    # Every node is an agent except the escalation step, which is routing.
    agents = [name for name in nodes if name != "escalation"]
    words = {
        1: "one", 2: "two", 3: "three", 4: "four", 5: "five",
        6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten",
    }
    claim = f"{words[len(agents)]} specialized agents"
    assert claim in _readme(), f"the README does not say '{claim}'"


def test_the_readme_transcript_shows_every_agent_the_cli_prints():
    """The quickstart transcript showed four `done` lines; the real run prints
    seven. A transcript that does not match the program is a screenshot of
    something that never happened."""
    import re

    from wayfinder.graph import _make_nodes
    from wayfinder.llm import MockNarrator

    body = _readme()
    block = body.split("```", 2)[1]
    shown = re.findall(r"^\s*done (\w+)$", block, re.M)
    expected = [n for n in _make_nodes(MockNarrator()) if n not in ("escalation", "governance")]
    assert shown == expected, f"README transcript shows {shown}, the CLI prints {expected}"


def test_no_source_file_still_claims_a_cross_process_resume():
    """The README's false restart claim was removed and pinned, but the
    identical claim survived in graph.py's module docstring, where no test
    looked."""
    from pathlib import Path

    src = Path(__file__).parent.parent / "src"
    for path in src.rglob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        assert "completely separate process invocation" not in text, path
        assert "survives a process restart" not in text, path


def test_no_source_file_claims_five_agents():
    from pathlib import Path

    src = Path(__file__).parent.parent / "src"
    for path in src.rglob("*.py"):
        assert "Five agents" not in path.read_text(encoding="utf-8"), path
