"""Import evidence, replay later approvals, or roll back a champion."""
import argparse
import io
from datetime import datetime, time

import pandas as pd
from sqlalchemy import select

from deliverywatch.artifacts import clean_record, read_bundle
from deliverywatch.db import Account, Base, Order, Score, session_factory, utc_now
from deliverywatch.features import load_olist
from deliverywatch.fixtures import DEMO_CUSTOMER
from deliverywatch.operations import change_champion, registry_lock
from deliverywatch.registry import Registry
from deliverywatch.scoring import predict_version
from deliverywatch.training import read_splits


def save_orders(db, frame, *, source, version, context, observed_as_of=None):
    owner = DEMO_CUSTOMER if db.get(Account, DEMO_CUSTOMER) else None
    ids = frame.order_id.to_list()
    prev_orders = set(db.scalars(select(Order.id).where(Order.source == source)))
    prev_scores = set(db.scalars(select(Score.order_id).where(
        Score.order_id.in_(ids), Score.version == version,
    )))
    now = utc_now()
    pending_scores = []
    for row in frame.to_dict("records"):
        approved = pd.Timestamp(row["approved_at"]).to_pydatetime()
        promised = pd.Timestamp(row["promised_at"]).to_pydatetime()
        delivered = row.get("delivered_at")
        delivered = pd.Timestamp(delivered).to_pydatetime() if not pd.isna(delivered) else None
        late = int(row["late"]) if not pd.isna(row["late"]) else None
        observed = (delivered or observed_as_of) if late is not None else None
        record = clean_record(row)
        if row["order_id"] not in prev_orders:
            db.add(Order(
                id=row["order_id"], customer_id=owner, source=source, approved_at=approved,
                promised_at=promised, delivered_at=delivered if observed else None,
                label_observed_at=observed, late=late, feature_snapshot=record,
            ))
        if row["order_id"] not in prev_scores and not pd.isna(row.get("score")):
            pending_scores.append(Score(
                order_id=row["order_id"], version=version, scored_at=now,
                probability=float(row["score"]), feature_snapshot=record, context=context,
            ))
    db.flush()
    db.add_all(pending_scores)


def import_bundle(registry, sessions, path, *, trusted, activate):
    bundle = read_bundle(path, trusted=trusted)
    manifest = bundle["manifest"]
    with registry_lock(sessions):
        incumbent = registry.champion()
        if activate and incumbent is not None:
            raise ValueError("A champion already exists. Use the promotion flow or explicit rollback.")
        version = registry.register(
            bundle["model"], manifest, bundle["metrics"], bundle["reference"], "offline-evidence",
        )
        if bundle["replay"]:
            frame = pd.read_csv(io.BytesIO(bundle["replay"]))
            as_of = datetime.combine(datetime.fromisoformat(manifest["split_dates"]["test_as_of"]).date(), time.min)
            with sessions.begin() as db:
                save_orders(db, frame, source="olist", version=version, context="heldout", observed_as_of=as_of)
        print(f"Registered model version {version}.")
        if activate:
            result = change_champion(registry, version, incumbent, manifest["example"])
            print(result)
            if not result.startswith("champion set"):
                raise RuntimeError(result)


def replay_operations(sessions, registry, dataset, through=None):
    split = read_splits()
    with registry_lock(sessions):
        version = registry.champion()
        if version is None:
            raise ValueError("An Olist champion is required to score the operations simulation")
        manifest = registry.read_artifact(version, "manifest.json")
        frame, fingerprint = load_olist(dataset)
        if fingerprint != manifest["dataset_fingerprint"]:
            raise ValueError("Dataset fingerprint differs from the champion training snapshot")
        later = frame.loc[
            frame.approved_at.ge(pd.Timestamp(split["test_end"]))
            & frame.approved_at.lt(pd.Timestamp(through or split["operations_end"]))
            & frame.approved_at.lt(pd.Timestamp(split["operations_end"]))
            & frame.eligibility.eq("eligible")
        ].sort_values(["approved_at", "order_id"]).copy()
        if later.empty:
            raise ValueError("No orders are eligible for this replay window")
        later["order_id"] = [f"OPS-{index:06d}" for index in range(1, len(later) + 1)]
        with sessions.begin() as db:
            already = set(db.scalars(select(Score.order_id).where(Score.context == "operations")))
            later = later.loc[~later.order_id.isin(already)].copy()
            if later.empty:
                print("The selected operations approvals already have immutable score snapshots.")
                return
            if later.approved_at.min() < pd.Timestamp(manifest.get("fit_cutoff", split["test_start"])):
                raise ValueError("The current champion was fitted after some approvals in this batch")
            later["score"] = predict_version(registry, version, [clean_record(row) for _, row in later.iterrows()])
            save_orders(db, later, source="operations", version=version, context="operations")
    print(f"Recorded {len(later)} later approval snapshots from registered version {version}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import-model")
    importer.add_argument("bundle")
    importer.add_argument("--trusted", action="store_true")
    importer.add_argument("--activate", action="store_true")
    later = commands.add_parser("replay-later")
    later.add_argument("dataset")
    later.add_argument("--through", help="Exclusive approval-date limit, YYYY-MM-DD")
    rollback = commands.add_parser("rollback")
    rollback.add_argument("version")
    args = parser.parse_args()
    sessions, registry = session_factory(), Registry()
    Base.metadata.create_all(sessions.kw["bind"])
    if args.command == "import-model":
        import_bundle(registry, sessions, args.bundle, trusted=args.trusted, activate=args.activate)
    elif args.command == "replay-later":
        replay_operations(sessions, registry, args.dataset, args.through)
    else:
        with registry_lock(sessions):
            manifest = registry.read_artifact(args.version, "manifest.json")
            decision = change_champion(registry, args.version, registry.champion(), manifest["example"])
            print(decision)
            if not decision.startswith("champion set"):
                raise RuntimeError(decision)


if __name__ == "__main__":
    main()
