"""Seed live email and webform launch eligibility

Revision ID: d7f2a9c4e6b1
Revises: c6e4f8a2d9b0
Create Date: 2026-07-30 00:00:00.000000

"""

from datetime import datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7f2a9c4e6b1"
down_revision: Union[str, Sequence[str], None] = "c6e4f8a2d9b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


AUTOPILOT_LIVE_DISCLOSURE_VERSION = "email-v2-2026-04"
MIGRATION_SOURCE = f"migration:{revision}"
MIGRATION_EFFECTIVE_FROM = datetime(2026, 7, 30)
ACTIVE_LIVE_RULE_INDEX = "uq_autopilot_launch_eligibility_active_live_rule"
LIVE_CHANNELS = ("email", "webform")
SUPPORTED_US_STATE_CODES = (
    "AK",
    "AL",
    "AR",
    "AZ",
    "CA",
    "CO",
    "CT",
    "DC",
    "DE",
    "FL",
    "GA",
    "HI",
    "IA",
    "ID",
    "IL",
    "IN",
    "KS",
    "KY",
    "LA",
    "MA",
    "MD",
    "ME",
    "MI",
    "MN",
    "MO",
    "MS",
    "MT",
    "NC",
    "ND",
    "NE",
    "NH",
    "NJ",
    "NM",
    "NV",
    "NY",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VA",
    "VT",
    "WA",
    "WI",
    "WV",
    "WY",
)


launch_eligibility_rules = sa.table(
    "autopilot_launch_eligibility_rules",
    sa.column("id", sa.Integer()),
    sa.column("state_code", sa.String()),
    sa.column("channel", sa.String()),
    sa.column("status", sa.String()),
    sa.column("disclosure_version", sa.String()),
    sa.column("reason", sa.Text()),
    sa.column("source", sa.String()),
    sa.column("active", sa.Boolean()),
    sa.column("effective_from", sa.DateTime()),
    sa.column("effective_to", sa.DateTime()),
    sa.column("metadata_json", sa.JSON()),
    sa.column("created_at", sa.DateTime()),
    sa.column("updated_at", sa.DateTime()),
)


def _sync_postgresql_id_sequence(bind) -> None:
    if bind.dialect.name != "postgresql":
        return
    bind.execute(
        sa.text(
            """
            SELECT setval(
                pg_get_serial_sequence('autopilot_launch_eligibility_rules', 'id'),
                GREATEST(COALESCE(MAX(id), 0), 1),
                COALESCE(MAX(id), 0) > 0
            )
            FROM autopilot_launch_eligibility_rules
            """
        )
    )


def _create_active_live_rule_index(bind) -> None:
    if bind.dialect.name not in {"postgresql", "sqlite"}:
        return
    existing_indexes = {
        index["name"]
        for index in sa.inspect(bind).get_indexes("autopilot_launch_eligibility_rules")
    }
    if ACTIVE_LIVE_RULE_INDEX in existing_indexes:
        return
    predicate = sa.text(
        "active IS TRUE "
        "AND status = 'eligible' "
        "AND channel IN ('email', 'webform') "
        f"AND disclosure_version = '{AUTOPILOT_LIVE_DISCLOSURE_VERSION}'"
    )
    op.create_index(
        ACTIVE_LIVE_RULE_INDEX,
        "autopilot_launch_eligibility_rules",
        ["state_code", "channel", "disclosure_version"],
        unique=True,
        postgresql_where=predicate,
        sqlite_where=predicate,
    )


def upgrade() -> None:
    bind = op.get_bind()

    bind.execute(
        launch_eligibility_rules.update()
        .where(
            launch_eligibility_rules.c.id.in_((2, 3)),
            launch_eligibility_rules.c.source == "seed",
            launch_eligibility_rules.c.state_code == "TX",
            launch_eligibility_rules.c.channel.in_(LIVE_CHANNELS),
            launch_eligibility_rules.c.active.is_(True),
        )
        .values(
            active=False,
            effective_to=MIGRATION_EFFECTIVE_FROM,
            updated_at=MIGRATION_EFFECTIVE_FROM,
        )
    )

    next_id = int(
        bind.execute(sa.select(sa.func.coalesce(sa.func.max(launch_eligibility_rules.c.id), 0))).scalar_one()
    ) + 1
    for state_code in SUPPORTED_US_STATE_CODES:
        for channel in LIVE_CHANNELS:
            matching_rows = list(
                bind.execute(
                    sa.select(
                        launch_eligibility_rules.c.id,
                        launch_eligibility_rules.c.status,
                        launch_eligibility_rules.c.disclosure_version,
                    ).where(
                        launch_eligibility_rules.c.state_code == state_code,
                        launch_eligibility_rules.c.channel == channel,
                        launch_eligibility_rules.c.active.is_(True),
                        sa.or_(
                            launch_eligibility_rules.c.disclosure_version
                            == AUTOPILOT_LIVE_DISCLOSURE_VERSION,
                            launch_eligibility_rules.c.disclosure_version.is_(None),
                        ),
                    )
                ).mappings()
            )
            if matching_rows:
                if (
                    len(matching_rows) == 1
                    and matching_rows[0]["status"] == "eligible"
                    and matching_rows[0]["disclosure_version"]
                    == AUTOPILOT_LIVE_DISCLOSURE_VERSION
                ):
                    continue
                raise RuntimeError(
                    "Cannot seed launch eligibility while an overlapping active rule "
                    f"exists for {state_code}/{channel}/{AUTOPILOT_LIVE_DISCLOSURE_VERSION}."
                )

            bind.execute(
                launch_eligibility_rules.insert().values(
                    id=next_id,
                    state_code=state_code,
                    channel=channel,
                    status="eligible",
                    disclosure_version=AUTOPILOT_LIVE_DISCLOSURE_VERSION,
                    reason=(
                        f"{channel.title()} outreach is eligible for policy-checked "
                        f"Autopilot execution in {state_code} with the current disclosure."
                    ),
                    source=MIGRATION_SOURCE,
                    active=True,
                    effective_from=MIGRATION_EFFECTIVE_FROM,
                    effective_to=None,
                    metadata_json={
                        "migration_revision": revision,
                        "policy_checked_execution_only": True,
                    },
                    created_at=MIGRATION_EFFECTIVE_FROM,
                    updated_at=MIGRATION_EFFECTIVE_FROM,
                )
            )
            next_id += 1

    _sync_postgresql_id_sequence(bind)
    _create_active_live_rule_index(bind)


def downgrade() -> None:
    bind = op.get_bind()
    existing_indexes = {
        index["name"]
        for index in sa.inspect(bind).get_indexes("autopilot_launch_eligibility_rules")
    }
    if ACTIVE_LIVE_RULE_INDEX in existing_indexes:
        op.drop_index(
            ACTIVE_LIVE_RULE_INDEX,
            table_name="autopilot_launch_eligibility_rules",
        )
    bind.execute(
        launch_eligibility_rules.delete().where(
            launch_eligibility_rules.c.source == MIGRATION_SOURCE
        )
    )
