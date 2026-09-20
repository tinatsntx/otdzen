"""Buyer account export and deletion.

Deletion is a generic cascade driven by ``Base.metadata`` foreign keys so new
buyer-scoped tables are covered automatically:

1. Tables reachable from ``buyers`` via FK are ordered leaf-first. Cycles in
   the graph (e.g. ``messages`` ↔ ``autopilot_dealer_targets``) are broken by
   NULL-ing nullable intra-set FK columns on in-scope rows before deleting.
2. Explicit buyer ownership takes precedence, with parent FK scope covering
   legacy rows whose buyer_id is NULL. Owned primary keys are captured before
   nullable links are cleared, then reused for deletion.
3. Shared/global tables (``dealers``, ``operator_users``,
   ``authenticated_webhook_receipts``, …) are never touched.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.schema import Table

from packages.db.database import Base


class AccountDeletionBlocked(ValueError):
    """Records needing a reviewed retention/erasure process cannot be cascaded."""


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
                    children.setdefault(parent, set()).add(t.name)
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

    Returns ``None`` when the table cannot be tied to the buyer through an
    ownership FK chain (shared/global data stays untouched).
    """
    if table_name == "buyers":
        return _tables()["buyers"].c.id == buyer_id
    if table_name in _seen:
        return None
    seen = _seen | {table_name}
    t = _tables()[table_name]
    # Explicit ownership wins over an incidental link to another buyer.
    buyer_refs = [
        c
        for c in t.columns
        for fk in c.foreign_keys
        if fk.column.table.name == "buyers"
    ]
    if "buyer_id" in t.c and not t.c.buyer_id.nullable:
        return t.c.buyer_id == buyer_id
    # Prefer the ownership path over incidental references such as a buyer who
    # acknowledged a drift item. Historical messages/artifacts may have no
    # buyer_id yet still belong to a buyer's conversation or request.
    parent_scopes = []
    for c in t.columns:
        for fk in c.foreign_keys:
            parent = fk.column.table
            if parent.name == "buyers":
                continue
            sub = _scope_predicate(parent.name, buyer_id, seen)
            if sub is not None:
                # Hoist each ownership step into a CTE instead of nesting the
                # full FK graph inside IN expressions. Older SQLite parsers
                # overflow on deep paths through messages/quotes/approvals.
                parent_rows = select(parent.c[fk.column.name]).where(sub).cte()
                parent_scopes.append(c.in_(select(parent_rows.c[fk.column.name])))
    inherited = or_(*parent_scopes) if parent_scopes else None
    if "buyer_id" in t.c:
        direct = t.c.buyer_id == buyer_id
        return or_(direct, and_(t.c.buyer_id.is_(None), inherited)) if inherited is not None else direct
    if inherited is not None:
        return inherited
    return or_(*[c == buyer_id for c in buyer_refs]) if buyer_refs else None


async def _null_cycle_edges(db: AsyncSession, reachable: set[str], owned: dict[str, list]) -> None:
    tables = _tables()
    for name in sorted(reachable):
        t = tables[name]
        if not owned.get(name):
            continue
        null_columns = []
        for c in t.columns:
            for fk in c.foreign_keys:
                if fk.column.table.name in reachable and c.nullable:
                    null_columns.append(c)
        if not null_columns:
            continue
        pk = next(iter(t.primary_key))
        for offset in range(0, len(owned[name]), 200):
            await db.execute(update(t).where(pk.in_(owned[name][offset:offset + 200]))
                .values({c.name: None for c in null_columns}))


async def delete_buyer_account_data(db: AsyncSession, buyer_id: int) -> dict[str, int]:
    """Delete owned rows unless retention review is needed; return table counts."""
    reachable = _reachable_tables()
    tables = _tables()
    await db.execute(select(tables["buyers"].c.id).where(tables["buyers"].c.id == buyer_id).with_for_update())
    # Capture ownership before nulling any edges. Re-evaluating FK subqueries
    # afterward can lose the only link to a child and leave personal data behind.
    owned = {}
    for name in sorted(reachable):
        predicate = _scope_predicate(name, buyer_id)
        if predicate is not None:
            pk = next(iter(tables[name].primary_key))
            owned[name] = list((await db.execute(select(pk).where(predicate).with_for_update())).scalars())
    # The billing contract requires immutable transaction evidence. Fixing FK
    # order must not silently turn an account deletion into ledger erasure,
    # including pending refunds on an already-cancelled engagement.
    if any(owned.get(name) for name in ("purchases", "autopilot_activation_payments", "pilot_launch_reviews")):
        raise AccountDeletionBlocked(
            "This account has payment or service review records that must be retained. "
            "Contact support to request account deletion through the reviewed retention process."
        )
    await _null_cycle_edges(db, reachable, owned)
    counts: dict[str, int] = {}
    for name in _delete_order(reachable):
        if not owned.get(name):
            continue
        pk = next(iter(tables[name].primary_key))
        deleted = 0
        for offset in range(0, len(owned[name]), 200):
            result = await db.execute(delete(tables[name]).where(pk.in_(owned[name][offset:offset + 200])))
            deleted += result.rowcount or 0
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
    "user_reports",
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
    "user_reports": {"screenshot_bytes"},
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
