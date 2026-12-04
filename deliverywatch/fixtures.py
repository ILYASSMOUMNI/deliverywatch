"""Fictional retailer sandbox. Fixtures never supply a risk probability."""
import os
from datetime import datetime, timedelta

from sqlalchemy import select

from deliverywatch.auth import hash_password
from deliverywatch.db import Account, Order

DEMO_CUSTOMER = "demo-customer"
DEMO_STAFF = "demo-staff"
DEMO_OTHER = "demo-other"
FIXTURE_DAY = datetime(2026, 7, 10, 9)


def seed_demo(db):
    accounts = [
        (DEMO_STAFF, "staff@deliverywatch.test", "staff", "DEMO_STAFF_PASSWORD", "staff-demo-2026"),
        (DEMO_CUSTOMER, "maya@deliverywatch.test", "customer", "DEMO_CUSTOMER_PASSWORD", "customer-demo-2026"),
        (DEMO_OTHER, "noah@deliverywatch.test", "customer", "DEMO_CUSTOMER_PASSWORD", "customer-demo-2026"),
    ]
    for account_id, email, role, setting, password in accounts:
        if db.get(Account, account_id) is None:
            db.add(Account(id=account_id, email=email, role=role,
                           password_hash=hash_password(os.getenv(setting, password))))
    db.flush()
    if db.scalar(select(Order.id).where(Order.source == "fixture").limit(1)):
        return
    for index in range(36):
        approved = FIXTURE_DAY + timedelta(minutes=index * 7)
        remaining = 2 + index % 11
        promised = approved.replace(hour=0, minute=0) + timedelta(days=remaining)
        late = int(index % 5 == 0)
        db.add(Order(
            id=f"FIX-{1200 + index}", customer_id=DEMO_OTHER if index == 1 else DEMO_CUSTOMER,
            source="fixture", approved_at=approved, promised_at=promised,
            delivered_at=promised + timedelta(days=late), label_observed_at=promised + timedelta(days=late),
            late=late, feature_snapshot={
                "approval_weekday": approved.weekday(), "days_to_promise": remaining,
                "item_count": 1 + index % 4, "basket_value": 48 + index * 7,
                "freight_value": 12 + index % 17, "customer_state": ["SP", "RJ", "MG"][index % 3],
            },
        ))
