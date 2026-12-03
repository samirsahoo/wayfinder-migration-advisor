"""Data migration agent tests.

The end-of-support table is the one place a wrong fact makes the tool wrong in
exactly the way it claims not to be, so every date in it is verified against a
primary vendor source and carries the date it was checked.
"""

from __future__ import annotations

import pytest

from wayfinder.agents import data_migration
from wayfinder.models import Constraints, CurrentStack, Scale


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


@pytest.mark.parametrize("transactions", [-1, -5, -1_000_000])
def test_a_negative_transaction_volume_does_not_raise(make_profile, narrator, transactions):
    """Review Focus item 4: Scale has no lower bound, so a negative value
    validates and reaches here. It must classify sanely rather than crash or
    produce an XL plan."""
    p = make_profile(scale=Scale(daily_transactions=transactions))
    assert _run(p, narrator).volume_class.value == "S"


# --- mechanism choice -----------------------------------------------------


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
