"""CLI tests, driven through `main([...])` so argument parsing and exit codes
are exercised the way a user or a CI job meets them.

Both shipped example profiles carry a CRITICAL risk, so every approval path
here is also a test of the enforced reviewer-note rule.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from wayfinder import cli

TRADING = "examples/legacy_trading_platform.yaml"
RETAIL = "examples/retail_order_platform.yaml"


@pytest.fixture(autouse=True)
def _run_from_repo_root(monkeypatch):
    monkeypatch.chdir(Path(__file__).parent.parent)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- non-interactive decision paths ---------------------------------------


@pytest.mark.parametrize("profile", [TRADING, RETAIL])
def test_auto_approve_completes_a_critical_risk_profile(tmp_path, profile):
    """The README's headline command. It must work on a profile with a
    CRITICAL risk, which is both shipped examples."""
    out = tmp_path / "report.md"
    assert cli.main(["run", profile, "--auto-approve", "--out", str(out)]) == 0
    assert "`approved`" in _read(out)


def test_auto_approve_records_an_explicit_auto_approval_note(tmp_path):
    """An automated approval must be visibly automated in the artifact, or the
    report implies a human reviewed a CRITICAL finding when none did."""
    out = tmp_path / "report.md"
    cli.main(["run", TRADING, "--auto-approve", "--out", str(out)])
    assert cli.AUTO_APPROVAL_NOTE in _read(out)
    assert "CRITICAL risk acknowledged" in cli.AUTO_APPROVAL_NOTE


def test_approve_note_overrides_the_default(tmp_path):
    out = tmp_path / "report.md"
    assert (
        cli.main(["run", TRADING, "--approve-note", "QSA signed off 2026-11-30", "--out", str(out)])
        == 0
    )
    body = _read(out)
    assert "QSA signed off 2026-11-30" in body
    assert cli.AUTO_APPROVAL_NOTE not in body


def test_reject_records_changes_requested_with_the_note(tmp_path):
    out = tmp_path / "report.md"
    assert cli.main(["run", TRADING, "--reject", "Need a DR plan", "--out", str(out)]) == 0
    body = _read(out)
    assert "`changes_requested`" in body
    assert "Need a DR plan" in body


def test_a_rejection_is_not_an_error_exit(tmp_path):
    """Requesting changes is a successful run with a negative verdict. A
    non-zero exit would make CI treat a legitimate review as a failure."""
    out = tmp_path / "report.md"
    assert cli.main(["run", RETAIL, "--reject", "no", "--out", str(out)]) == 0


@pytest.mark.parametrize(
    "args",
    [
        ["--auto-approve", "--reject", "x"],
        ["--auto-approve", "--approve-note", "x"],
        ["--reject", "x", "--approve-note", "y"],
    ],
)
def test_conflicting_decision_flags_are_refused(args):
    """Passing two decisions silently honoured one of them before."""
    with pytest.raises(SystemExit) as exc:
        cli.main(["run", TRADING, *args])
    assert exc.value.code == 2


def test_the_report_goes_to_stdout_when_no_out_is_given(capsys):
    assert cli.main(["run", RETAIL, "--auto-approve"]) == 0
    assert "Migration & Transformation Roadmap" in capsys.readouterr().out


# --- the interactive gate -------------------------------------------------


def _answers(monkeypatch, *replies):
    it = iter(replies)
    monkeypatch.setattr(cli.console, "input", lambda *a, **k: next(it))


def test_interactive_approve_on_a_critical_risk_asks_for_a_note(monkeypatch, tmp_path):
    """Without this the README's interactive quickstart dies at the gate: both
    examples carry a CRITICAL risk and the graph refuses a blank note."""
    out = tmp_path / "report.md"
    _answers(monkeypatch, "approve", "QSA engaged 2026-11-30")
    assert cli.main(["run", TRADING, "--out", str(out)]) == 0
    body = _read(out)
    assert "`approved`" in body
    assert "QSA engaged 2026-11-30" in body


def test_interactive_approve_reprompts_until_the_note_is_not_blank(monkeypatch, tmp_path):
    out = tmp_path / "report.md"
    _answers(monkeypatch, "approve", "", "   ", "\t", "finally a real note")
    assert cli.main(["run", TRADING, "--out", str(out)]) == 0
    assert "finally a real note" in _read(out)


def test_interactive_approve_without_critical_risk_does_not_ask_for_a_note(
    monkeypatch, tmp_path
):
    """The note requirement is targeted at CRITICAL findings. Asking every time
    would turn it into a formality people type through."""
    profile = tmp_path / "clean.yaml"
    profile.write_text(
        "name: Clean System\n"
        "current_stack:\n  integration: ['REST']\n  deployment: cloud_kubernetes\n"
        "constraints:\n  regulatory: ['SOX']\n",
        encoding="utf-8",
    )
    out = tmp_path / "report.md"
    _answers(monkeypatch, "approve")  # one answer only; a second would StopIteration
    assert cli.main(["run", str(profile), "--out", str(out)]) == 0
    assert "`approved`" in _read(out)


def test_interactive_rejection_asks_for_a_note(monkeypatch, tmp_path):
    out = tmp_path / "report.md"
    _answers(monkeypatch, "reject", "Needs a rollback rehearsal")
    assert cli.main(["run", TRADING, "--out", str(out)]) == 0
    body = _read(out)
    assert "`changes_requested`" in body
    assert "Needs a rollback rehearsal" in body


@pytest.mark.parametrize("reply", ["a", "approve", "APPROVE", "Approved", "  approve  "])
def test_an_affirmative_reply_is_read_as_approval(monkeypatch, tmp_path, reply):
    out = tmp_path / "report.md"
    _answers(monkeypatch, reply, "a note")
    assert cli.main(["run", TRADING, "--out", str(out)]) == 0
    assert "`approved`" in _read(out)


@pytest.mark.parametrize("reply", ["r", "reject", "no", "changes_requested", ""])
def test_any_non_affirmative_reply_is_read_as_requesting_changes(monkeypatch, tmp_path, reply):
    """Fail closed: anything that is not clearly an approval must not approve."""
    out = tmp_path / "report.md"
    _answers(monkeypatch, reply, "a note")
    assert cli.main(["run", TRADING, "--out", str(out)]) == 0
    assert "`changes_requested`" in _read(out)
