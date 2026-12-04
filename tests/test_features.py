from copy import deepcopy

import pandas as pd
import pytest

from deliverywatch.evaluation import replay
from deliverywatch.features import FEATURES, assemble_orders, feature_frame, labeled_at


def samples():
    orders = pd.DataFrame([
        {"order_id": "a", "customer_id": "c", "order_status": "delivered",
         "order_approved_at": "2018-01-01 10:00:00", "order_estimated_delivery_date": "2018-01-03",
         "order_delivered_customer_date": "2018-01-03 23:59:59", "order_delivered_carrier_date": "secret"},
        {"order_id": "b", "customer_id": "c", "order_status": "canceled",
         "order_approved_at": "2018-01-01 11:00:00", "order_estimated_delivery_date": "2018-01-04",
         "order_delivered_customer_date": None, "order_delivered_carrier_date": "secret"},
    ])
    items = pd.DataFrame([
        {"order_id": "a", "order_item_id": 1, "price": 10, "freight_value": 2},
        {"order_id": "a", "order_item_id": 2, "price": 20, "freight_value": 3},
    ])
    customers = pd.DataFrame([{"customer_id": "c", "customer_state": "SP"}])
    return orders, items, customers


def test_features_ignore_later_status_delivery_shipping_and_reviews():
    orders, items, customers = samples()
    before = assemble_orders(orders, items, customers)
    changed = deepcopy(orders)
    changed["order_status"] = "delivered"
    changed["order_delivered_customer_date"] = "2018-01-08"
    changed["order_delivered_carrier_date"] = "changed"
    changed["review_score"] = 1
    after = assemble_orders(changed, items, customers)
    pd.testing.assert_frame_equal(feature_frame(before), feature_frame(after))
    assert list(feature_frame(before)) == FEATURES
    assert list(before.late.astype(object)) == [0, pd.NA]
    assert list(after.late) == [1, 1]


def test_aggregate_one_to_many_and_reject_duplicate_keys():
    orders, items, customers = samples()
    frame = assemble_orders(orders, items, customers)
    assert len(frame) == len(orders)
    row = frame.iloc[0]
    assert (row.item_count, row.basket_value, row.freight_value) == (2, 30, 5)
    incomplete = items.copy()
    incomplete.loc[1, "freight_value"] = None
    assert pd.isna(assemble_orders(orders, incomplete, customers).iloc[0].freight_value)
    for index, table in enumerate((orders, items, customers)):
        duplicated = [orders, items, customers]
        duplicated[index] = pd.concat([table, table.iloc[[0]]])
        with pytest.raises(ValueError):
            assemble_orders(*duplicated)


def test_outcomes_arriving_after_cutoff_are_excluded():
    frame = assemble_orders(*samples())
    labeled, counts = labeled_at(frame, "2018-01-01", "2018-01-02", "2018-01-03")
    assert labeled.empty
    assert counts == {"delivered_after_cutoff": 1, "canceled_or_unavailable": 1}
    labeled, _ = labeled_at(frame, "2018-01-01", "2018-01-02", "2018-01-04")
    assert list(labeled.late) == [0]


def test_daily_budget_has_identical_tie_breaker_for_each_method():
    approvals = pd.to_datetime(["2018-06-01 10:00"] * 3 + ["2018-06-02 10:00"])
    frame = pd.DataFrame({
        "order_id": ["b", "a", "c", "d"], "approved_at": approvals,
        "promised_at": approvals + pd.Timedelta(days=2), "days_to_promise": [2, 2, 2, 2],
        "late": [0, 1, 0, 1],
    })
    result = replay(frame, [.2, .2, .2, .2], budget=1)
    assert result["ml"] == result["rule"]
    assert result["ml"] == {"reviews": 2, "late_caught": 2, "precision": 1,
                            "lead_days_mean": 2, "lead_days_median": 2}
