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


@pytest.mark.parametrize("reply", ["r", "reject", "no", "changes_requested"])
def test_any_non_affirmative_reply_is_read_as_requesting_changes(monkeypatch, tmp_path, reply):
    """Fail closed: anything that is not clearly an approval must not approve."""
    out = tmp_path / "report.md"
    _answers(monkeypatch, reply, "a note")
    assert cli.main(["run", TRADING, "--out", str(out)]) == 0
    assert "`changes_requested`" in _read(out)


@pytest.mark.parametrize(
    "reply",
    [
        "abort",
        "absolutely not",
        "await the DR review",
        "ask me later",
        "a bad idea",
        "against it",
        "almost, but no",
    ],
)
def test_a_reply_that_merely_starts_with_a_is_not_an_approval(
    monkeypatch, tmp_path, reply
):
    """The gate used to read `raw.startswith("a")` as approval, so a reviewer who
    typed "abort" got a report saying `approved` -- with their own refusal
    recorded as the audit note.

    The previous version of the test above claimed to pin this property while
    being parametrized over five values curated to avoid every counterexample,
    and its sibling pinned bare "a" as affirmative. Together they ratified the
    bug. These are the counterexamples.
    """
    out = tmp_path / "report.md"
    # The reply is re-prompted, so a recognised verdict follows it. If the
    # prefix rule were still in place the first reply would decide, the extra
    # answers would go unused, and the report would say `approved`.
    _answers(monkeypatch, reply, "reject", "the reviewer's actual reason")
    assert cli.main(["run", TRADING, "--out", str(out)]) == 0
    body = _read(out)
    assert "`approved`" not in body, f"{reply!r} must never approve"
    assert "`changes_requested`" in body


def test_an_unrecognised_reply_is_re_prompted_not_guessed(monkeypatch, tmp_path):
    """Guessing at an ambiguous answer is how "abort" became an approval. Ask
    again instead."""
    out = tmp_path / "report.md"
    _answers(monkeypatch, "maybe", "wat", "approve", "QSA signed off")
    assert cli.main(["run", TRADING, "--out", str(out)]) == 0
    body = _read(out)
    assert "`approved`" in body and "QSA signed off" in body


def test_an_empty_reply_is_re_prompted(monkeypatch, tmp_path):
    """Previously an empty line silently became changes_requested. Pressing
    enter is not a decision."""
    out = tmp_path / "report.md"
    _answers(monkeypatch, "", "reject", "not ready")
    assert cli.main(["run", TRADING, "--out", str(out)]) == 0
    assert "`changes_requested`" in _read(out)


def test_the_reviewers_own_words_are_never_recorded_against_the_opposite_verdict(
    monkeypatch, tmp_path
):
    """The exact shipped failure: `printf 'abort
not ready, no DR plan
'`
    produced `approved -- not ready, no DR plan`."""
    out = tmp_path / "report.md"
    _answers(monkeypatch, "abort", "reject", "not ready, no DR plan")
    assert cli.main(["run", TRADING, "--out", str(out)]) == 0
    body = _read(out)
    assert "`changes_requested`" in body
    assert "not ready, no DR plan" in body


def test_a_non_affirmative_reply_on_a_clean_profile_still_does_not_approve(
    monkeypatch, tmp_path
):
    """On a profile with no CRITICAL risk no note is requested, so the wrong
    verdict shipped completely silently."""
    profile = _markup_profile(tmp_path, "Clean System")
    out = tmp_path / "report.md"
    _answers(monkeypatch, "abort", "reject", "no")
    assert cli.main(["run", str(profile), "--out", str(out)]) == 0
    assert "`approved`" not in _read(out)


# --- error paths (Review Focus items 1, 2, 5, 6) --------------------------


def test_a_missing_profile_file_exits_two_with_a_message(capsys, tmp_path):
    rc = cli.main(["run", str(tmp_path / "nope.yaml")])
    assert rc == 2
    err = capsys.readouterr()
    assert "nope.yaml" in (err.out + err.err)
    assert "Traceback" not in (err.out + err.err)


