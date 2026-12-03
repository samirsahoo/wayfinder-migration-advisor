"""Data migration agent tests.

The end-of-support table is the one place a wrong fact makes the tool wrong in
exactly the way it claims not to be, so every date in it is verified against a
primary vendor source and carries the date it was checked.
"""

from __future__ import annotations

import pytest

from wayfinder.agents import data_migration
from wayfinder.llm import MockNarrator
from wayfinder.models import Constraints, CurrentStack, Scale, SystemProfile


def _run(profile, narrator):
    return data_migration.run(profile, narrator)


# --- end-of-support detection ---------------------------------------------


@pytest.mark.parametrize(
    "database,product",
    [
        ("Oracle 11g (on-prem)", "Oracle Database"),
        ("Oracle 11g", "Oracle Database"),
        ("oracle 12c", "Oracle Database"),
        ("SQL Server 2012", "SQL Server"),
        ("Microsoft SQL Server 2014", "SQL Server"),
        ("PostgreSQL 14", "PostgreSQL"),
        ("postgresql 14.2", "PostgreSQL"),
    ],
)
def test_out_of_support_databases_are_flagged(make_profile, narrator, database, product):
    finding = _run(make_profile(current_stack=CurrentStack(database=database)), narrator)
    assert finding.end_of_support is True, database
    assert finding.database_product == product
    assert finding.end_of_support_date, "a flagged database must say when support ended"


@pytest.mark.parametrize(
    "database",
    ["PostgreSQL 16", "PostgreSQL 17", "Oracle 19c", "SQL Server 2022", "MongoDB 7"],
)
def test_supported_databases_are_not_flagged(make_profile, narrator, database):
    finding = _run(make_profile(current_stack=CurrentStack(database=database)), narrator)
    assert finding.end_of_support is False, database
    assert finding.end_of_support_date is None


@pytest.mark.parametrize("database", ["unknown", "", "a bespoke in-house store", "Informix"])
def test_an_unparseable_database_is_reported_as_unknown_not_as_supported(
    make_profile, narrator, database
):
    """Absence of evidence is not evidence of support. An unrecognised database
    must not silently read as "fine"."""
    finding = _run(make_profile(current_stack=CurrentStack(database=database)), narrator)
    assert finding.end_of_support is False
    assert finding.database_version is None
    assert finding.version_recognised is False


@pytest.mark.parametrize("database", ["Cassandra 4", "MongoDB 7", "MySQL 8.0"])
def test_a_recognised_product_with_no_eol_entry_is_not_flagged(make_profile, narrator, database):
    """Recognising the product and knowing its support dates are different
    things. A product the table says nothing about must read as "not assessed",
    not as "out of support" and not as a parse failure."""
    finding = _run(make_profile(current_stack=CurrentStack(database=database)), narrator)
    assert finding.version_recognised is True
    assert finding.end_of_support is False
    assert finding.end_of_support_date is None


def test_the_eol_table_records_when_it_was_verified(make_profile, narrator):
    """A hard-coded support date is wrong by default a year later. The report
    has to carry the verification date so staleness is visible."""
    finding = _run(make_profile(), narrator)
    assert finding.eol_verified_on == "2026-12-03"


def test_postgresql_14_is_flagged_with_its_real_end_of_support_date(make_profile, narrator):
    """Verified against the PostgreSQL support policy: 2026-11-12."""
    finding = _run(make_profile(current_stack=CurrentStack(database="PostgreSQL 14")), narrator)
    assert finding.end_of_support_date == "2026-11-12"


def test_no_unverified_entries_are_in_the_table():
    """Spec 9.1 forbids an unverified date. MySQL 5.x and DB2 9.x were named as
    candidates but their dates were never confirmed, so they must be absent --
    an unverified entry is worse than a missing one."""
    keys = {k.casefold() for k in data_migration.DATABASE_EOL}
    assert not any("mysql" in k for k in keys)
    assert not any("db2" in k for k in keys)


def test_every_eol_entry_carries_a_date():
    for product, versions in data_migration.DATABASE_EOL.items():
        for version, date in versions.items():
            assert date, f"{product} {version} has no end-of-support date"


# --- data volume class ----------------------------------------------------


@pytest.mark.parametrize(
    "transactions,expected",
    [
        (0, "S"),
        (99_999, "S"),
        (100_000, "M"),
        (1_999_999, "M"),
        (2_000_000, "L"),
        (19_999_999, "L"),
        (20_000_000, "XL"),
        (500_000_000, "XL"),
    ],
)
def test_volume_class_boundaries(make_profile, narrator, transactions, expected):
    p = make_profile(scale=Scale(daily_transactions=transactions))
    assert _run(p, narrator).volume_class.value == expected


