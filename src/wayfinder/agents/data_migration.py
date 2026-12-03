"""Data migration agent: assesses the data tier the other agents ignore.

The profile declares a database and a daily transaction volume, and before this
agent nothing read either -- so a system running an end-of-support database got
a migration roadmap that never mentioned it.

Three decisions, each one a reader could disagree with:

- whether the current database is out of vendor support;
- how much data has to move, as a volume class;
- how it should move -- a bulk reload, continuous replication, or writing to
  both systems -- which follows from the cutover window and the SLA, not from
  the volume alone.

Every end-of-support date is verified against a primary vendor source and
carries the date it was checked. A hard-coded support date is wrong by default a
year later, so ``EOL_VERIFIED_ON`` travels into the report rather than sitting
silently in the code.
"""

from __future__ import annotations

import re
from typing import Optional

from ..llm import Narrator
from ..models import DataMigrationFinding, MigrationMechanism, SystemProfile, VolumeClass

#: When the dates below were last checked against vendor sources.
EOL_VERIFIED_ON = "2026-12-03"

#: Database versions past vendor end of support, mapped to the date support
#: ended. Verified 2026-12-03:
#:   - Oracle Lifetime Support policy (11.2 Extended ended 2020-12-31;
#:     12.1 Extended ended 2022-07-31)
#:   - Microsoft product lifecycle (SQL Server 2012 Extended 2022-07-12;
#:     SQL Server 2014 Extended 2024-07-09)
#:   - PostgreSQL support policy (14 reached community EOL 2026-11-12)
#:
#: MySQL 5.x and DB2 9.x are deliberately ABSENT: they were candidates but
#: their dates were never confirmed against a vendor source, and an unverified
#: entry in this table is worse than a missing one, because the whole claim of
#: this tool is that its facts are inspectable.
DATABASE_EOL: dict[str, dict[str, str]] = {
    "Oracle Database": {"11g": "2020-12-31", "12c": "2022-07-31"},
    "SQL Server": {"2012": "2022-07-12", "2014": "2024-07-09"},
    "PostgreSQL": {"14": "2026-11-12"},
}

#: Product detection: the first pattern whose keyword appears in the declared
#: database string wins, paired with how to pull its version token out.
_PRODUCTS: list[tuple[str, str, str]] = [
    # (product name, keyword to find, version pattern)
    ("Oracle Database", "oracle", r"(\d+\s*[a-z])"),
    ("SQL Server", "sql server", r"(\d{4})"),
    ("PostgreSQL", "postgres", r"(\d+)"),
    ("MySQL", "mysql", r"(\d+(?:\.\d+)?)"),
    ("Db2", "db2", r"(\d+(?:\.\d+)?)"),
    ("MongoDB", "mongo", r"(\d+)"),
    ("Cassandra", "cassandra", r"(\d+)"),
]

#: Words that mean the change window genuinely constrains a cutover. A window
#: that merely exists is NOT restrictive -- `discovery` currently treats any
#: declared window as narrow, which over-triggers; this agent judges the text.
#: Spec 13.2: the disagreement is deliberate for Stage A and resolved in Stage B
#: by fixing discovery, not by matching its mistake here.
_RESTRICTIVE_WINDOW_MARKERS = (
    "weekend",
    "monthly",
    "quarterly",
    "annual",
    "freeze",
    "month-end",
    "year-end",
    "once a",
    "twice a",
)

_VOLUME_THRESHOLDS = ((100_000, VolumeClass.S), (2_000_000, VolumeClass.M), (20_000_000, VolumeClass.L))

#: An SLA at or beyond this many nines leaves no usable cutover window.
_NEAR_ZERO_DOWNTIME_MARKERS = ("99.99", "99.995", "99.999", "100%")


def _identify_database(declared: str) -> tuple[Optional[str], Optional[str]]:
    """Return ``(product, version)`` parsed from the free-text database field."""
    text = (declared or "").casefold()
    for product, keyword, version_pattern in _PRODUCTS:
        index = text.find(keyword)
        if index == -1:
            continue
        # The version must sit IMMEDIATELY after the product keyword, not
        # merely somewhere after it. Searching the whole string -- or even the
        # remainder -- read an operating-system version as the database
        # version: "SQL Server on Windows Server 2012" reported "SQL Server
        # 2012 is past vendor end of support (ended 2022-07-12; support dates
        # verified 2026-12-03)". A false fact carrying a verification date is
        # worse than silence, by this module's own stated standard, so an
        # unclear string yields no version and the report says "not assessed".
        remainder = text[index + len(keyword) :]
        # Consume the tail of the product word itself ("postgres" matches
        # "postgresql", leaving "ql"), then only noise words.
        remainder = re.sub(r"^[a-z]*", "", remainder, count=1)
        remainder = re.sub(r"^(?:\s|[-_,:/()]|database|db|server|version|ver|v)*", "", remainder)
        match = re.match(version_pattern, remainder)
        version = match.group(1).replace(" ", "") if match else None
        return product, version
    return None, None


def _check_end_of_support(product: Optional[str], version: Optional[str]) -> Optional[str]:
    """Return the end-of-support date, or None if supported or unknown."""
    if not product or not version:
        return None
    versions = DATABASE_EOL.get(product, {})
    if version in versions:
        return versions[version]
    # PostgreSQL 14.2 and the like: match on the major version.
    major = version.split(".")[0]
    return versions.get(major)