@pytest.mark.parametrize(
    "content,label",
    [
        ("", "empty-file"),
        ("- a\n- b\n", "yaml-list"),
        ("just a string\n", "yaml-scalar"),
        ("name: [unclosed\n", "malformed-yaml"),
        ("description: no name field\n", "missing-required-name"),
        ("name: 123\nscale: not-a-mapping\n", "wrong-field-type"),
    ],
)
def test_an_unusable_profile_exits_two_without_a_traceback(capsys, tmp_path, content, label):
    """Review Focus item 1. An empty file makes yaml.safe_load return None and
    model_validate(None) raise; a user expects a readable error, not a stack
    trace from the middle of pydantic."""
    bad = tmp_path / f"{label}.yaml"
    bad.write_text(content, encoding="utf-8")
    rc = cli.main(["run", str(bad)])
    assert rc == 2, label
    assert "Traceback" not in capsys.readouterr().out


def test_out_pointing_at_a_directory_exits_two(capsys, tmp_path):
    """Review Focus item 5. The write happens after the whole graph has run, so
    an unhandled error here loses all the work."""
    target = tmp_path / "a_directory"
    target.mkdir()
    rc = cli.main(["run", RETAIL, "--auto-approve", "--out", str(target)])
    assert rc == 2
    assert "Traceback" not in capsys.readouterr().out


def test_out_in_a_nonexistent_directory_exits_two(capsys, tmp_path):
    rc = cli.main(
        ["run", RETAIL, "--auto-approve", "--out", str(tmp_path / "no" / "such" / "r.md")]
    )
    assert rc == 2
    assert "Traceback" not in capsys.readouterr().out


def test_a_non_ascii_system_name_survives_a_cp1252_console(tmp_path, monkeypatch):
    """Review Focus item 2. A default Windows console is cp1252, and rich
    resolves sys.stdout at print time, so a name it cannot encode would raise
    UnicodeEncodeError after the whole graph has run.

    The rupee sign is used deliberately: it genuinely fails cp1252, whereas
    accented Latin characters and em dashes encode fine and would prove nothing.
    """
    import io

    profile = tmp_path / "unicode.yaml"
    profile.write_text(
        "name: ₹ Payments Core\n"
        "current_stack:\n  integration: ['REST']\n  deployment: cloud_kubernetes\n"
        "constraints:\n  regulatory: ['SOX']\n",
        encoding="utf-8",
    )
    out = tmp_path / "report.md"
    monkeypatch.setattr(
        "sys.stdout", io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    )
    assert cli.main(["run", str(profile), "--auto-approve", "--out", str(out)]) == 0
    assert "₹" in out.read_text(encoding="utf-8")


def test_report_text_containing_rich_markup_does_not_crash(tmp_path, capsys):
    """Review Focus item 6. console.print parses [...] as rich markup, so a
    profile whose text contains '[/]' raised MarkupError after the full graph
    had run. Risk descriptions already carry [PCI DSS] and [CRITICAL] tags that
    survived only by luck."""
    profile = tmp_path / "markup.yaml"
    profile.write_text(
        "name: Tag Test\n"
        "description: 'contains [/] and [bold] and [not-a-style] markup'\n"
        "current_stack:\n  integration: ['REST']\n  deployment: cloud_kubernetes\n"
        "constraints:\n  regulatory: ['SOX']\n"
        "business_drivers: ['cut cost [/] now']\n",
        encoding="utf-8",
    )
    assert cli.main(["run", str(profile), "--auto-approve"]) == 0
    assert "Migration & Transformation Roadmap" in capsys.readouterr().out


def test_bracketed_tags_in_the_report_are_not_stripped(tmp_path, capsys):
    """The risk register's [PCI DSS] prefixes must reach the reader intact; if
    rich consumed them the severity tags would silently vanish."""
    cli.main(["run", TRADING, "--auto-approve"])
    out = capsys.readouterr().out
    assert "[PCI DSS]" in out
    assert "[CRITICAL]" in out


# --- gate failures --------------------------------------------------------


def test_no_tty_at_the_interactive_gate_exits_three(monkeypatch, capsys):
    """A CI job that forgets --auto-approve should get a clear exit code, not a
    stack trace from console.input."""
    def _raise(*a, **k):
        raise EOFError()

    monkeypatch.setattr(cli.console, "input", _raise)
    rc = cli.main(["run", RETAIL])
    assert rc == 3
    assert "Traceback" not in capsys.readouterr().out


