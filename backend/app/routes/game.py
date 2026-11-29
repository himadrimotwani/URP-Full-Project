"""
Game management routes (database-backed).
"""

from datetime import datetime
from uuid import uuid4
from typing import Dict, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from simulation.core import GameState, Contract, simulate_game_round
from app.schemas import (
    GameStartRequest,
    GameStartResponse,
    GameStateRequest,
    GameStateResponse,
    OrderRequest,
    OrderResponse,
    GameSummary,
    NegotiationHistory,
)
from app.services.game_service import (
    is_game_over,
    to_game_state_response,
    to_round_output_data,
    to_round_summary_data,
    to_contract_data,
)
from app.services.demand_history_service import load_demand_history_by_id
from app.services import config_store
from app.services.events import log_event
from app.db import repositories as repo
from app.db.models import Account
from app.db.session import get_db
from app.auth.deps import optional_account

router = APIRouter()


@router.post("/game/start", response_model=GameStartResponse)
def start_game(
    request: GameStartRequest,
    db: Session = Depends(get_db),
    account: Account | None = Depends(optional_account),
) -> GameStartResponse:
    """Start a new game, snapshotting the current global settings into it."""
    session_id = str(uuid4())

    if request.demand_method not in ("bootstrap", "normal"):
        raise HTTPException(
            status_code=400,
            detail="Invalid demand_method. Use 'bootstrap' or 'normal'.",
        )

    # temporary quick contract (no active contract initially)
    contract = Contract(
        wholesale_price=0,
        buyback_price=0,
        length=0,
        contract_type="buyback",
    )

    # Per-session copy of demand history. "default" comes from the DB config
    # (instructor-editable); named scenarios come from the CSV files.
    history_id = request.demand_history_id
    if not history_id or history_id == "default":
        history = list(config_store.get_default_demand_history(db))
    else:
        try:
            history = list(load_demand_history_by_id(history_id))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    participant_id = account.id if account is not None else request.participant_id

    state = GameState(
        round_number=1,
        total_rounds=request.rounds,
        contract=contract,
        cumulative_buyer_profit=0.0,
        cumulative_supplier_profit=0.0,
        historical_demands=history,
        method=request.demand_method,
        participant_id=participant_id,
        personality=request.personality,
        negotiation_chat_history=[],
        negotiation_draft_contract=None,
    )

    # --- SNAPSHOT the current global settings into this game ---
    state.economic_params = config_store.get_economic_params(db)
    state.negotiation_config = config_store.get_negotiation_config_dict(db)

    repo.save_game_state(db, session_id, state)
    log_event(db, "game.start", account_id=participant_id, session_id=session_id,
              payload={"rounds": request.rounds, "demand_method": request.demand_method})
    db.commit()

    return GameStartResponse(state=to_game_state_response(session_id, state))


