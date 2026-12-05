"""
Database-backed global configuration store.

The instructor's editable settings (economic parameters, default demand history,
negotiation config) live in singleton rows here. On first run they are seeded
from the existing JSON/CSV files so nothing is lost in the migration.

Games snapshot these values at start (see routes/game.py), so later edits here
never affect a game already underway. Every edit writes a `config_audit` row.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from simulation.core import (
    EconomicParams,
    load_demand_history_from_csv,
    load_economic_params_from_json,
)
from app.schemas import EconomicParamsData, NegotiationConfigData
from app.services.config_service import load_negotiation_config
from app.db.models import ConfigAudit, EconomicConfig, NegotiationConfig


# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------
def ensure_seeded(db: Session) -> None:
    """Create the singleton config rows from files if they don't exist yet."""
    changed = False

    if db.get(EconomicConfig, 1) is None:
        params = load_economic_params_from_json(Path("config/economic_params.json"))
        history = load_demand_history_from_csv(Path("data/D_hist.csv"))
        db.add(EconomicConfig(
            id=1,
            retail_price=params.retail_price,
            buyer_salvage_value=params.buyer_salvage_value,
            supplier_salvage_value=params.supplier_salvage_value,
            supplier_cost=params.supplier_cost,
            return_shipping_buyer=params.return_shipping_buyer,
            return_handling_supplier=params.return_handling_supplier,
            default_demand_history=list(history),
        ))
        changed = True

    if db.get(NegotiationConfig, 1) is None:
        cfg = load_negotiation_config()  # file-based fallback loader
        db.add(NegotiationConfig(
            id=1,
            contract_types_available=list(cfg.contract_types_available),
            length_min=cfg.length_min,
            length_max=cfg.length_max,
            system_prompt_template=cfg.system_prompt_template,
            example_dialog=list(cfg.example_dialog),
        ))
        changed = True

    if changed:
        db.commit()


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------
def _econ_row(db: Session) -> EconomicConfig:
    ensure_seeded(db)
    return db.get(EconomicConfig, 1)


def _neg_row(db: Session) -> NegotiationConfig:
    ensure_seeded(db)
    return db.get(NegotiationConfig, 1)


def get_economic_params(db: Session) -> EconomicParams:
    row = _econ_row(db)
    return EconomicParams(
        retail_price=row.retail_price,
        buyer_salvage_value=row.buyer_salvage_value,
        supplier_salvage_value=row.supplier_salvage_value,
        supplier_cost=row.supplier_cost,
        return_shipping_buyer=row.return_shipping_buyer,
        return_handling_supplier=row.return_handling_supplier,
    )


def get_default_demand_history(db: Session) -> list[int]:
    row = _econ_row(db)
    return list(row.default_demand_history or [])


def get_negotiation_config_data(db: Session) -> NegotiationConfigData:
    row = _neg_row(db)
    return NegotiationConfigData(
        contract_types_available=list(row.contract_types_available or []),
        length_min=row.length_min,
        length_max=row.length_max,
        system_prompt_template=row.system_prompt_template,
        example_dialog=list(row.example_dialog or []),
    )


def get_negotiation_config_dict(db: Session) -> dict[str, Any]:
    return get_negotiation_config_data(db).model_dump()


def _econ_to_dict(row: EconomicConfig) -> dict[str, Any]:
    return {
        "retail_price": row.retail_price,
        "buyer_salvage_value": row.buyer_salvage_value,
        "supplier_salvage_value": row.supplier_salvage_value,
        "supplier_cost": row.supplier_cost,
        "return_shipping_buyer": row.return_shipping_buyer,
        "return_handling_supplier": row.return_handling_supplier,
        "default_demand_history": list(row.default_demand_history or []),
    }


# ---------------------------------------------------------------------------
# Writers (with audit)
# ---------------------------------------------------------------------------
def update_economic_config(
    db: Session,
    *,
    economic_params: EconomicParamsData | None,
    history: list[int] | None,
    changed_by: str | None,
) -> EconomicConfig:
    row = _econ_row(db)
    old = _econ_to_dict(row)

    if economic_params is not None:
        row.retail_price = economic_params.retail_price
        row.buyer_salvage_value = economic_params.buyer_salvage_value
        row.supplier_salvage_value = economic_params.supplier_salvage_value
        row.supplier_cost = economic_params.supplier_cost
        row.return_shipping_buyer = economic_params.return_shipping_buyer
        row.return_handling_supplier = economic_params.return_handling_supplier

    if history is not None:
        row.default_demand_history = [int(v) for v in history]

    db.add(ConfigAudit(
        changed_by=changed_by, kind="economic",
        old_value=old, new_value=_econ_to_dict(row),
    ))
    db.commit()
    return row


def update_negotiation_config(
    db: Session,
    *,
    config: NegotiationConfigData,
    changed_by: str | None,
) -> NegotiationConfig:
    row = _neg_row(db)
    old = {
        "contract_types_available": list(row.contract_types_available or []),
        "length_min": row.length_min,
        "length_max": row.length_max,
        "system_prompt_template": row.system_prompt_template,
        "example_dialog": list(row.example_dialog or []),
    }

    row.contract_types_available = list(config.contract_types_available)
    row.length_min = config.length_min
    row.length_max = config.length_max
    row.system_prompt_template = config.system_prompt_template
    row.example_dialog = list(config.example_dialog)

    db.add(ConfigAudit(
        changed_by=changed_by, kind="negotiation",
        old_value=old, new_value=config.model_dump(),
    ))
    db.commit()
    return row
