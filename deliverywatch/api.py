"""Staff and customer projections over one authenticated order service."""
import hmac
import logging
import os
from collections import deque
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from threading import Lock
from time import perf_counter
from typing import Annotated, Literal

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import exists, or_, select, text

from deliverywatch.auth import check_password, hash_password, token_for, token_subject
from deliverywatch.db import Account, Activity, Base, Order, Score, session_factory, utc_now
from deliverywatch.evaluation import rank_day
from deliverywatch.fixtures import (
    DEFAULT_DEMO_CUSTOMER_PASSWORD, DEFAULT_DEMO_STAFF_PASSWORD, DEMO_CUSTOMER,
    DEMO_TEST_STAFF, seed_demo,
)
from deliverywatch.registry import Registry
from deliverywatch.scoring import Inputs, explain_score, predict_version

log = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)
    portal: Literal["staff", "customer"] = "staff"


class Note(BaseModel):
    message: str = Field(min_length=1, max_length=1000)

    @field_validator("message")
    @classmethod
    def clean_message(cls, value):
        if not value.strip():
            raise ValueError("Enter an update or review note")
        return value.strip()


class Probe(BaseModel):
    version: str = Field(pattern=r"^[0-9]+$")
    inputs: list[Inputs] = Field(min_length=1, max_length=25)


def activity_row(activity, internal=False):
    row = {"kind": activity.kind, "message": activity.message, "created_at": activity.created_at}
    if internal:
        row["model_version"] = activity.model_version
    return row


def customer_order(order, db, include_timeline=False):
    data = {
        "order_id": order.id, "promised_at": order.promised_at,
        "status": "Receipt confirmed" if order.receipt_at else (
            "Delivered" if order.delivered_at else "In progress"
        ),
        "source": order.source, "can_confirm": order.delivered_at is not None and not order.receipt_at,
    }
    if include_timeline:
        events = [{"kind": "approved", "message": "Order approved", "created_at": order.approved_at}]
        if order.delivered_at:
            events.append({"kind": "delivered", "message": "Delivery recorded",
                           "created_at": order.delivered_at})
        activities = db.scalars(select(Activity).where(
            Activity.order_id == order.id, Activity.kind.in_(["update", "receipt"]),
        ).order_by(Activity.created_at, Activity.id))
        events.extend(activity_row(activity) for activity in activities)
        data["timeline"] = sorted(events, key=lambda row: row["created_at"])
    return data


def latest_scores(db, orders, context):
    if not orders:
        return {}
    records = db.scalars(select(Score).where(
        Score.order_id.in_([order.id for order in orders]), Score.context == context,
    ).order_by(Score.scored_at, Score.id))
    return {record.order_id: record for record in records}


def live_scores(db, registry, orders):
    if not orders:
        return {}
    # Hold the order lock through the score insert to make repeated concurrent requests idempotent.
    db.scalars(select(Order).where(Order.id.in_([item.id for item in orders]))
               .order_by(Order.id).with_for_update()).all()
    try:
        version = registry.champion()
        if version is None:
            return {}
        existing = latest_scores(db, orders, "serving")
        ready = {key: value for key, value in existing.items() if value.version == version}
        fresh = [order for order in orders if order.id not in ready]
        if not fresh:
            return ready
        # A rollback can reuse the previously recorded approval snapshot and score.
        prior = db.scalars(select(Score).where(
            Score.order_id.in_([order.id for order in fresh]), Score.version == version,
            Score.context == "serving",
        ))
        ready.update({record.order_id: record for record in prior})
        fresh = [order for order in fresh if order.id not in ready]
        scores = predict_version(registry, version, [order.feature_snapshot for order in fresh]) if fresh else []
        for order, value in zip(fresh, scores):
            record = Score(order_id=order.id, version=version, scored_at=utc_now(),
                           probability=value, feature_snapshot=order.feature_snapshot, context="serving")
            db.add(record)
            ready[order.id] = record
        db.commit()
        return ready
    except Exception:
        db.rollback()
        log.exception("Champion scoring unavailable")
        return {}


def order_scores(db, registry, orders, source):
    if source == "fixture":
        return live_scores(db, registry, orders)
    return latest_scores(db, orders, "heldout" if source == "olist" else "operations")


def staff_row(order, score, reveal=False):
    return {
        "order_id": order.id, "approved_at": order.approved_at, "promised_at": order.promised_at,
        "days_to_promise": order.feature_snapshot["days_to_promise"], "source": order.source,
        "score": score.probability if score else None, "model_version": score.version if score else None,
        "scored_at": score.scored_at if score else None,
        "late": order.late if reveal else None,
    }


