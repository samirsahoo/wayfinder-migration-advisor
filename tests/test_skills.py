"""Tests for the Claude Code Agent Skills shipped in `.claude/skills/`.

A SKILL.md is loaded by a tool that will not tell you when it was ignored: a
`name` that disagrees with its directory, or malformed frontmatter, fails
silently and the skill simply never fires. These tests are the only thing
standing between a typo and a skill nobody notices is dead.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

SKILLS_DIR = Path(__file__).parent.parent / ".claude" / "skills"

EXPECTED_SKILLS = {
    "wayfinder-profile-authoring",
    "wayfinder-run-assessment",
    "wayfinder-roadmap-review",
    "wayfinder-extend-regulations",
}


def _skill_dirs() -> list[Path]:
    return sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir())


def _frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} does not open with YAML frontmatter"
    _, fm, _body = text.split("---\n", 2)
    return yaml.safe_load(fm)


def test_the_skills_directory_exists():
    assert SKILLS_DIR.is_dir(), f"{SKILLS_DIR} is missing"


def test_exactly_the_four_expected_skills_are_present():
    assert {p.name for p in _skill_dirs()} == EXPECTED_SKILLS


@pytest.mark.parametrize("name", sorted(EXPECTED_SKILLS))
def test_each_skill_has_a_skill_md(name):
    assert (SKILLS_DIR / name / "SKILL.md").is_file()


@pytest.mark.parametrize("name", sorted(EXPECTED_SKILLS))
def test_the_frontmatter_name_matches_the_directory_name(name):
    """A mismatch here does not raise -- the skill is just never found."""
    assert _frontmatter(SKILLS_DIR / name / "SKILL.md")["name"] == name


@pytest.mark.parametrize("name", sorted(EXPECTED_SKILLS))
def test_each_skill_has_a_non_empty_description(name):
    description = _frontmatter(SKILLS_DIR / name / "SKILL.md").get("description", "")
    assert isinstance(description, str) and description.strip()


@pytest.mark.parametrize("name", sorted(EXPECTED_SKILLS))
def test_each_description_says_when_to_use_the_skill(name):
    """A description that names the skill but not its trigger gives the model
    nothing to match on, so the skill never fires."""
    description = _frontmatter(SKILLS_DIR / name / "SKILL.md")["description"]
    assert len(description) >= 40, f"{name}: description too thin to match on"
    assert "use when" in description.lower() or "use this" in description.lower()


@pytest.mark.parametrize("name", sorted(EXPECTED_SKILLS))
def test_each_skill_body_is_substantive(name):
    body = (SKILLS_DIR / name / "SKILL.md").read_text(encoding="utf-8").split("---\n", 2)[2]
    assert len(body.strip()) > 400, f"{name}: body is a stub"


# --- the governance constraint (spec 12.5) --------------------------------


def _run_assessment_text() -> str:
    return (SKILLS_DIR / "wayfinder-run-assessment" / "SKILL.md").read_text(encoding="utf-8")


def test_the_assessment_skill_forbids_auto_approve_on_critical_risk():
    """Spec 12.5. The gate exists to put a human in the loop. An agent that
    approves its own CRITICAL finding has removed the only thing the gate was
    for, and the audit trail would then show a review that never happened."""
    text = _run_assessment_text().lower()
    assert "--auto-approve" in text
    assert "never" in text or "do not" in text or "forbidden" in text


def test_the_assessment_skill_tells_the_agent_to_stop_at_the_gate():
    text = _run_assessment_text().lower()
    assert "stop" in text
    assert "--approve-note" in text and "--reject" in text


def test_the_assessment_skill_forbids_inventing_a_reviewer_note():
    """The note is the audit record of a human judgement. A paraphrase is a
    fabricated record, which is worse than no record because it looks real."""
    text = _run_assessment_text().lower()
    assert "verbatim" in text
    assert "invent" in text or "paraphrase" in text or "fabricat" in text


def test_the_assessment_skill_states_why_not_merely_what():
    """A rule with no reason attached is one an agent talks itself out of."""
    text = _run_assessment_text().lower()
    assert "decoration" in text or "decorative" in text


# --- the skills must not contradict the code -----------------------------


def test_the_assessment_skill_documents_the_real_exit_codes():
    from wayfinder import cli

    text = _run_assessment_text()
    # `str(code) in text` passed on any prose containing a digit. The codes are
    # documented in a table, so match the table cell, as test_examples does.
    for code in (cli.EXIT_OK, cli.EXIT_BAD_PROFILE, cli.EXIT_NO_TTY, cli.EXIT_GOVERNANCE):
        assert f"| {code} |" in text, f"exit code {code} is not in the skill's table"


def test_the_regulation_skill_points_at_the_real_knowledge_base():
    """If the file or symbol is renamed, this test fails instead of an agent
    being sent to edit a file that no longer exists."""
    from wayfinder.agents import risk_compliance

    text = (SKILLS_DIR / "wayfinder-extend-regulations" / "SKILL.md").read_text(encoding="utf-8")
    assert "src/wayfinder/agents/risk_compliance.py" in text
    assert "REGULATION_KNOWLEDGE_BASE" in text
    assert hasattr(risk_compliance, "REGULATION_KNOWLEDGE_BASE")
    assert "REGULATION_ALIASES" in text and hasattr(risk_compliance, "REGULATION_ALIASES")


def test_the_profile_skill_names_only_fields_the_model_accepts():
    """A skill that invents a profile field produces YAML the CLI rejects."""
    from wayfinder.models import Constraints, CurrentStack, Scale, SystemProfile

    text = (SKILLS_DIR / "wayfinder-profile-authoring" / "SKILL.md").read_text(encoding="utf-8")
    known = (
        set(SystemProfile.model_fields)
        | set(CurrentStack.model_fields)
        | set(Scale.model_fields)
        | set(Constraints.model_fields)
    )
    # Every `key:` at the start of a line inside the skill's YAML examples must
    # be a real field.
    import re

    for block in re.findall(r"```yaml\n(.*?)```", text, re.DOTALL):
        for line in block.splitlines():
            m = re.match(r"\s*([a-z_]+):", line)
            if m and m.group(1) not in known:
                pytest.fail(f"unknown profile field in the skill's YAML: {m.group(1)}")


def test_the_review_skill_names_the_real_report_sections():
    text = (SKILLS_DIR / "wayfinder-roadmap-review" / "SKILL.md").read_text(encoding="utf-8")
    for section in ("Data Migration", "Business Value", "Operating Model"):
        assert section in text


# --- the skills must not contradict each other or the CLI's real behaviour --
#
# These exist because the first version of these skills described a workflow
# the CLI does not have (a cross-process "resume", which MemorySaver cannot do)
# and gave two skills contradictory advice about `--auto-approve`.


def test_the_assessment_skill_does_not_claim_a_cross_process_resume():
    """`MemorySaver` is in-process: a second `wayfinder run` re-runs the graph,
    it does not resume the paused one. A skill that says "resume" teaches an
    agent to tell the human something false about what just happened."""
    text = _run_assessment_text().lower()
    assert "not a resume" in text or "second run, not a resume" in text
    assert "in-process" in text
    assert "deterministic" in text, "must explain why re-running is safe"


def test_the_assessment_skill_presents_exit_three_as_expected_not_as_an_error():
    """Framing exit 3 as an obstacle is what invites the --auto-approve
    workaround the same skill forbids."""
    text = _run_assessment_text().lower()
    assert "not a failure" in text or "expected, not an error" in text


def test_no_skill_tells_an_agent_to_validate_with_auto_approve():
    """A `--auto-approve` validation step in one skill silently overrides the
    primary rule of another."""
    for path in SKILLS_DIR.glob("*/SKILL.md"):
        if path.parent.name == "wayfinder-run-assessment":
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("wayfinder run") and "--auto-approve" in line:
                pytest.fail(f"{path.parent.name} suggests --auto-approve: {line.strip()}")


def test_the_skills_agree_that_ci_uses_auto_approve_on_critical_profiles():
    """The earlier wording said `--auto-approve` was "only for a profile with
    no CRITICAL risk", which this repo's own CI and README contradict. A rule
    an agent can see is false is a rule it will discount entirely."""
    text = _run_assessment_text().lower()
    assert "ci uses it on every example" in text or "ci smoke-test flag" in text


def test_the_profile_skill_names_the_real_taxonomy_categories():
    from wayfinder.agents.business_value import _TAXONOMY

    text = (SKILLS_DIR / "wayfinder-profile-authoring" / "SKILL.md").read_text(encoding="utf-8")
    for category, _keywords in _TAXONOMY:
        assert f"`{category}`" in text, f"taxonomy category {category!r} is not documented"


def test_the_regulation_skill_names_a_test_that_exists():
    """It tells an agent to re-run a named test after editing the EOL table.
    That test did not exist when the skill was written."""
    import re

    text = (SKILLS_DIR / "wayfinder-extend-regulations" / "SKILL.md").read_text(encoding="utf-8")
    suite = "\n".join(
        p.read_text(encoding="utf-8") for p in Path(__file__).parent.glob("test_*.py")
    )
    named = re.findall(r"`(test_[a-z0-9_]+)`", text)
    assert named, "the skill names no test"
    for test_name in named:
        assert f"def {test_name}(" in suite, f"{test_name} is named by the skill but does not exist"


def test_every_file_path_named_in_a_skill_exists():
    """A skill that sends an agent to a path that does not exist wastes the
    agent's turn and teaches it the docs are unreliable."""
    import re

    root = Path(__file__).parent.parent
    for path in SKILLS_DIR.glob("*/SKILL.md"):
        for ref in re.findall(r"`((?:src|tests|examples)/[\w/.\[\]-]+)`", path.read_text(encoding="utf-8")):
            assert (root / ref).exists(), f"{path.parent.name} points at missing {ref}"
