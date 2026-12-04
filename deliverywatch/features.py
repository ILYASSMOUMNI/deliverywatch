"""Explicit approval-time inputs and separately observed outcomes."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

NUMERIC = ["approval_weekday", "days_to_promise", "item_count", "basket_value", "freight_value"]
CATEGORICAL = ["customer_state"]
FEATURES = NUMERIC + CATEGORICAL
SOURCE_FILES = {
    "orders": "olist_orders_dataset.csv",
    "items": "olist_order_items_dataset.csv",
    "customers": "olist_customers_dataset.csv",
}


@contextmanager
def source_readers(path):
    path = Path(path)
    if path.is_dir():
        yield lambda name: (path / name).open("rb")
        return
    with ZipFile(path) as archive:
        members = {}
        for name in SOURCE_FILES.values():
            matches = [member for member in archive.namelist() if Path(member).name == name]
            if len(matches) != 1:
                raise ValueError(f"Expected one {name} in the dataset ZIP")
            members[name] = matches[0]
        yield lambda name: archive.open(members[name])


def load_olist(path):
    """Hash consumed CSV bytes so ZIP and extracted inputs have the same fingerprint."""
    frames = {}
    digest = sha256()
    with source_readers(path) as open_source:
        for key, name in sorted(SOURCE_FILES.items()):
            with open_source(name) as file:
                payload = file.read()
            digest.update(name.encode() + b"\0" + sha256(payload).digest())
            frames[key] = pd.read_csv(BytesIO(payload))
    return assemble_orders(**frames), digest.hexdigest()


def assemble_orders(orders, items, customers):
    columns = [
        "order_id", "customer_id", "order_status", "order_approved_at",
        "order_estimated_delivery_date", "order_delivered_customer_date",
    ]
    orders = orders.loc[:, columns].copy()
    if orders.order_id.isna().any() or orders.order_id.duplicated().any():
        raise ValueError("Orders must have one non-null key per order")
    if items[["order_id", "order_item_id"]].isna().any().any() or items.duplicated(
        ["order_id", "order_item_id"]
    ).any():
        raise ValueError("Items must have one non-null key per order line")
    if customers.customer_id.isna().any() or customers.customer_id.duplicated().any():
        raise ValueError("Customers must have one non-null key per source customer")
    item_groups = items.groupby("order_id", sort=False)
    line_counts = item_groups.size().rename("item_count")
    charges = item_groups[["price", "freight_value"]]
    # An incomplete charge would otherwise appear as a smaller observed total.
    totals = charges.sum().where(charges.count().eq(line_counts, axis="index"))
    basket = totals.rename(columns={"price": "basket_value"}).join(line_counts).reset_index()
    frame = orders.merge(basket, on="order_id", how="left", validate="one_to_one")
    frame = frame.merge(
        customers[["customer_id", "customer_state"]], on="customer_id",
        how="left", validate="many_to_one",
    )
    frame["approved_at"] = pd.to_datetime(frame.order_approved_at, errors="coerce")
    frame["promised_at"] = pd.to_datetime(frame.order_estimated_delivery_date, errors="coerce")
    frame["delivered_at"] = pd.to_datetime(frame.order_delivered_customer_date, errors="coerce")
    frame["approval_weekday"] = frame.approved_at.dt.dayofweek
    frame["days_to_promise"] = (
        frame.promised_at.dt.normalize() - frame.approved_at.dt.normalize()
    ).dt.days
    eligible = frame.approved_at.notna() & frame.promised_at.notna() & frame.days_to_promise.ge(0)
    valid_delivery = frame.delivered_at.notna() & frame.delivered_at.ge(frame.approved_at)
    delivered = frame.order_status.eq("delivered")
    frame["eligibility"] = np.select(
        [frame.approved_at.isna(), frame.promised_at.isna(), frame.days_to_promise.lt(0)],
        ["missing_approval", "missing_promise", "promise_before_approval"],
        default="eligible",
    )
    frame["outcome"] = np.select(
        [frame.order_status.isin(["canceled", "cancelled", "unavailable"]),
         ~delivered, frame.delivered_at.isna(), ~valid_delivery],
        ["canceled_or_unavailable", "unresolved_status", "missing_delivery", "delivery_before_approval"],
        default="observed",
    )
    frame["late"] = (
        frame.delivered_at.dt.normalize() > frame.promised_at.dt.normalize()
    ).where(eligible & delivered & valid_delivery).astype("Int64")
    return frame[["order_id", "approved_at", "promised_at", "delivered_at",
                  "eligibility", "outcome", "late", *FEATURES]]


def feature_frame(rows):
    """Return a fresh frame with only the serving contract, in canonical order."""
    result = pd.DataFrame(rows).loc[:, FEATURES].copy()
    for column in NUMERIC:
        result[column] = pd.to_numeric(result[column], errors="raise")
    for column in CATEGORICAL:
        result[column] = result[column].astype(object).where(result[column].notna(), np.nan)
    return result


def labeled_at(frame, start, end, as_of):
    approved = frame.approved_at.ge(pd.Timestamp(start)) & frame.approved_at.lt(pd.Timestamp(end))
    eligible = frame.loc[approved & frame.eligibility.eq("eligible")].copy()
    observed = eligible.late.notna() & eligible.delivered_at.lt(pd.Timestamp(as_of))
    counts = eligible.outcome.where(
        eligible.outcome.ne("observed") | observed, "delivered_after_cutoff"
    ).value_counts().to_dict()
    return eligible.loc[observed].copy(), counts