def test_a_governance_error_exits_four(monkeypatch, capsys):
    """Reachable if a caller supplies an invalid decision; the exit code has to
    distinguish a rejected decision from a bad profile."""
    monkeypatch.setattr(cli, "AUTO_APPROVAL_NOTE", "   ")
    rc = cli.main(["run", TRADING, "--auto-approve"])
    assert rc == 4
    assert "Traceback" not in capsys.readouterr().out


def test_exit_codes_are_distinct_per_failure_class():
    assert {cli.EXIT_OK, cli.EXIT_BAD_PROFILE, cli.EXIT_NO_TTY, cli.EXIT_GOVERNANCE} == {
        0,
        2,
        3,
        4,
    }


# --- rich markup in user-controlled fields (Review Focus 6, part 2) -------
#
# `markup=False` on the report print closed only half of this. Four other calls
# interpolate profile text into a markup-parsed string: the `console.rule`
# banner, the governance Panel's system name, its critical-risk join, and the
# error prints. The first version of these tests put `[/]` in `description` and
# `business_drivers`, neither of which reaches those calls -- so they passed
# while `name: "Tag [/] Test"` still crashed before the gate.


def _markup_profile(tmp_path, name: str, **extra) -> Path:
    body = (
        f'name: "{name}"\n'
        "current_stack:\n  integration: ['REST']\n  deployment: cloud_kubernetes\n"
        "constraints:\n  regulatory: ['SOX']\n"
    )
    for k, v in extra.items():
        body += f"{k}: {v}\n"
    p = tmp_path / "markup.yaml"
    p.write_text(body, encoding="utf-8")
    return p


@pytest.mark.parametrize(
    "name",
    [
        "Tag [/] Test",
        "Ledger [bold] Core",
        "Core [not-a-style] Ledger",
        "Payments [/bold] Hub",
        "Trading [red]Desk",
    ],
)
def test_markup_in_the_system_name_does_not_crash_the_banner(tmp_path, capsys, name):
    """`console.rule(f"... assessing {profile.name}")` parses the name as rich
    markup, so this crashed with MarkupError before the graph even ran."""
    profile = _markup_profile(tmp_path, name)
    out = tmp_path / "r.md"
    assert cli.main(["run", str(profile), "--auto-approve", "--out", str(out)]) == 0
    assert name in out.read_text(encoding="utf-8")


def test_markup_in_the_system_name_does_not_crash_the_governance_panel(
    tmp_path, monkeypatch
):
    """The interactive path renders the name again inside Panel.fit."""
    profile = _markup_profile(tmp_path, "Gate [/] Test")
    out = tmp_path / "r.md"
    _answers(monkeypatch, "approve")
    assert cli.main(["run", str(profile), "--out", str(out)]) == 0
    assert "Gate [/] Test" in out.read_text(encoding="utf-8")


def test_markup_in_a_critical_risk_description_does_not_crash_the_panel(
    tmp_path, monkeypatch, capsys
):
    """The panel joins critical-risk descriptions into a [red]...[/red] span.
    Risk text is built from the profile, so it is user-influenced."""
    profile = tmp_path / "crit.yaml"
    profile.write_text(
        'name: "Crit [/] System"\n'
        "current_stack:\n  integration: ['REST']\n  deployment: cloud_kubernetes\n"
        "constraints:\n  regulatory: ['PCI DSS']\n",
        encoding="utf-8",
    )
    out = tmp_path / "r.md"
    _answers(monkeypatch, "approve", "a real reviewer note")
    assert cli.main(["run", str(profile), "--out", str(out)]) == 0
    assert "`approved`" in out.read_text(encoding="utf-8")


def test_markup_in_a_profile_path_does_not_crash_the_error_print(tmp_path, capsys):
    """`console.print(f"[red]error:[/red] {exc}")` interpolates the path, which
    the user controls."""
    # "/" cannot appear in a Windows filename, so use the bracket pair alone.
    bad = tmp_path / "has [bold] brackets.yaml"
    bad.write_text("", encoding="utf-8")
    assert cli.main(["run", str(bad)]) == 2
    assert "Traceback" not in capsys.readouterr().out


def test_the_name_is_still_readable_in_the_banner(tmp_path, capsys):
    """Escaping must not swallow the name: a fix that strips the brackets would
    pass every test above while quietly corrupting output."""
    profile = _markup_profile(tmp_path, "Plain Ledger")
    cli.main(["run", str(profile), "--auto-approve"])
    assert "Plain Ledger" in capsys.readouterr().out
