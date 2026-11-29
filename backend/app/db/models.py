"""
SQLAlchemy ORM models — the normalized database schema.

Table overview:
    accounts              password-authenticated learners + instructors
    game_sessions         one live/finished game (the former in-memory SESSIONS)
    round_results         one row per order placed (former rounds.jsonl)
    negotiations          one completed negotiation (former chat_logs.jsonl)
    negotiation_messages  one chat line within a negotiation
    economic_config       singleton: current global economic params + default demand
    negotiation_config    singleton: current global negotiation config
    config_audit          who changed global config, when, old -> new
    event_logs            durable student-action trace
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Accounts (learner identity + instructors)
# ---------------------------------------------------------------------------
class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="student")

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    # student_id is the stable key faculty use to tie records to a roster.
    student_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    section: Mapped[str | None] = mapped_column(String(64), nullable=True)

    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# ---------------------------------------------------------------------------
# Game sessions (durable active game state)
# ---------------------------------------------------------------------------
class GameSession(Base):
    __tablename__ = "game_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # session_id (uuid)
    account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("accounts.id"), nullable=True, index=True
    )

    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)

    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    total_rounds: Mapped[int] = mapped_column(Integer, nullable=False)
    demand_method: Mapped[str] = mapped_column(String(16), default="bootstrap", nullable=False)
    personality: Mapped[str | None] = mapped_column(String(32), nullable=True)

    cumulative_buyer_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    cumulative_supplier_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    total_demand: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_sales: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_returns: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_leftovers: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    initial_contract_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ended_early: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Current active contract (flattened).
    contract_wholesale_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    contract_buyback_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    contract_length: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    contract_remaining_rounds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    contract_type: Mapped[str] = mapped_column(String(32), default="buyback", nullable=False)

    # --- Per-game SETTINGS SNAPSHOT (taken at start; never changes mid-game) ---
    econ_retail_price: Mapped[float] = mapped_column(Float, nullable=False)
    econ_buyer_salvage_value: Mapped[float] = mapped_column(Float, nullable=False)
    econ_supplier_salvage_value: Mapped[float] = mapped_column(Float, nullable=False)
    econ_supplier_cost: Mapped[float] = mapped_column(Float, nullable=False)
    econ_return_shipping_buyer: Mapped[float] = mapped_column(Float, nullable=False)
    econ_return_handling_supplier: Mapped[float] = mapped_column(Float, nullable=False)
    negotiation_config_snapshot: Mapped[dict] = mapped_column(JSONType, nullable=False)

    # Full demand series for this game (initial history + generated demands).
    historical_demands: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)

    # --- Transient in-flight negotiation buffer ---
    negotiation_offer_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    negotiation_draft_contract: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    negotiation_chat_history: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    current_negotiation_start_time: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    rounds: Mapped[list["RoundResult"]] = relationship(
        back_populates="session",
        order_by="RoundResult.round_index",
        cascade="all, delete-orphan",
    )
    negotiations: Mapped[list["Negotiation"]] = relationship(
        back_populates="session",
        order_by="Negotiation.id",
        cascade="all, delete-orphan",
    )


# ---------------------------------------------------------------------------
# Round results (one per order placed) — former rounds.jsonl
# ---------------------------------------------------------------------------
class RoundResult(Base):
    __tablename__ = "round_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("game_sessions.id"), index=True, nullable=False
    )

    round_index: Mapped[int] = mapped_column(Integer, nullable=False)
    order_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    realized_demand: Mapped[int] = mapped_column(Integer, nullable=False)

    # Physical flows
    sales: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unsold: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    returns: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    leftovers: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Totals
    buyer_revenue: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    buyer_cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    buyer_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    supplier_revenue: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    supplier_cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    supplier_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Component breakdown (RoundOutput)
    retail_revenue: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    salvage_revenue_buyer: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    buyback_refund_buyer: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    wholesale_cost_buyer: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    return_shipping_cost_buyer: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    wholesale_revenue_supplier: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    salvage_revenue_supplier: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    production_cost_supplier: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    buyback_cost_supplier: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    return_handling_cost_supplier: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Contract terms in effect this round
    wholesale_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    buyback_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    contract_length: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    remaining_rounds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    contract_type: Mapped[str] = mapped_column(String(32), default="buyback", nullable=False)

    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    session: Mapped["GameSession"] = relationship(back_populates="rounds")


# ---------------------------------------------------------------------------
# Negotiations (one completed negotiation) — former chat_logs.jsonl
# ---------------------------------------------------------------------------
class Negotiation(Base):
    __tablename__ = "negotiations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("game_sessions.id"), index=True, nullable=False
    )

    final_decision: Mapped[str | None] = mapped_column(String(16), nullable=True)

    final_wholesale_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_buyback_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_length: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_contract_type: Mapped[str | None] = mapped_column(String(32), nullable=True)

    start_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    end_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    session: Mapped["GameSession"] = relationship(back_populates="negotiations")
    messages: Mapped[list["NegotiationMessage"]] = relationship(
        back_populates="negotiation",
        order_by="NegotiationMessage.ordinal",
        cascade="all, delete-orphan",
    )


class NegotiationMessage(Base):
    __tablename__ = "negotiation_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    negotiation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("negotiations.id"), index=True, nullable=False
    )
    # Denormalized owner of this message's negotiation (the student whose game
    # session it belongs to). Nullable: account-less / legacy sessions have no
    # owner. The `role` column still distinguishes human ("student") vs AI
    # ("supplier"); this records *which* learner the exchange belongs to.
    account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("accounts.id"), index=True, nullable=True
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[str | None] = mapped_column(String(64), nullable=True)

    negotiation: Mapped["Negotiation"] = relationship(back_populates="messages")


# ---------------------------------------------------------------------------
# Global config singletons
# ---------------------------------------------------------------------------
class EconomicConfig(Base):
    __tablename__ = "economic_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)

    retail_price: Mapped[float] = mapped_column(Float, nullable=False)
    buyer_salvage_value: Mapped[float] = mapped_column(Float, nullable=False)
    supplier_salvage_value: Mapped[float] = mapped_column(Float, nullable=False)
    supplier_cost: Mapped[float] = mapped_column(Float, nullable=False)
    return_shipping_buyer: Mapped[float] = mapped_column(Float, nullable=False)
    return_handling_supplier: Mapped[float] = mapped_column(Float, nullable=False)

    # Editable default demand history (used when a game selects "default").
    default_demand_history: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class NegotiationConfig(Base):
    __tablename__ = "negotiation_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)

    contract_types_available: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    length_min: Mapped[int] = mapped_column(Integer, nullable=False)
    length_max: Mapped[int] = mapped_column(Integer, nullable=False)
    system_prompt_template: Mapped[str] = mapped_column(Text, default="", nullable=False)
    example_dialog: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class ConfigAudit(Base):
    __tablename__ = "config_audit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    changed_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("accounts.id"), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)  # "economic" | "negotiation"
    old_value: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    new_value: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


# ---------------------------------------------------------------------------
# Event log (student-action trace)
# ---------------------------------------------------------------------------
class EventLog(Base):
    __tablename__ = "event_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)
    account_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("accounts.id"), nullable=True, index=True)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    payload: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