def _classify_volume(daily_transactions: Optional[int]) -> VolumeClass:
    """Classify the daily transaction volume.

    A missing or negative value classifies as S rather than raising: `Scale`
    has no lower bound, so a negative number validates and reaches here, and an
    absurd input must not produce an XL programme.
    """
    if daily_transactions is None or daily_transactions < 0:
        return VolumeClass.S
    for threshold, volume_class in _VOLUME_THRESHOLDS:
        if daily_transactions < threshold:
            return volume_class
    return VolumeClass.XL


def _is_restrictive_window(change_window: Optional[str]) -> bool:
    if not change_window:
        return False
    text = change_window.casefold()
    return any(marker in text for marker in _RESTRICTIVE_WINDOW_MARKERS)


def _leaves_no_cutover_window(uptime_sla: Optional[str]) -> bool:
    if not uptime_sla:
        return False
    return any(marker in uptime_sla for marker in _NEAR_ZERO_DOWNTIME_MARKERS)


def _choose_mechanism(profile: SystemProfile, volume: VolumeClass) -> MigrationMechanism:
    """Pick how the data moves.

    Order matters: an SLA that leaves no downtime at all rules out both other
    options regardless of how little data there is, so it is checked first.
    """
    if _leaves_no_cutover_window(profile.constraints.uptime_sla):
        return MigrationMechanism.DUAL_WRITE
    if _is_restrictive_window(profile.constraints.change_window):
        return MigrationMechanism.CDC_REPLICATION
    if volume in (VolumeClass.L, VolumeClass.XL):
        return MigrationMechanism.CDC_REPLICATION
    return MigrationMechanism.DUMP_RESTORE


def _assess_reversibility(
    mechanism: MigrationMechanism,
    volume: VolumeClass,
    restrictive_window: bool = False,
) -> bool:
    """Can the cutover be undone inside the cutover window?

    Saying yes when the answer is no is the worst kind of wrong in a migration
    plan: a rollback the team believes in and does not have.

    This used to test `(DUMP_RESTORE, XL)` only -- a pair `_choose_mechanism`
    can never produce, because it routes every L and XL volume to CDC before
    DUMP_RESTORE is reachable. The result was that no real profile could ever
    be reported as irreversible, while the report carried a warning block for
    that case and the roadmap-review skill told a human to look for it.

    Reversibility is a property of how much data has to move back and how long
    the window is, not of the mechanism alone:

    - A bulk reload of an L or XL dataset cannot be re-run inside a window.
    - CDC at XL volume under a restrictive window cannot be unwound in time
      either: the replica has to be rebuilt, and the window does not allow it.
    - Dual-write keeps the source authoritative, so cutting back is real.
    """
    if mechanism is MigrationMechanism.DUAL_WRITE:
        return True
    if mechanism is MigrationMechanism.DUMP_RESTORE and volume in (VolumeClass.L, VolumeClass.XL):
        return False
    if (
        mechanism is MigrationMechanism.CDC_REPLICATION
        and volume is VolumeClass.XL
        and restrictive_window
    ):
        return False
    return True


def run(profile: SystemProfile, narrator: Narrator) -> DataMigrationFinding:
    declared = profile.current_stack.database
    product, version = _identify_database(declared)
    eol_date = _check_end_of_support(product, version)
    volume = _classify_volume(profile.scale.daily_transactions)
    mechanism = _choose_mechanism(profile, volume)
    reversible = _assess_reversibility(
        mechanism, volume, _is_restrictive_window(profile.constraints.change_window)
    )

    brief_lines = [
        f"- current data store: {declared or 'not declared'}",
        f"- data volume class: {volume.value}",
        f"- recommended migration mechanism: {mechanism.value}",
    ]
    if eol_date:
        brief_lines.insert(
            1,
            f"- {product} {version} passed vendor end of support on {eol_date}: "
            "migrating onto a supported version is part of this programme, not a follow-on",
        )
    elif product is None:
        brief_lines.append(
            "- the declared data store was not recognised, so its support status was not assessed"
        )
    elif version is None:
        # A known product with no version used to produce no line at all, so a
        # reader saw only volume and mechanism and concluded support had been
        # checked and was fine. "Not assessed" and "supported" must never look
        # the same, which is the rule risk_compliance states for regulations.
        brief_lines.append(
            f"- {product} was recognised but no version was declared, so its support "
            "status was not assessed: state the version to get a dated answer"
        )
    if not reversible:
        brief_lines.append(
            "- this mechanism at this volume is NOT reversible inside a cutover window: "
            "plan a forward-fix strategy rather than relying on rollback"
        )

    summary = narrator.narrate(role="data migration advisor", brief="\n".join(brief_lines))

    return DataMigrationFinding(
        database_product=product or "unrecognised",
        database_version=version,
        version_recognised=version is not None,
        end_of_support=eol_date is not None,
        end_of_support_date=eol_date,
        eol_verified_on=EOL_VERIFIED_ON,
        volume_class=volume,
        mechanism=mechanism,
        reversible=reversible,
        summary=summary,
    )
