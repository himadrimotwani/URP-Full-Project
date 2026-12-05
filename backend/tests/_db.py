"""Shared DB test helpers (env is configured in tests/__init__.py)."""

from __future__ import annotations

from simulation.core import EconomicParams
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.db import models

_DEFAULT_NEG_CONFIG = {
    "contract_types_available": ["buyback"],
    "length_min": 1,
    "length_max": 10,
    "system_prompt_template": "",
    "example_dialog": [],
}


def reset_db() -> None:
    """Create tables and clear all rows for an isolated test."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        for model in (
            models.NegotiationMessage,
            models.Negotiation,
            models.RoundResult,
            models.EventLog,
            models.ConfigAudit,
            models.GameSession,
            models.Account,
        ):
            db.query(model).delete()
        db.commit()


def seed_game_session(session_id: str = "test", **overrides) -> None:
    """Insert a minimal active GameSession row for negotiation/order tests."""
    p = EconomicParams()
    fields = dict(
        id=session_id,
        account_id=None,
        status="active",
        round_number=1,
        total_rounds=10,
        demand_method="bootstrap",
        personality="fair",
        cumulative_buyer_profit=0.0,
        cumulative_supplier_profit=0.0,
        total_demand=0, total_sales=0, total_returns=0, total_leftovers=0,
        initial_contract_type="buyback",
        ended_early=False,
        contract_wholesale_price=0.0,
        contract_buyback_price=0.0,
        contract_length=0,
        contract_remaining_rounds=0,
        contract_type="buyback",
        econ_retail_price=p.retail_price,
        econ_buyer_salvage_value=p.buyer_salvage_value,
        econ_supplier_salvage_value=p.supplier_salvage_value,
        econ_supplier_cost=p.supplier_cost,
        econ_return_shipping_buyer=p.return_shipping_buyer,
        econ_return_handling_supplier=p.return_handling_supplier,
        negotiation_config_snapshot=dict(_DEFAULT_NEG_CONFIG),
        historical_demands=[100],
        negotiation_offer_version=0,
        negotiation_draft_contract=None,
        negotiation_chat_history=[],
        current_negotiation_start_time=None,
    )
    fields.update(overrides)
    with SessionLocal() as db:
        db.add(models.GameSession(**fields))
        db.commit()


def count_negotiations(session_id: str = "test") -> int:
    with SessionLocal() as db:
        return db.query(models.Negotiation).filter_by(session_id=session_id).count()
