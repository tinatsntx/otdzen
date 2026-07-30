from collections import Counter

from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa

from packages.core.us_states import US_STATE_CODES
from packages.db.alembic.versions import (
    d7f2a9c4e6b1_seed_live_launch_eligibility as eligibility_migration,
)


def _eligibility_table(metadata: sa.MetaData) -> sa.Table:
    return sa.Table(
        "autopilot_launch_eligibility_rules",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("state_code", sa.String(), nullable=False),
        sa.Column("channel", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("disclosure_version", sa.String(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("source", sa.String(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=True),
        sa.Column("effective_from", sa.DateTime(), nullable=True),
        sa.Column("effective_to", sa.DateTime(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )


def test_live_eligibility_migration_seeds_full_matrix_and_retires_stale_tx_rows(
    monkeypatch,
):
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    table = _eligibility_table(metadata)
    metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(
            table.insert(),
            [
                {
                    "id": 2,
                    "state_code": "TX",
                    "channel": "email",
                    "status": "review_required",
                    "disclosure_version": "email-v1",
                    "source": "seed",
                    "active": True,
                },
                {
                    "id": 3,
                    "state_code": "TX",
                    "channel": "webform",
                    "status": "review_required",
                    "disclosure_version": "webform-v1",
                    "source": "seed",
                    "active": True,
                },
            ],
        )
        context = MigrationContext.configure(connection)
        monkeypatch.setattr(eligibility_migration, "op", Operations(context))

        eligibility_migration.upgrade()

        rows = list(
            connection.execute(
                sa.select(table).where(
                    table.c.active.is_(True),
                    table.c.status == "eligible",
                    table.c.channel.in_(eligibility_migration.LIVE_CHANNELS),
                    table.c.disclosure_version
                    == eligibility_migration.AUTOPILOT_LIVE_DISCLOSURE_VERSION,
                )
            ).mappings()
        )
        stale_rows = list(
            connection.execute(
                sa.select(table.c.id, table.c.active, table.c.effective_to).where(
                    table.c.id.in_((2, 3))
                )
            ).mappings()
        )
        indexes = {
            index["name"]: index
            for index in sa.inspect(connection).get_indexes(table.name)
        }

    assert eligibility_migration.SUPPORTED_US_STATE_CODES == tuple(
        sorted(US_STATE_CODES)
    )
    combinations = Counter((row["state_code"], row["channel"]) for row in rows)
    expected = {
        (state_code, channel)
        for state_code in US_STATE_CODES
        for channel in eligibility_migration.LIVE_CHANNELS
    }
    assert set(combinations) == expected
    assert all(count == 1 for count in combinations.values())
    assert len(rows) == len(US_STATE_CODES) * len(eligibility_migration.LIVE_CHANNELS)
    assert all(row["source"] == eligibility_migration.MIGRATION_SOURCE for row in rows)
    assert all(row["active"] is False and row["effective_to"] is not None for row in stale_rows)
    assert bool(
        indexes[eligibility_migration.ACTIVE_LIVE_RULE_INDEX]["unique"]
    ) is True
