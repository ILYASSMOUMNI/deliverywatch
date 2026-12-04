"""Shared persistence for orders, actions, and immutable scoring events."""
import os
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Text, UniqueConstraint, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(20))


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id"), index=True)
    source: Mapped[str] = mapped_column(String(24), index=True)
    approved_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    promised_at: Mapped[datetime] = mapped_column(DateTime)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime)
    label_observed_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    late: Mapped[int | None]
    feature_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    receipt_at: Mapped[datetime | None] = mapped_column(DateTime)


class Score(Base):
    __tablename__ = "scores"
    __table_args__ = (UniqueConstraint("order_id", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    version: Mapped[str] = mapped_column(String(40))
    scored_at: Mapped[datetime] = mapped_column(DateTime)
    probability: Mapped[float] = mapped_column(Float)
    feature_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    context: Mapped[str] = mapped_column(String(24))


class Activity(Base):
    __tablename__ = "activities"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    author_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"))
    kind: Mapped[str] = mapped_column(String(24))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    model_version: Mapped[str | None] = mapped_column(String(40))


def session_factory(url=None):
    url = url or os.getenv("DATABASE_URL", "sqlite:///deliverywatch.db")
    options = {"pool_pre_ping": True}
    if url in {"sqlite://", "sqlite:///:memory:"}:
        options.update(poolclass=StaticPool, connect_args={"check_same_thread": False})
    engine = create_engine(url, **options)
    return sessionmaker(engine, expire_on_commit=False)


def utc_now():
    from datetime import UTC

    return datetime.now(UTC).replace(tzinfo=None)
