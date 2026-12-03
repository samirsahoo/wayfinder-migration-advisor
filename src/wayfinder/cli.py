"""Command-line entry point.

    wayfinder run examples/legacy_trading_platform.yaml
    wayfinder run examples/legacy_trading_platform.yaml --auto-approve
    wayfinder run examples/legacy_trading_platform.yaml --out report.md

Runs the full agent graph against a SystemProfile YAML file, prints a live
trace of each agent as it completes, pauses at the governance gate for a
human decision (unless ``--auto-approve``/``--reject`` is passed, which is
what makes this scriptable/testable), then writes the final Markdown report.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path

import yaml
from pydantic import ValidationError
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel

from .errors import GovernanceError
from .graph import Command, build_graph
from .models import SystemProfile
from .report import render_markdown

#: Exit codes, distinct per failure class so a CI job can tell a bad profile
#: from a missing TTY from a rejected governance decision. A completed run is 0
#: whether the reviewer approved or requested changes: requesting changes is a
#: successful run with a negative verdict, not an error.
EXIT_OK = 0
EXIT_BAD_PROFILE = 2
EXIT_NO_TTY = 3
EXIT_GOVERNANCE = 4

console = Console()

# A non-interactive approval must be visibly non-interactive in the report, or
# the artifact implies a human reviewed a CRITICAL finding when none did.
AUTO_APPROVAL_NOTE = "auto-approved in non-interactive mode; CRITICAL risk acknowledged"


def _make_stdout_resilient() -> None:
    """Stop an unencodable character from destroying a finished report.

    A default Windows console is cp1252. A system name containing, say, a rupee
    sign cannot be encoded in it, and rich resolves ``sys.stdout`` at write
    time, so printing the report would raise ``UnicodeEncodeError`` *after* the
    entire graph has run -- losing all the work over one glyph.

    Switching the error handler to "replace" degrades those characters to a
    placeholder on the terminal only. ``--out`` always writes UTF-8, so the
    report itself keeps full fidelity.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors="replace")
        except (ValueError, OSError):  # pragma: no cover - stream not reconfigurable
            pass


class ProfileError(Exception):
    """A profile that cannot be loaded, with a message meant for a human."""


