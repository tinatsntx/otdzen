"""Record or revoke a PilotLaunchReview row that gates the Texas pilot checkout.

Dry-runs by default; pass --apply to write. The recorded review is always bound
to the current pilot contract digest so a contract change automatically
requires a fresh review.
"""
import argparse
import asyncio
import json

from sqlalchemy import select

from packages.core.time import utc_now
from packages.db.database import AsyncSessionLocal
from packages.db.models import Artifact, PilotLaunchReview
from services.api.audit import record_audit_event
from services.pilot.contract import contract, digest
from services.pilot.lifecycle import launch_blockers

LAUNCH_REVIEW_KINDS = {"qualified_texas_legal", "operational_acceptance"}


async def main(args):
    current_sha = digest(contract())
    async with AsyncSessionLocal() as db:
        if args.revoke_id is not None:
            row = await db.get(PilotLaunchReview, args.revoke_id)
            if row is None:
                raise RuntimeError(f"Launch review {args.revoke_id} not found")
            result = {"review_id": row.id, "already_revoked": row.revoked_at is not None}
            if args.apply and row.revoked_at is None:
                row.revoked_at = utc_now()
                await record_audit_event(
                    db, actor_type="operator", actor_id=args.reviewer,
                    event_type="pilot.launch_review_revoked",
                    entity_type="pilot_launch_review", entity_id=str(row.id),
                    payload={"kind": row.kind, "contract_sha256": row.contract_sha256,
                             "external_provider_called": False},
                )
                await db.commit()
            print(json.dumps({"applied": args.apply, "revoked": result,
                              "launch_blockers": await launch_blockers(db)}))
            return

        if args.kind not in LAUNCH_REVIEW_KINDS:
            raise RuntimeError(f"--kind must be one of {sorted(LAUNCH_REVIEW_KINDS)}")
        if args.determination not in {"approved", "rejected"}:
            raise RuntimeError("--determination must be approved or rejected")
        artifact = await db.get(Artifact, args.evidence_artifact_id)
        if artifact is None:
            raise RuntimeError(f"Evidence artifact {args.evidence_artifact_id} not found")

        existing = (await db.execute(select(PilotLaunchReview).where(
            PilotLaunchReview.kind == args.kind,
            PilotLaunchReview.contract_sha256 == current_sha,
            PilotLaunchReview.determination == args.determination,
            PilotLaunchReview.reviewer == args.reviewer,
            PilotLaunchReview.evidence_artifact_id == args.evidence_artifact_id,
            PilotLaunchReview.revoked_at.is_(None),
        ))).scalar_one_or_none()

        payload = {
            "applied": args.apply,
            "replayed": existing is not None,
            "review_id": existing.id if existing else None,
            "kind": args.kind,
            "determination": args.determination,
            "contract_sha256": current_sha,
            "launch_blockers": await launch_blockers(db),
        }
        if args.apply and existing is None:
            row = PilotLaunchReview(
                kind=args.kind,
                contract_sha256=current_sha,
                determination=args.determination,
                reviewer=args.reviewer,
                evidence_artifact_id=args.evidence_artifact_id,
                reviewed_at=utc_now(),
            )
            db.add(row)
            await db.flush()
            await record_audit_event(
                db, actor_type="operator", actor_id=args.reviewer,
                event_type="pilot.launch_review_recorded",
                entity_type="pilot_launch_review", entity_id=str(row.id),
                payload={"kind": row.kind, "determination": row.determination,
                         "reviewer": row.reviewer,
                         "evidence_artifact_id": row.evidence_artifact_id,
                         "contract_sha256": current_sha,
                         "external_provider_called": False},
            )
            await db.commit()
            payload["review_id"] = row.id
            payload["launch_blockers"] = await launch_blockers(db)
        print(json.dumps(payload))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=sorted(LAUNCH_REVIEW_KINDS))
    parser.add_argument("--determination", default="approved", choices=["approved", "rejected"])
    parser.add_argument("--reviewer", required=True, help="Name/credential of the reviewer")
    parser.add_argument("--evidence-artifact-id", help="Artifact id holding the review evidence")
    parser.add_argument("--revoke-id", type=int, help="Revoke an existing review instead of recording one")
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args()))
