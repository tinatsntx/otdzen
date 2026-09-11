"""Buyer account export and deletion.

Deletion is a generic cascade driven by ``Base.metadata`` foreign keys so new
buyer-scoped tables are covered automatically:

1. Tables reachable from ``buyers`` via FK are ordered leaf-first. Cycles in
   the graph (e.g. ``messages`` ↔ ``autopilot_dealer_targets``) are broken by
   NULL-ing nullable intra-set FK columns on in-scope rows before deleting.
2. Each table's delete scope is a ``buyer_id = :id`` predicate when the column
   exists, or a recursive ``IN (SELECT pk FROM parent WHERE <parent scope>)``
   subquery otherwise.
3. Shared/global tables (``dealers``, ``operator_users``,
   ``authenticated_webhook_receipts``, …) are never touched.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.schema import Column, Table

from packages.db.database import Base


def _tables() -> dict[str, Table]:
    # Importing the model modules registers every table on the shared Base.
    import packages.db.models  # noqa: F401
    import packages.db.pilot_models  # noqa: F401

    return Base.metadata.tables


def _reachable_tables() -> set[str]:
    tables = _tables()
    children: dict[str, set[str]] = {}
    for t in tables.values():
        for fk in t.foreign_keys:
            children.setdefault(fk.column.table.name, set()).add(t.name)
    reachable: set[str] = set()
    frontier = ["buyers"]
    while frontier:
        node = frontier.pop()
        for child in children.get(node, ()):
            if child not in reachable:
                reachable.add(child)
                frontier.append(child)
    return reachable


def _delete_order(reachable: set[str]) -> list[str]:
    """Leaf-first order, ignoring nullable FK edges (they get NULLed first)."""
    tables = _tables()
    children: dict[str, set[str]] = {}
    for t in tables.values():
        if t.name not in reachable:
            continue
        for c in t.columns:
            for fk in c.foreign_keys:
                parent = fk.column.table.name
                if parent in reachable and not c.nullable and parent != t.name:
                    children.setdefault(t.name, set()).add(parent)
    remaining = set(reachable)
    order: list[str] = []
    while remaining:
        progressed = False
        for name in sorted(remaining):
            if not (children.get(name, set()) & remaining):
                order.append(name)
                remaining.discard(name)
                progressed = True
        if not progressed:
            raise RuntimeError(f"non-nullable FK cycle among: {sorted(remaining)}")
    return order


def _scope_predicate(table_name: str, buyer_id: int, _seen: frozenset[str] = frozenset()):
    """Return a WHERE clause scoping ``table_name`` rows to ``buyer_id``.

    Returns ``None`` when the table cannot be tied to the buyer through a
    non-nullable FK chain (shared/global data stays untouched).
    """
    if table_name == "buyers":
        return _tables()["buyers"].c.id == buyer_id
    if table_name in _seen:
        return None
    seen = _seen | {table_name}
    t = _tables()[table_name]
    # Any column that FKs to buyers scopes the row (buyer_id, and secondary
    # references such as acknowledged_by_buyer_id).
    buyer_refs = [
        c
        for c in t.columns
        for fk in c.foreign_keys
        if fk.column.table.name == "buyers"
    ]
    if "buyer_id" in t.c:
        return t.c.buyer_id == buyer_id
    if buyer_refs:
        return or_(*[c == buyer_id for c in buyer_refs])
    for c in t.columns:
        for fk in c.foreign_keys:
            parent = fk.column.table
            sub = _scope_predicate(parent.name, buyer_id, seen)
            if sub is not None:
                return c.in_(select(parent.c[fk.column.name]).where(sub))
    return None


async def _null_cycle_edges(db: AsyncSession, reachable: set[str], buyer_id: int) -> None:
    tables = _tables()
    for name in sorted(reachable):
        t = tables[name]
        predicate = _scope_predicate(name, buyer_id)
        if predicate is None:
            continue
        null_columns = []
        for c in t.columns:
            for fk in c.foreign_keys:
                if fk.column.table.name in reachable and c.nullable:
                    null_columns.append(c)
        if not null_columns:
            continue
        await db.execute(
            update(t)
            .where(predicate, *[c.isnot(None) for c in null_columns])
            .values({c.name: None for c in null_columns})
        )


async def delete_buyer_account_data(db: AsyncSession, buyer_id: int) -> dict[str, int]:
    """Hard-delete every row owned by ``buyer_id``; returns per-table counts."""
    reachable = _reachable_tables()
    await _null_cycle_edges(db, reachable, buyer_id)
    counts: dict[str, int] = {}
    for name in _delete_order(reachable):
        predicate = _scope_predicate(name, buyer_id)
        if predicate is None:
            continue
        result = await db.execute(delete(_tables()[name]).where(predicate))
        deleted = result.rowcount or 0
        if deleted:
            counts[name] = deleted
    buyer_table = _tables()["buyers"]
    result = await db.execute(delete(buyer_table).where(buyer_table.c.id == buyer_id))
    counts["buyers"] = result.rowcount or 0
    return counts


def _jsonable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    return value


_EXPORT_TABLES = (
    "buyers",
    "vehicle_requests",
    "conversations",
    "messages",
    "quotes",
    "artifacts",
    "closing_audits",
    "closing_drift_items",
    "purchases",
    "entitlement_usages",
    "autopilot_activation_requests",
    "autopilot_activation_payments",
    "autopilot_outreach_runs",
    "pilot_engagements",
    "pilot_reports",
    "approval_gates",
    "policy_decisions",
    "buyer_contact_methods",
    "buyer_communication_consents",
    "buyer_identity_verifications",
    "buyer_notification_preferences",
    "auth_identities",
    "zenguide_sessions",
    "zenguide_messages",
    "zenguide_recommendations",
    "zenguide_action_drafts",
    "audit_events",
)

_EXPORT_SKIP_COLUMNS = {
    "buyers": {"password_hash"},
    "artifacts": {"blob_bytes"},
    "auth_identities": {"access_token", "refresh_token", "id_token"},
}


async def export_buyer_account_data(db: AsyncSession, buyer_id: int) -> dict[str, Any]:
    """Assemble a JSON-safe export of the buyer's records (no blobs/tokens)."""
    tables = _tables()
    export: dict[str, Any] = {"buyer_id": buyer_id, "tables": {}}
    for name in _EXPORT_TABLES:
        t = tables.get(name)
        if t is None:
            continue
        predicate = _scope_predicate(name, buyer_id)
        if predicate is None:
            continue
        skip = _EXPORT_SKIP_COLUMNS.get(name, set())
        rows = (await db.execute(select(t).where(predicate))).mappings().all()
        export["tables"][name] = [
            {k: _jsonable(v) for k, v in row.items() if k not in skip}
            for row in rows
        ]
    return export
