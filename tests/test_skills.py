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
    for code in (cli.EXIT_BAD_PROFILE, cli.EXIT_NO_TTY, cli.EXIT_GOVERNANCE):
        assert str(code) in text, f"exit code {code} is not documented"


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
