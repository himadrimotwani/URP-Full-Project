"""
Configuration management routes (database-backed, instructor-gated).

Global settings now live in the DB (economic_config / negotiation_config
singletons). Edits here are audited and only affect NEW games — games already
underway keep the settings they snapshotted at start.
"""

import statistics

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.schemas import (
    ConfigStateResponse,
    DemandHistoriesResponse,
    EconomicParamsData,
    HistorySummary,
    UpdateConfigRequest,
    NegotiationConfigResponse,
    UpdateNegotiationConfigRequest,
)
from app.services import config_store
from app.services.events import log_event
from app.db.models import Account
from app.db.session import get_db
from app.auth.deps import require_instructor

router = APIRouter()


def _build_config_state(db: Session) -> ConfigStateResponse:
    params = config_store.get_economic_params(db)
    history = config_store.get_default_demand_history(db)

    count = len(history)
    if count > 0:
        h_min = min(history)
        h_max = max(history)
        h_mean = statistics.mean(history)
        h_stdev = statistics.stdev(history) if count > 1 else None
    else:
        h_min = h_max = 0
        h_mean = 0.0
        h_stdev = None

    return ConfigStateResponse(
        economic_params=EconomicParamsData(
            retail_price=params.retail_price,
            buyer_salvage_value=params.buyer_salvage_value,
            supplier_salvage_value=params.supplier_salvage_value,
            supplier_cost=params.supplier_cost,
            return_shipping_buyer=params.return_shipping_buyer,
            return_handling_supplier=params.return_handling_supplier,
        ),
        history_summary=HistorySummary(
            count=count, min=h_min, max=h_max, mean=h_mean, stdev=h_stdev,
            sample=history[:10],
        ),
    )


@router.get("/config/current", response_model=ConfigStateResponse)
def get_config(db: Session = Depends(get_db)) -> ConfigStateResponse:
    return _build_config_state(db)


@router.get("/config/demand-histories", response_model=DemandHistoriesResponse)
def get_demand_histories(db: Session = Depends(get_db)) -> DemandHistoriesResponse:
    from app.services.demand_history_service import list_demand_histories
    return DemandHistoriesResponse(histories=list_demand_histories())


@router.post("/config/update", response_model=ConfigStateResponse)
def update_config(
    request: UpdateConfigRequest,
    db: Session = Depends(get_db),
    instructor: Account | None = Depends(require_instructor),
) -> ConfigStateResponse:
    config_store.update_economic_config(
        db,
        economic_params=request.economic_params,
        history=request.history,
        changed_by=instructor.id if instructor else None,
    )
    log_event(db, "config.update_economic",
              account_id=instructor.id if instructor else None)
    db.commit()
    return _build_config_state(db)


@router.get("/config/negotiation", response_model=NegotiationConfigResponse)
def get_negotiation_config(db: Session = Depends(get_db)) -> NegotiationConfigResponse:
    return NegotiationConfigResponse(negotiation_config=config_store.get_negotiation_config_data(db))


@router.post("/config/negotiation/update", response_model=NegotiationConfigResponse)
def update_negotiation_config(
    request: UpdateNegotiationConfigRequest,
    db: Session = Depends(get_db),
    instructor: Account | None = Depends(require_instructor),
) -> NegotiationConfigResponse:
    if request.negotiation_config is None:
        raise HTTPException(status_code=400, detail="negotiation_config is required")

    config = request.negotiation_config
    if config.length_min < 1:
        raise HTTPException(status_code=400, detail="length_min must be at least 1")
    if config.length_max < config.length_min:
        raise HTTPException(status_code=400, detail="length_max must be >= length_min")
    if not config.contract_types_available:
        raise HTTPException(status_code=400, detail="At least one contract type must be available")
    for ct in config.contract_types_available:
        if ct != "buyback":
            raise HTTPException(status_code=400, detail=f"Invalid contract type: {ct}")

    config_store.update_negotiation_config(
        db, config=config, changed_by=instructor.id if instructor else None,
    )
    log_event(db, "config.update_negotiation",
              account_id=instructor.id if instructor else None)
    db.commit()
    return NegotiationConfigResponse(negotiation_config=config_store.get_negotiation_config_data(db))