def load_profile(path: Path) -> SystemProfile:
    """Load and validate a SystemProfile, raising ProfileError with a readable
    message rather than letting a YAML or pydantic traceback reach the user."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ProfileError(f"no such profile file: {path}") from None
    except OSError as exc:
        raise ProfileError(f"could not read {path}: {exc}") from None

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ProfileError(f"{path} is not valid YAML: {exc}") from None

    if data is None:
        raise ProfileError(f"{path} is empty -- expected a SystemProfile mapping")
    if not isinstance(data, dict):
        raise ProfileError(
            f"{path} must contain a YAML mapping of profile fields, "
            f"got {type(data).__name__}"
        )

    try:
        return SystemProfile.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}"
            for e in exc.errors()
        )
        raise ProfileError(f"{path} is not a valid SystemProfile -- {problems}") from None


#: Replies accepted as an approval, and as a request for changes. Matching is
#: against the whole reply, never a prefix.
#:
#: This was `raw.startswith("a")`, which read "abort" and "absolutely not" as
#: approvals -- so a reviewer could refuse a roadmap and get a report saying
#: `approved` with their own refusal recorded as the audit note. A gate that
#: guesses at an ambiguous answer is not a gate. Anything unrecognised is asked
#: again rather than resolved to a default, because both defaults are wrong:
#: approving is unsafe, and silently recording "changes requested" puts a
#: verdict the reviewer did not give into the audit trail.
_APPROVE_REPLIES = frozenset({"a", "y", "approve", "approved", "approves", "yes", "ok", "okay"})
_REJECT_REPLIES = frozenset(
    {
        "r",
        "n",
        "no",
        "reject",
        "rejected",
        "rejects",
        "changes",
        "changes_requested",
        "changes requested",
        "request changes",
    }
)


def _read_verdict() -> str:
    """Ask until the reviewer gives a reply that is unambiguously one verdict."""
    while True:
        raw = console.input("[bold]approve / reject[/bold] > ").strip().lower()
        if raw in _APPROVE_REPLIES:
            return "approved"
        if raw in _REJECT_REPLIES:
            return "changes_requested"
        console.print(
            "[yellow]Not recognised. This gate does not guess: type "
            "'approve' or 'reject' exactly.[/yellow]"
        )


def _prompt_for_decision(payload: dict) -> dict:
    console.print(Panel.fit(
        f"[bold]{escape(str(payload['system_name']))}[/bold]\n"
        f"Readiness: {payload['readiness_score']}/100  |  "
        f"Pattern: {escape(str(payload['migration_pattern']))}  |  "
        f"Cost tier: {escape(str(payload['cost_tier']))}  |  "
        f"Escalated: {payload['escalated']}\n"
        + (
            f"[red]Critical risks: "
            f"{escape('; '.join(payload['critical_risks']))}[/red]\n"
            if payload["critical_risks"]
            else ""
        )
        + "\n" + escape(str(payload["prompt"])),
        title="Governance gate -- human approval required",
        border_style="yellow",
    ))
    status = _read_verdict()

    if status == "approved" and payload["critical_risks"]:
        # The graph refuses a blank note here, so asking for one is not a
        # courtesy: without it the run would die at the gate. Loop rather than
        # pass the blank through, so the reviewer fixes it in place.
        console.print(
            "[yellow]This roadmap carries a CRITICAL risk. Approving it requires a "
            "reviewer note for the audit trail.[/yellow]"
        )
        note = ""
        while not note:
            note = console.input("Reviewer note (required) > ").strip()
    elif status == "approved":
        note = ""
    else:
        note = console.input("Reviewer note > ").strip()

    return {"status": status, "note": note}


def run_command(args: argparse.Namespace) -> int:
    _make_stdout_resilient()
    try:
        profile = load_profile(Path(args.profile))
    except ProfileError as exc:
        console.print(f"[red]error:[/red] {escape(str(exc))}")
        return EXIT_BAD_PROFILE

    app = build_graph()
    thread_id = args.thread_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    # escape(): rich parses this string as markup, so a system name containing
    # "[/]" raised MarkupError before the graph had even started. Every
    # interpolation of profile-derived text below is escaped for the same
    # reason -- escape() preserves the characters, it only stops them being
    # read as tags.
    console.rule(f"[bold blue]Wayfinder[/bold blue] -- assessing {escape(profile.name)}")

    state = app.invoke({"profile": profile, "escalated": False}, config=config)

    for label in (
        "discovery",
        "architecture",
        "data_migration",
        "business_value",
        "operating_model",
        "risk",
        "cost",
    ):
        if label in state:
            console.print(f"  [green]done[/green] {label}")

    if "__interrupt__" not in state:
        console.print("[red]Graph finished without reaching the governance gate -- unexpected.[/red]")
        return EXIT_GOVERNANCE

    if args.auto_approve or args.approve_note:
        decision = {"status": "approved", "note": args.approve_note or AUTO_APPROVAL_NOTE}
    elif args.reject:
        decision = {"status": "changes_requested", "note": args.reject}
    else:
        payload = state["__interrupt__"][0].value
        try:
            decision = _prompt_for_decision(payload)
        except (EOFError, KeyboardInterrupt):
            console.print(
                "\n[red]error:[/red] the governance gate needs an interactive terminal. "
                "Pass --auto-approve, --approve-note NOTE or --reject NOTE for "
                "non-interactive use."
            )
            return EXIT_NO_TTY

    try:
        final_state = app.invoke(Command(resume=decision), config=config)
    except GovernanceError as exc:
        console.print(
            f"[red]governance gate refused the decision:[/red] {escape(str(exc))}"
        )
        return EXIT_GOVERNANCE
    report = final_state["report"]

    markdown = render_markdown(
        profile=profile,
        discovery=final_state["discovery"],
        architecture=final_state["architecture"],
        risk=final_state["risk"],
        cost=final_state["cost"],
        report=report,
        data_migration=final_state.get("data_migration"),
        business_value=final_state.get("business_value"),
        operating_model=final_state.get("operating_model"),
    )

    if args.out:
        try:
            Path(args.out).write_text(markdown, encoding="utf-8")
        except OSError as exc:
            # The graph has already run by this point, so an unhandled error
            # here throws away all of the work.
            console.print(
                f"[red]error:[/red] could not write the report to "
                f"{escape(str(args.out))}: {escape(str(exc))}"
            )
            return EXIT_BAD_PROFILE
        console.print(f"\n[bold green]Report written to {args.out}[/bold green]")
    else:
        console.print()
        # markup=False: the report is Markdown, not rich markup. Risk
        # descriptions carry tags like [PCI DSS] and [CRITICAL]; rich would
        # strip a tag matching a style name and raise MarkupError on one like
        # [/]. highlight=False stops rich recolouring report text.
        console.print(markdown, markup=False, highlight=False)

    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wayfinder", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="Run the advisory graph against a SystemProfile YAML file")
    run_parser.add_argument("profile", help="Path to a SystemProfile YAML file")
    run_parser.add_argument("--out", help="Write the Markdown report to this path instead of stdout")

    # Mutually exclusive: passing two decisions used to silently honour one.
    decision = run_parser.add_mutually_exclusive_group()
    decision.add_argument("--auto-approve", action="store_true", help="Skip the interactive gate; approve automatically, recording an explicit auto-approval note")
    decision.add_argument("--approve-note", metavar="NOTE", help="Skip the interactive gate; approve with NOTE as the reviewer note")
    decision.add_argument("--reject", metavar="NOTE", help="Skip the interactive gate; request changes with NOTE")
    run_parser.add_argument("--thread-id", help="Reuse a specific LangGraph thread id (advanced)")
    run_parser.set_defaults(func=run_command)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