@router.post("/game/state", response_model=GameStateResponse)
def get_game_state(request: GameStateRequest, db: Session = Depends(get_db)) -> GameStateResponse:
    """Retrieve current game state (survives server restarts — loaded from DB)."""
    state = repo.load_game_state(db, request.session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return to_game_state_response(request.session_id, state)


@router.post("/game/order", response_model=OrderResponse)
def place_order(request: OrderRequest, db: Session = Depends(get_db)) -> OrderResponse:
    """Process an order and simulate one round, persisting state + the round record."""
    session_id = request.session_id
    with repo.session_lock(session_id):
        state = repo.load_game_state(db, session_id, for_update=True)
        if state is None:
            raise HTTPException(status_code=404, detail="Session not found")

        if is_game_over(state):
            raise HTTPException(status_code=400, detail="Game is over. Start a new game.")

        if state.contract.remaining_rounds <= 0:
            raise HTTPException(
                status_code=400,
                detail="No active contract. Negotiate terms before ordering.",
            )

        round_output, new_state = simulate_game_round(state, order_quantity=request.order_quantity)

        repo.save_game_state(db, session_id, new_state)
        if new_state.round_summaries:
            repo.record_round(
                db, session_id,
                round_summary=new_state.round_summaries[-1],
                round_output=round_output,
            )
        log_event(db, "game.order", account_id=new_state.participant_id, session_id=session_id,
                  payload={"order_quantity": request.order_quantity,
                           "round_index": new_state.round_summaries[-1].round_index if new_state.round_summaries else None})
        db.commit()

        return OrderResponse(
            state=to_game_state_response(session_id, new_state),
            round_output=to_round_output_data(round_output),
        )


@router.get("/game/summary", response_model=GameSummary)
def get_game_summary(session_id: str, db: Session = Depends(get_db)) -> GameSummary:
    """Comprehensive summary of a completed game."""
    with repo.session_lock(session_id):
        state = repo.load_game_state(db, session_id, for_update=True)
        if state is None:
            raise HTTPException(status_code=404, detail="Session not found")

        if not is_game_over(state):
            raise HTTPException(status_code=400, detail="Game is not over yet.")

        total_rounds_played = max(0, state.round_number - 1)
        total_demand = state.total_demand
        total_sales = state.total_sales
        total_returns = state.total_returns
        total_leftovers = state.total_leftovers

        average_demand = (total_demand / total_rounds_played if total_rounds_played > 0 else 0.0)
        fill_rate = (total_sales / total_demand) if total_demand > 0 else 0.0
        return_rate = (total_returns / total_sales) if total_sales > 0 else 0.0
        leftover_rate = (
            total_leftovers / (total_sales + total_leftovers)
            if (total_sales + total_leftovers) > 0 else 0.0
        )

        rounds_data = [to_round_summary_data(rs) for rs in state.round_summaries]

        # Save any ongoing negotiation to history before game ends (natural end only;
        # end_game_early already saves them). Guard against duplicates.
        if not state.ended_early and (state.negotiation_chat_history or state.negotiation_draft_contract):
            current_start_time = getattr(state, "_current_negotiation_start_time", None)
            already_saved = False
            if state.negotiation_history and current_start_time:
                last_neg = state.negotiation_history[-1]
                if (last_neg.get("start_time") == current_start_time and
                        last_neg.get("chat_messages") == list(state.negotiation_chat_history)):
                    already_saved = True
            if not already_saved:
                ongoing_negotiation = {
                    "chat_messages": list(state.negotiation_chat_history),
                    "final_decision": "ongoing" if state.negotiation_draft_contract else "rejected",
                    "final_contract": to_contract_data(state.negotiation_draft_contract) if state.negotiation_draft_contract else None,
                    "start_time": current_start_time,
                    "end_time": datetime.now().isoformat(),
                }
                state.negotiation_history.append(ongoing_negotiation)
                repo.record_negotiation(db, session_id, ongoing_negotiation)
                repo.save_game_state(db, session_id, state)
                db.commit()

        negotiation_history_data = [
            NegotiationHistory(final_contract=neg["final_contract"])
            for neg in state.negotiation_history
        ]

        return GameSummary(
            session_id=session_id,
            total_rounds_played=total_rounds_played,
            total_demand=total_demand,
            total_sales=total_sales,
            total_returns=total_returns,
            total_leftovers=total_leftovers,
            cumulative_buyer_profit=state.cumulative_buyer_profit,
            cumulative_supplier_profit=state.cumulative_supplier_profit,
            average_demand=average_demand,
            fill_rate=fill_rate,
            return_rate=return_rate,
            leftover_rate=leftover_rate,
            historical_demands=list(state.historical_demands),
            rounds=rounds_data,
            negotiation_history=negotiation_history_data,
        )


@router.post("/game/end-early")
def end_game_early(request: GameStateRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Instructor ends the game early; persists state + any ongoing negotiation."""
    session_id = request.session_id
    with repo.session_lock(session_id):
        state = repo.load_game_state(db, session_id, for_update=True)
        if state is None:
            raise HTTPException(status_code=404, detail="Session not found")

        if is_game_over(state):
            raise HTTPException(status_code=400, detail="Game is already over.")

        state.ended_early = True

        if state.negotiation_chat_history or state.negotiation_draft_contract:
            current_start_time = getattr(state, "_current_negotiation_start_time", None)
            already_saved = False
            if state.negotiation_history and current_start_time:
                last_neg = state.negotiation_history[-1]
                if (last_neg.get("start_time") == current_start_time and
                        last_neg.get("chat_messages") == list(state.negotiation_chat_history)):
                    already_saved = True
            if not already_saved:
                ongoing_negotiation = {
                    "chat_messages": list(state.negotiation_chat_history),
                    "final_decision": "ongoing" if state.negotiation_draft_contract else "rejected",
                    "final_contract": to_contract_data(state.negotiation_draft_contract) if state.negotiation_draft_contract else None,
                    "start_time": current_start_time,
                    "end_time": datetime.now().isoformat(),
                }
                state.negotiation_history.append(ongoing_negotiation)
                repo.record_negotiation(db, session_id, ongoing_negotiation)

        repo.save_game_state(db, session_id, state)
        log_event(db, "game.end_early", account_id=state.participant_id, session_id=session_id)
        db.commit()

        return {
            "message": "Game ended early. Summary is now available.",
            "state": to_game_state_response(session_id, state),
        }
