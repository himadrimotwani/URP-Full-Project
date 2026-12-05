"""
Repository layer: translate between the in-request `GameState` domain object
(simulation.core) and the normalized ORM rows.

Design:
- The database is the source of truth. Each request loads a fresh `GameState`
  from the rows, mutates it, then saves it back.
- Because a fresh object is built per request, the old per-`GameState` RLock no
  longer serializes anything. We replace it with a process-wide registry of
  per-session locks (`session_lock`) that guards the whole
  load -> mutate -> save -> commit cycle for negotiation/order operations.
  For multi-worker deployments, `load_game_state(..., for_update=True)` also
  takes a row lock (`SELECT ... FOR UPDATE`) inside the transaction.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from simulation.core import Contract, EconomicParams, GameState, RoundSummary
from app.schemas import ContractData
from app.db.models import (
    GameSession,
    Negotiation,
    NegotiationMessage,
    RoundResult,
)

# ---------------------------------------------------------------------------
# Per-session lock registry (replaces GameState.negotiation_lock)
# ---------------------------------------------------------------------------
_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()


def _get_lock(session_id: str) -> threading.RLock:
    with _locks_guard:
        lock = _locks.get(session_id)
        if lock is None:
            lock = threading.RLock()
            _locks[session_id] = lock
        return lock


@contextmanager
def session_lock(session_id: str) -> Iterator[None]:
    """Serialize all mutating operations for a single game session."""
    lock = _get_lock(session_id)
    lock.acquire()
    try:
        yield
    finally:
        lock.release()


# ---------------------------------------------------------------------------
# Mapping helpers
# ---------------------------------------------------------------------------
def _contract_to_dict(contract: Contract | None) -> dict[str, Any] | None:
    if contract is None:
        return None
    return {
        "wholesale_price": contract.wholesale_price,
        "buyback_price": contract.buyback_price,
        "length": contract.length,
        "remaining_rounds": contract.remaining_rounds,
        "contract_type": contract.contract_type,
    }


def _dict_to_contract(data: dict[str, Any] | None) -> Contract | None:
    if not data:
        return None
    return Contract(
        wholesale_price=data.get("wholesale_price", 0.0),
        buyback_price=data.get("buyback_price", 0.0),
        length=data.get("length", 0),
        remaining_rounds=data.get("remaining_rounds"),
        contract_type=data.get("contract_type", "buyback"),
    )


def _econ_snapshot_from_params(params: EconomicParams) -> dict[str, float]:
    return {
        "retail_price": params.retail_price,
        "buyer_salvage_value": params.buyer_salvage_value,
        "supplier_salvage_value": params.supplier_salvage_value,
        "supplier_cost": params.supplier_cost,
        "return_shipping_buyer": params.return_shipping_buyer,
        "return_handling_supplier": params.return_handling_supplier,
    }


def _params_from_row(row: GameSession) -> EconomicParams:
    return EconomicParams(
        retail_price=row.econ_retail_price,
        buyer_salvage_value=row.econ_buyer_salvage_value,
        supplier_salvage_value=row.econ_supplier_salvage_value,
        supplier_cost=row.econ_supplier_cost,
        return_shipping_buyer=row.econ_return_shipping_buyer,
        return_handling_supplier=row.econ_return_handling_supplier,
    )


def _round_summary_from_row(r: RoundResult) -> RoundSummary:
    return RoundSummary(
        round_index=r.round_index,
        order_quantity=r.order_quantity,
        realized_demand=r.realized_demand,
        buyer_revenue=r.buyer_revenue,
        buyer_cost=r.buyer_cost,
        buyer_profit=r.buyer_profit,
        supplier_revenue=r.supplier_revenue,
        supplier_cost=r.supplier_cost,
        supplier_profit=r.supplier_profit,
        wholesale_price=r.wholesale_price,
        buyback_price=r.buyback_price,
        contract_length=r.contract_length,
        remaining_rounds=r.remaining_rounds,
        contract_type=r.contract_type,
    )


def _negotiation_history_from_rows(negotiations: list[Negotiation]) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = []
    for neg in negotiations:
        final_contract = None
        if neg.final_wholesale_price is not None:
            final_contract = ContractData(
                wholesale_price=neg.final_wholesale_price,
                buyback_price=neg.final_buyback_price or 0.0,
                length=neg.final_length or 0,
                remaining_rounds=neg.final_length or 0,
                contract_type=neg.final_contract_type or "buyback",
            )
        history.append({
            "chat_messages": [
                {"role": m.role, "content": m.content} for m in neg.messages
            ],
            "final_decision": neg.final_decision,
            "final_contract": final_contract,
            "start_time": neg.start_time,
            "end_time": neg.end_time,
        })
    return history


# ---------------------------------------------------------------------------
# Load / save GameState
# ---------------------------------------------------------------------------
def get_session_row(db: Session, session_id: str, *, for_update: bool = False) -> GameSession | None:
    stmt = select(GameSession).where(GameSession.id == session_id)
    if for_update:
        # No-op on SQLite; real row lock on PostgreSQL.
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalar_one_or_none()


def load_game_state(db: Session, session_id: str, *, for_update: bool = False) -> GameState | None:
    row = get_session_row(db, session_id, for_update=for_update)
    if row is None:
        return None

    contract = Contract(
        wholesale_price=row.contract_wholesale_price,
        buyback_price=row.contract_buyback_price,
        length=row.contract_length,
        remaining_rounds=row.contract_remaining_rounds,
        contract_type=row.contract_type,
    )

    state = GameState(
        round_number=row.round_number,
        total_rounds=row.total_rounds,
        contract=contract,
        cumulative_buyer_profit=row.cumulative_buyer_profit,
        cumulative_supplier_profit=row.cumulative_supplier_profit,
        historical_demands=list(row.historical_demands or []),
        method=row.demand_method,
        participant_id=row.account_id,
        total_demand=row.total_demand,
        total_sales=row.total_sales,
        total_returns=row.total_returns,
        total_leftovers=row.total_leftovers,
        round_summaries=[_round_summary_from_row(r) for r in row.rounds],
        negotiation_chat_history=list(row.negotiation_chat_history or []),
        negotiation_draft_contract=_dict_to_contract(row.negotiation_draft_contract),
        negotiation_offer_version=row.negotiation_offer_version,
        initial_contract_type=row.initial_contract_type,
        personality=row.personality,
        negotiation_history=_negotiation_history_from_rows(row.negotiations),
        ended_early=row.ended_early,
    )
    # Per-game settings snapshot + transient marker.
    state.economic_params = _params_from_row(row)
    state.negotiation_config = dict(row.negotiation_config_snapshot or {})
    state._current_negotiation_start_time = row.current_negotiation_start_time
    return state


def _status_for(state: GameState) -> str:
    if state.ended_early:
        return "ended_early"
    if state.round_number > state.total_rounds:
        return "finished"
    return "active"


def save_game_state(db: Session, session_id: str, state: GameState) -> GameSession:
    """Upsert the scalar / contract / snapshot / transient fields of a session.

    Round and negotiation *records* are appended separately via
    `record_round` / `record_negotiation`; this function does not touch them.
    """
    row = get_session_row(db, session_id)
    is_new = row is None
    if is_new:
        row = GameSession(id=session_id)
        db.add(row)

    row.account_id = state.participant_id
    row.status = _status_for(state)
    row.round_number = state.round_number
    row.total_rounds = state.total_rounds
    row.demand_method = state.method
    row.personality = state.personality
    row.cumulative_buyer_profit = state.cumulative_buyer_profit
    row.cumulative_supplier_profit = state.cumulative_supplier_profit
    row.total_demand = state.total_demand
    row.total_sales = state.total_sales
    row.total_returns = state.total_returns
    row.total_leftovers = state.total_leftovers
    row.initial_contract_type = state.initial_contract_type
    row.ended_early = state.ended_early

    row.contract_wholesale_price = state.contract.wholesale_price
    row.contract_buyback_price = state.contract.buyback_price
    row.contract_length = state.contract.length
    row.contract_remaining_rounds = state.contract.remaining_rounds or 0
    row.contract_type = state.contract.contract_type

    # Settings snapshot (only set on creation; stays fixed for the game's life).
    params = getattr(state, "economic_params", None)
    if params is not None:
        snap = _econ_snapshot_from_params(params)
        row.econ_retail_price = snap["retail_price"]
        row.econ_buyer_salvage_value = snap["buyer_salvage_value"]
        row.econ_supplier_salvage_value = snap["supplier_salvage_value"]
        row.econ_supplier_cost = snap["supplier_cost"]
        row.econ_return_shipping_buyer = snap["return_shipping_buyer"]
        row.econ_return_handling_supplier = snap["return_handling_supplier"]
    row.negotiation_config_snapshot = getattr(state, "negotiation_config", None) or {}

    row.historical_demands = list(state.historical_demands)

    row.negotiation_offer_version = state.negotiation_offer_version
    row.negotiation_draft_contract = _contract_to_dict(state.negotiation_draft_contract)
    row.negotiation_chat_history = list(state.negotiation_chat_history)
    row.current_negotiation_start_time = getattr(state, "_current_negotiation_start_time", None)

    db.flush()
    return row


def record_round(db: Session, session_id: str, round_summary: RoundSummary, round_output: Any) -> None:
    """Append one RoundResult row (replaces storage_service.log_round_record)."""
    db.add(RoundResult(
        session_id=session_id,
        round_index=round_summary.round_index,
        order_quantity=round_summary.order_quantity,
        realized_demand=round_summary.realized_demand,
        sales=getattr(round_output, "sales", 0),
        unsold=getattr(round_output, "unsold", 0),
        returns=getattr(round_output, "returns", 0),
        leftovers=getattr(round_output, "leftovers", 0),
        buyer_revenue=round_summary.buyer_revenue,
        buyer_cost=round_summary.buyer_cost,
        buyer_profit=round_summary.buyer_profit,
        supplier_revenue=round_summary.supplier_revenue,
        supplier_cost=round_summary.supplier_cost,
        supplier_profit=round_summary.supplier_profit,
        retail_revenue=getattr(round_output, "retail_revenue", 0.0),
        salvage_revenue_buyer=getattr(round_output, "salvage_revenue_buyer", 0.0),
        buyback_refund_buyer=getattr(round_output, "buyback_refund_buyer", 0.0),
        wholesale_cost_buyer=getattr(round_output, "wholesale_cost_buyer", 0.0),
        return_shipping_cost_buyer=getattr(round_output, "return_shipping_cost_buyer", 0.0),
        wholesale_revenue_supplier=getattr(round_output, "wholesale_revenue_supplier", 0.0),
        salvage_revenue_supplier=getattr(round_output, "salvage_revenue_supplier", 0.0),
        production_cost_supplier=getattr(round_output, "production_cost_supplier", 0.0),
        buyback_cost_supplier=getattr(round_output, "buyback_cost_supplier", 0.0),
        return_handling_cost_supplier=getattr(round_output, "return_handling_cost_supplier", 0.0),
        wholesale_price=round_summary.wholesale_price,
        buyback_price=round_summary.buyback_price,
        contract_length=round_summary.contract_length,
        remaining_rounds=round_summary.remaining_rounds,
        contract_type=round_summary.contract_type,
    ))
    db.flush()


def record_negotiation(db: Session, session_id: str, negotiation_record: dict[str, Any]) -> None:
    """Append one Negotiation (+ messages) row (replaces log_chat_record)."""
    # The owning learner for every message in this negotiation (the account
    # that owns the game session). May be None for account-less sessions.
    session_row = get_session_row(db, session_id)
    owner_account_id = session_row.account_id if session_row is not None else None

    final_contract = negotiation_record.get("final_contract")
    fc_w = fc_b = fc_len = fc_type = None
    if final_contract is not None:
        # final_contract may be a ContractData (pydantic) or a plain dict.
        def _get(obj, key):
            if isinstance(obj, dict):
                return obj.get(key)
            return getattr(obj, key, None)
        fc_w = _get(final_contract, "wholesale_price")
        fc_b = _get(final_contract, "buyback_price")
        fc_len = _get(final_contract, "length")
        fc_type = _get(final_contract, "contract_type")

    neg = Negotiation(
        session_id=session_id,
        final_decision=negotiation_record.get("final_decision"),
        final_wholesale_price=fc_w,
        final_buyback_price=fc_b,
        final_length=fc_len,
        final_contract_type=fc_type,
        start_time=negotiation_record.get("start_time"),
        end_time=negotiation_record.get("end_time"),
    )
    for i, msg in enumerate(negotiation_record.get("chat_messages") or []):
        if not isinstance(msg, dict):
            continue
        neg.messages.append(NegotiationMessage(
            ordinal=i,
            account_id=owner_account_id,
            role=str(msg.get("role", "unknown")),
            content=str(msg.get("content", "")),
            timestamp=msg.get("timestamp"),
        ))
    db.add(neg)
    db.flush()