def create_app(sessions=None, registry=None, secret=None, seed=None):
    sessions = sessions or session_factory()
    registry = registry or Registry()
    secret = secret or os.getenv("JWT_SECRET", "deliverywatch-local-development-change-me")
    seed = os.getenv("ENABLE_DEMO_ACCOUNTS", "true").lower() == "true" if seed is None else seed
    allow_test_login = seed and os.getenv(
        "DEMO_STAFF_PASSWORD", DEFAULT_DEMO_STAFF_PASSWORD
    ) == DEFAULT_DEMO_STAFF_PASSWORD
    allow_customer_test_login = seed and os.getenv(
        "DEMO_CUSTOMER_PASSWORD", DEFAULT_DEMO_CUSTOMER_PASSWORD
    ) == DEFAULT_DEMO_CUSTOMER_PASSWORD
    customer_test_password_hash = hash_password("test") if allow_customer_test_login else None
    probes = deque(maxlen=500)
    probe_lock = Lock()

    @asynccontextmanager
    async def lifespan(app):
        Base.metadata.create_all(sessions.kw["bind"])
        if seed:
            with sessions.begin() as db:
                seed_demo(db, include_test_staff=allow_test_login)
        yield

    api = FastAPI(title="DeliveryWatch", lifespan=lifespan)

    def db_session():
        with sessions() as db:
            yield db

    def account(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        db=Depends(db_session),
    ):
        if credentials is None:
            raise HTTPException(401, "Please sign in")
        try:
            user = db.get(Account, token_subject(credentials.credentials, secret))
        except jwt.InvalidTokenError:
            user = None
        if user is None:
            raise HTTPException(401, "Session expired or invalid")
        return user

    def staff(user=Depends(account)):
        if user.role != "staff":
            raise HTTPException(403, "Staff access required")
        return user

    def customer(user=Depends(account)):
        if user.role != "customer":
            raise HTTPException(403, "Customer access required")
        return user

    def owned_order(db, order_id, user, lock=False):
        query = select(Order).where(Order.id == order_id, Order.customer_id == user.id)
        order = db.scalar(query.with_for_update() if lock else query)
        if order is None:
            raise HTTPException(404, "Order not found")
        return order

    @api.middleware("http")
    async def metrics(request: Request, call_next):
        started = perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            if request.url.path.startswith("/api/") and request.url.path != "/api/ready":
                with probe_lock:
                    probes.append((perf_counter(), status, (perf_counter() - started) * 1000))

    @api.get("/api/ready")
    def ready(db=Depends(db_session)):
        db.execute(text("SELECT 1"))
        try:
            version = registry.champion()
            if version:
                registry.load(version)
            state = "scoring" if version else "unscored"
        except Exception:
            version, state = None, "registry unavailable"
        return {"ready": True, "model_state": state, "model_version": version}

    @api.get("/internal/telemetry")
    def telemetry():
        with probe_lock:
            window = [(status, latency) for timestamp, status, latency in probes
                      if timestamp >= perf_counter() - 300]
        latencies = sorted(latency for _, latency in window)
        return {
            "requests": len(window), "errors": sum(status >= 500 for status, _ in window),
            "p95_ms": round(latencies[max(0, (95 * len(latencies) + 99) // 100 - 1)], 1)
            if latencies else 0,
        }

    @api.post("/internal/model-probe")
    def candidate_probe(body: Probe, x_service_token: str = Header(default="")):
        if not hmac.compare_digest(x_service_token, secret):
            raise HTTPException(403, "Service access required")
        try:
            scores = predict_version(registry, body.version, [item.model_dump() for item in body.inputs])
        except Exception as error:
            log.exception("Version probe failed")
            raise HTTPException(503, "Version could not be scored") from error
        return {"version": body.version, "scores": scores}

    @api.post("/api/login")
    def login(body: Login, db=Depends(db_session)):
        identifier = body.email.strip().lower()
        if identifier == "test" and body.portal == "customer":
            user = db.get(Account, DEMO_CUSTOMER) if allow_customer_test_login else None
            password_hash = customer_test_password_hash
        else:
            if identifier == "test" and allow_test_login:
                user = db.get(Account, DEMO_TEST_STAFF)
            else:
                user = db.scalar(select(Account).where(Account.email == identifier))
            if user is not None and user.id == DEMO_TEST_STAFF and not allow_test_login:
                user = None
            password_hash = user.password_hash if user is not None else None
        if user is None or password_hash is None or not check_password(body.password, password_hash):
            raise HTTPException(401, "Login or password is incorrect")
        return {"token": token_for(user.id, secret), "role": user.role, "email": user.email}

    @api.get("/api/staff/days")
    def days(_: Account = Depends(staff), db=Depends(db_session)):
        records = db.execute(select(Order.source, Order.approved_at).distinct()).all()
        sources = {}
        for source, approved_at in records:
            sources.setdefault(source, set()).add(approved_at.date().isoformat())
        return {source: sorted(values) for source, values in sources.items()}

    @api.get("/api/staff/queue")
    def queue(day: date, source: str = "fixture", budget: int = Query(20, ge=1, le=100),
              reveal: bool = False, _: Account = Depends(staff), db=Depends(db_session)):
        if source not in {"fixture", "olist", "operations"}:
            raise HTTPException(422, "Unknown order source")
        start = datetime.combine(day, time.min)
        orders = db.scalars(select(Order).where(
            Order.source == source, Order.approved_at >= start,
            Order.approved_at < start + timedelta(days=1),
        )).all()
        scores = order_scores(db, registry, orders, source)
        rows = [staff_row(order, scores.get(order.id), reveal) for order in orders]
        result = {}
        # A partial model queue would compare different eligible cohorts.
        complete = bool(rows) and len(scores) == len(rows)
        for name in ("ml", "rule"):
            ranked = rank_day(rows, name, budget) if name == "rule" or complete else []
            known = [row for row in ranked if row["late"] is not None]
            complete_labels = bool(ranked) and len(known) == len(ranked)
            lead = [row["days_to_promise"] for row in known if row["late"]]
            result[name] = {
                "orders": ranked,
                "late_caught": len(lead) if complete_labels else None,
                "precision": len(lead) / len(ranked) if complete_labels else None,
                "mean_lead_days": sum(lead) / len(lead) if complete_labels and lead else None,
            }
        return {"day": day, "source": source, "budget": budget, "eligible": len(rows),
                "model_available": complete, **result}

    @api.get("/api/staff/orders")
    def search(q: str = Query("", max_length=80), _: Account = Depends(staff), db=Depends(db_session)):
        orders = db.scalars(select(Order).where(Order.id.icontains(q, autoescape=True))
                            .order_by(Order.approved_at.desc(), Order.id).limit(40)).all()
        scores = {}
        for source in {order.source for order in orders}:
            scores.update(order_scores(db, registry, [order for order in orders if order.source == source], source))
        return [staff_row(order, scores.get(order.id)) for order in orders]

    @api.get("/api/staff/orders/{order_id}")
    def staff_order(order_id: str, _: Account = Depends(staff), db=Depends(db_session)):
        order = db.get(Order, order_id)
        if order is None:
            raise HTTPException(404, "Order not found")
        score = order_scores(db, registry, [order], order.source).get(order.id)
        explanation = []
        if score:
            try:
                explanation = explain_score(registry, score.version, score.feature_snapshot, score.probability)
            except Exception:
                log.exception("Explanation unavailable for recorded model")
        activities = db.scalars(select(Activity).where(Activity.order_id == order_id)
                               .order_by(Activity.created_at, Activity.id)).all()
        return {**staff_row(order, score), "explanation": explanation,
                "activity": [activity_row(item, internal=True) for item in activities]}

    @api.post("/api/staff/orders/{order_id}/{kind}", status_code=201)
    def staff_action(order_id: str, kind: str, body: Note,
                     user: Account = Depends(staff), db=Depends(db_session)):
        if kind not in {"review", "update"}:
            raise HTTPException(404, "Action not found")
        order = db.get(Order, order_id)
        if order is None:
            raise HTTPException(404, "Order not found")
        if kind == "update" and order.customer_id is None:
            raise HTTPException(409, "This replay order has no demo customer assignment")
        score = order_scores(db, registry, [order], order.source).get(order.id)
        item = Activity(order_id=order.id, author_id=user.id, kind=kind, message=body.message,
                        created_at=utc_now(), model_version=score.version if score else None)
        db.add(item)
        db.commit()
        return activity_row(item, internal=True)

    @api.get("/api/customer/orders")
    def own_orders(q: str = Query("", max_length=80), user: Account = Depends(customer),
                   db=Depends(db_session)):
        has_update = exists(select(Activity.id).where(
            Activity.order_id == Order.id, Activity.kind == "update",
        ))
        orders = db.scalars(select(Order).where(
            Order.customer_id == user.id, Order.id.icontains(q, autoescape=True),
            or_(Order.source != "operations", has_update),
        ).order_by(has_update.desc(), Order.approved_at.desc(), Order.id).limit(100))
        return [customer_order(order, db) for order in orders]

    @api.get("/api/customer/orders/{order_id}")
    def own_order(order_id: str, user: Account = Depends(customer), db=Depends(db_session)):
        return customer_order(owned_order(db, order_id, user), db, include_timeline=True)

    @api.post("/api/customer/orders/{order_id}/receipt")
    def receipt(order_id: str, user: Account = Depends(customer), db=Depends(db_session)):
        order = owned_order(db, order_id, user, lock=True)
        if not order.delivered_at:
            raise HTTPException(409, "Delivery has not been recorded")
        if not order.receipt_at:
            order.receipt_at = utc_now()
            db.add(Activity(order_id=order.id, author_id=user.id, kind="receipt",
                            message="Customer confirmed receipt", created_at=order.receipt_at))
            db.commit()
        return customer_order(order, db, include_timeline=True)

    return api


app = create_app()