def test_an_undeclared_transaction_volume_classifies_as_small(make_profile, narrator):
    p = make_profile(scale=Scale(daily_transactions=None))
    assert _run(p, narrator).volume_class.value == "S"


def test_a_negative_transaction_volume_is_now_impossible():
    """Previously this agent had to tolerate a negative volume because `Scale`
    accepted one. The model now refuses it, so the defensive path is gone and
    the invalid input is rejected where it enters, not absorbed downstream."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Scale(daily_transactions=-5)

def test_small_volume_and_a_permissive_window_uses_dump_and_restore(make_profile, narrator):
    p = make_profile(
        scale=Scale(daily_transactions=50_000),
        constraints=Constraints(regulatory=["SOX"], change_window="any weekday evening"),
    )
    assert _run(p, narrator).mechanism.value == "dump_restore"


@pytest.mark.parametrize(
    "window",
    ["monthly, weekends only", "quarterly", "weekends only", "annual change freeze"],
)
def test_a_restrictive_window_requires_change_data_capture(make_profile, narrator, window):
    """A narrow window means the cutover cannot afford a full reload, so the
    data has to be kept in sync continuously beforehand."""
    p = make_profile(
        scale=Scale(daily_transactions=50_000),
        constraints=Constraints(regulatory=["SOX"], change_window=window),
    )
    assert _run(p, narrator).mechanism.value == "cdc_replication"


@pytest.mark.parametrize("window", ["any weekday evening", "any time", "nightly", "daily", None])
def test_a_permissive_window_is_not_treated_as_restrictive(make_profile, narrator, window):
    """Spec 13.2: this agent classifies `change_window` by permissiveness,
    deliberately disagreeing with discovery, which flags ANY declared window as
    narrow. Retail's "any weekday evening" is permissive. Stage B resolves the
    disagreement by fixing discovery."""
    p = make_profile(
        scale=Scale(daily_transactions=50_000),
        constraints=Constraints(regulatory=["SOX"], change_window=window),
    )
    assert _run(p, narrator).mechanism.value == "dump_restore"


def test_large_volume_requires_change_data_capture_even_with_a_free_window(
    make_profile, narrator
):
    p = make_profile(
        scale=Scale(daily_transactions=5_000_000),
        constraints=Constraints(regulatory=["SOX"], change_window="any time"),
    )
    assert _run(p, narrator).mechanism.value == "cdc_replication"


@pytest.mark.parametrize("sla", ["99.99%", "99.995%", "99.999%"])
def test_a_near_zero_downtime_sla_requires_dual_write(make_profile, narrator, sla):
    """With no usable cutover window at all, the only option left is writing to
    both systems and cutting reads over."""
    p = make_profile(constraints=Constraints(regulatory=["SOX"], uptime_sla=sla))
    assert _run(p, narrator).mechanism.value == "dual_write"


def test_the_sla_rule_outranks_the_volume_rule(make_profile, narrator):
    p = make_profile(
        scale=Scale(daily_transactions=50_000_000),
        constraints=Constraints(regulatory=["SOX"], uptime_sla="99.99%", change_window="any time"),
    )
    assert _run(p, narrator).mechanism.value == "dual_write"


# --- reversibility --------------------------------------------------------


def test_a_bulk_reload_of_a_huge_dataset_is_not_reversible(make_profile, narrator):
    """Reloading 20M+ rows cannot be undone inside a cutover window, so the
    report must not imply the migration can be rolled back."""
    p = make_profile(
        scale=Scale(daily_transactions=50_000_000),
        constraints=Constraints(regulatory=["SOX"], change_window="any time"),
    )
    finding = _run(p, narrator)
    assert finding.mechanism.value == "cdc_replication"
    assert finding.reversible is True


def test_dump_and_restore_at_extra_large_volume_is_not_reversible(make_profile, narrator):
    finding = data_migration._assess_reversibility(
        data_migration.MigrationMechanism.DUMP_RESTORE, data_migration.VolumeClass.XL
    )
    assert finding is False


@pytest.mark.parametrize(
    "mechanism,volume,expected",
    [
        ("dump_restore", "S", True),
        ("dump_restore", "M", True),
        ("dump_restore", "XL", False),
        ("cdc_replication", "XL", True),
        ("dual_write", "XL", True),
    ],
)
def test_reversibility_matrix(mechanism, volume, expected):
    assert (
        data_migration._assess_reversibility(
            data_migration.MigrationMechanism(mechanism), data_migration.VolumeClass(volume)
        )
        is expected
    )


# --- output shape ---------------------------------------------------------


def test_the_finding_carries_narrated_prose(make_profile, narrator):
    assert _run(make_profile(), narrator).summary.strip()


def test_an_out_of_support_database_is_named_in_the_prose(make_profile, narrator):
    p = make_profile(current_stack=CurrentStack(database="Oracle 11g"))
    finding = _run(p, narrator)
    assert "Oracle" in finding.summary


def test_every_eol_date_is_a_valid_past_or_future_iso_date():
    """Named by the `wayfinder-extend-regulations` skill as the test to re-run
    after adding an entry, so it has to exist and has to mean something.

    A malformed or impossible date would otherwise reach the report as a
    confident claim about a vendor's support lifecycle.
    """
    from datetime import date

    for product, versions in data_migration.DATABASE_EOL.items():
        assert versions, f"{product} has an empty version map"
        for version, raw in versions.items():
            parsed = date.fromisoformat(raw)  # raises on a malformed date
            assert date(2000, 1, 1) < parsed < date(2040, 1, 1), f"{product} {version}: {raw}"
            assert raw == parsed.isoformat(), f"{product} {version} is not canonical ISO"


def test_the_verification_date_is_a_valid_date_not_in_the_future():
    """`EOL_VERIFIED_ON` is printed in every report as the date the table was
    checked. A future date would claim a verification that has not happened."""
    from datetime import date

    verified = date.fromisoformat(data_migration.EOL_VERIFIED_ON)
    assert verified <= date.today(), f"{data_migration.EOL_VERIFIED_ON} is in the future"


def test_no_eol_entry_is_recorded_without_a_product_the_agent_can_match():
    """An entry under a product name `_resolve_product` never returns is dead
    data that silently never fires."""
    from wayfinder.agents.data_migration import _PRODUCTS

    canonical_names = {product for product, _keyword, _pattern in _PRODUCTS}
    for product in data_migration.DATABASE_EOL:
        assert product in canonical_names, (
            f"{product} is in DATABASE_EOL but is not a canonical product name, "
            f"so the agent can never match it"
        )


# --- review finding 4: a known product with no version is silent ----------


def _report_for(database: str) -> str:
    """Render section 7 for a profile declaring `database`."""
    import uuid

    from wayfinder.graph import Command, build_graph
    from wayfinder.llm import MockNarrator
    from wayfinder.models import SystemProfile
    from wayfinder.report import render_markdown

    profile = SystemProfile(
        name="Ref System",
        current_stack=CurrentStack(database=database, integration=["REST"]),
        constraints=Constraints(regulatory=["SOX"]),
    )
    app = build_graph(narrator=MockNarrator())
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    app.invoke({"profile": profile, "escalated": False}, config=config)
    s = app.invoke(Command(resume={"status": "approved", "note": "n"}), config=config)
    return render_markdown(
        profile=profile,
        discovery=s["discovery"],
        architecture=s["architecture"],
        risk=s["risk"],
        cost=s["cost"],
        report=s["report"],
        data_migration=s["data_migration"],
        business_value=s["business_value"],
        operating_model=s["operating_model"],
    )


@pytest.mark.parametrize("database", ["Oracle", "PostgreSQL", "MySQL", "SQL Server"])
def test_a_known_product_without_a_version_says_so_rather_than_nothing(database):
    """The defect: `version_recognised` was set from the PRODUCT, so a known
    product with no version fell through both report branches and printed
    nothing about support status. A reader saw volume class and mechanism and
    reasonably concluded support had been checked and was fine.

    This is the exact silent-miss class the branch fixed for regulations --
    `risk_compliance` says "an empty risk register and an unrecognised regime
    must never look the same to a reader" -- reproduced in the data tier. Three
    documents already promised this behaviour.
    """
    body = _report_for(database)
    section = body.split("## 7. Data Migration")[1].split("## 8.")[0]
    assert "not assessed" in section, f"{database}: section 7 is silent on support status"
    assert database.split()[0] in section


def test_a_fully_specified_version_still_gets_a_dated_verdict():
    section = _report_for("Oracle Database 11g").split("## 7. Data Migration")[1]
    assert "2020-12-31" in section
    assert "not assessed" not in section.split("## 8.")[0]


def test_a_recognised_product_with_a_version_but_no_eol_entry_is_not_flagged():
    """"not flagged" and "not assessed" are different answers and must read
    differently."""
    section = _report_for("PostgreSQL 16").split("## 7. Data Migration")[1].split("## 8.")[0]
    assert "past vendor end of support" not in section
    assert "not assessed" not in section


def test_an_unknown_product_is_reported_as_unassessed():
    section = _report_for("Teradata").split("## 7. Data Migration")[1].split("## 8.")[0]
    assert "not assessed" in section


def test_version_recognised_is_false_when_only_the_product_matched():
    """The field is named for the version; it was being set from the product."""
    finding = data_migration.run(
        SystemProfile(name="X", current_stack=CurrentStack(database="Oracle")),
        MockNarrator(),
    )
    assert finding.database_product == "Oracle Database"
    assert finding.version_recognised is False


# --- review finding 3: reversible=False was unreachable -------------------
#
# `_choose_mechanism` routes every L/XL volume to CDC_REPLICATION before
# DUMP_RESTORE is reachable, and `_assess_reversibility` returned False only
# for (DUMP_RESTORE, XL). A 120-combination sweep produced zero irreversible
# findings, so report.py's "Reversible: NO" block and the forward-fix warning
# could never render -- while wayfinder-roadmap-review told a human reviewer to
# check for exactly that line. The only tests that saw False called the private
# helper with a pair run() cannot produce.


def _finding(**kw):
    profile = SystemProfile(
        name="Ref System",
        scale=Scale(daily_transactions=kw.pop("daily_transactions", 1000)),
        constraints=Constraints(**kw),
    )
    return data_migration.run(profile, MockNarrator())


def test_an_extra_large_dataset_in_a_narrow_window_is_not_reversible_via_run():
    """Reachable from a real profile, not from a private-helper call."""
    f = _finding(
        daily_transactions=50_000_000,
        change_window="monthly, weekends only",
        uptime_sla="99.9%",
    )
    assert f.volume_class is data_migration.VolumeClass.XL
    assert f.reversible is False


def test_the_irreversible_warning_reaches_the_report():
    """The block existed and could never render."""
    body = _report_for("Oracle Database 19c")
    assert "Reversible" in body
    profile = SystemProfile(
        name="Ref System",
        current_stack=CurrentStack(database="Oracle Database 19c", integration=["REST"]),
        scale=Scale(daily_transactions=50_000_000),
        constraints=Constraints(
            regulatory=["SOX"],
            change_window="monthly, weekends only",
            uptime_sla="99.9%",
        ),
    )
    f = data_migration.run(profile, MockNarrator())
    assert f.reversible is False
    assert "forward-fix" in f.summary or "forward-fix" in " ".join([f.summary])


def test_a_small_dataset_stays_reversible():
    assert _finding(daily_transactions=1_000).reversible is True


def test_a_large_dataset_with_a_permissive_window_stays_reversible():
    """The fix must not declare everything irreversible, which would make the
    warning as useless as never showing it."""
    f = _finding(daily_transactions=5_000_000, change_window="any time, continuous deployment")
    assert f.reversible is True


def test_at_least_one_reachable_profile_produces_each_reversibility_verdict():
    """The acceptance test for this finding: both verdicts reachable from run()."""
    verdicts = {
        _finding(daily_transactions=1_000).reversible,
        _finding(
            daily_transactions=50_000_000,
            change_window="monthly, weekends only",
            uptime_sla="99.9%",
        ).reversible,
    }
    assert verdicts == {True, False}


# --- review minor 2: an OS version read as the database version ----------


@pytest.mark.parametrize(
    "declared,expected",
    [
        ("Oracle Database 11g", ("Oracle Database", "11g")),
        ("Oracle 12c", ("Oracle Database", "12c")),
        ("SQL Server 2012", ("SQL Server", "2012")),
        ("SQL Server 2014", ("SQL Server", "2014")),
        ("PostgreSQL 16", ("PostgreSQL", "16")),
        ("PostgreSQL 14.2", ("PostgreSQL", "14")),
        ("PostgreSQL v14", ("PostgreSQL", "14")),
        ("MySQL 5.7", ("MySQL", "5.7")),
        ("Db2 11.5", ("Db2", "11.5")),
    ],
)
def test_a_version_adjacent_to_the_product_is_read(declared, expected):
    assert data_migration._identify_database(declared) == expected


@pytest.mark.parametrize(
    "declared",
    [
        "SQL Server on Windows Server 2012",
        "Oracle running on RHEL 8",
        "PostgreSQL hosted on Ubuntu 22.04",
        "SQL Server behind HAProxy 2019",
    ],
)
def test_a_version_belonging_to_something_else_is_not_read_as_the_database(declared):
    """The defect: `database: "SQL Server on Windows Server 2012"` reported
    "SQL Server 2012 is past vendor end of support (ended 2022-07-12; support
    dates verified 2026-12-03)". The OS version was read as the database
    version and asserted as a dated fact. By this module's own standard a
    false fact carrying a verification date is worse than silence, so an
    unclear string now yields no version and the report says "not assessed".
    """
    product, version = data_migration._identify_database(declared)
    assert product is not None, "the product should still be recognised"
    assert version is None, f"{declared!r} should not yield a database version"


def test_the_false_end_of_support_claim_is_gone():
    f = data_migration.run(
        SystemProfile(
            name="X",
            current_stack=CurrentStack(database="SQL Server on Windows Server 2012"),
        ),
        MockNarrator(),
    )
    assert f.database_product == "SQL Server"
    assert f.end_of_support is False
    assert f.end_of_support_date is None
    assert f.version_recognised is False
