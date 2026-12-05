"""
Negotiation routes for contract proposals and chat (database-backed).

Concurrency: each handler runs inside `repo.session_lock(session_id)` which
serializes all mutating operations for one game session (replacing the former
per-GameState RLock), and loads the row `FOR UPDATE` for multi-worker safety.
The monotonic `negotiation_offer_version` remains the optimistic token that
makes a stale accept/reject 409.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from simulation.core import Contract
from app.schemas import (
    NegotiateRequest,
    NegotiateResponse,
    NegotiationChatRequest,
    NegotiationChatResponse,
    AcceptCounterRequest,
    AcceptCounterResponse,
)
from app.services.game_service import (
    is_game_over,
    has_active_contract,
    to_game_state_response,
    to_contract_data,
)
from app.services.negotiation_service import supplier_evaluate_contract
from app.services.ai_service import generate_chat_response
from app.services import config_store
from app.services.events import log_event
from app.db import repositories as repo
from app.db.session import get_db

router = APIRouter()


def _msg(role: str, content: str) -> dict:
    """Build a chat message stamped with its send time (ISO-8601).

    The timestamp flows through `negotiation_chat_history` into the
    `negotiation_messages.timestamp` column when the negotiation is recorded.
    """
    return {"role": role, "content": content, "timestamp": datetime.now().isoformat()}


def _neg_config(state, db: Session) -> dict:
    return state.negotiation_config or config_store.get_negotiation_config_dict(db)


@router.post("/game/negotiate", response_model=NegotiateResponse)
def negotiate(request: NegotiateRequest, db: Session = Depends(get_db)) -> NegotiateResponse:
    session_id = request.session_id
    with repo.session_lock(session_id):
        state = repo.load_game_state(db, session_id, for_update=True)
        if state is None:
            raise HTTPException(status_code=404, detail="Session not found")

        if is_game_over(state):
            raise HTTPException(status_code=400, detail="Game is over. Start a new game.")

        if has_active_contract(state):
            raise HTTPException(
                status_code=400,
                detail="A contract is already active. Wait until it expires before proposing a new one.",
            )

        # Save previous (incomplete) negotiation before clearing.
        if state.negotiation_chat_history or state.negotiation_draft_contract:
            previous_negotiation = {
                "chat_messages": list(state.negotiation_chat_history),
                "final_decision": None,
                "final_contract": None,
                "start_time": None,
                "end_time": datetime.now().isoformat(),
            }
            state.negotiation_history.append(previous_negotiation)
            repo.record_negotiation(db, session_id, previous_negotiation)

        # Clear previous negotiation state for a fresh negotiation.
        state.negotiation_chat_history = []
        state.negotiation_draft_contract = None
        state.negotiation_offer_version += 1
        state._current_negotiation_start_time = datetime.now().isoformat()

        # Validate against this game's negotiation config snapshot.
        cfg = _neg_config(state, db)
        contract_types = cfg.get("contract_types_available", ["buyback"])
        length_min = cfg.get("length_min", 1)
        length_max = cfg.get("length_max", 10)

        if request.contract_type not in contract_types:
            raise HTTPException(
                status_code=400,
                detail=f"Contract type '{request.contract_type}' is not available. "
                       f"Available types: {', '.join(contract_types)}",
            )
        if request.length < length_min or request.length > length_max:
            raise HTTPException(
                status_code=400,
                detail=f"Contract length must be between {length_min} and {length_max} rounds.",
            )

        proposed = Contract(
            wholesale_price=request.wholesale_price,
            buyback_price=request.buyback_price,
            length=request.length,
            contract_type=request.contract_type,
        )
        state.initial_contract_type = request.contract_type

        decision, ai_message, counter_contract = supplier_evaluate_contract(
            proposed, state.personality, state.economic_params
        )
        counter_contract_data = None

        if decision == "accept":
            state.contract = proposed
            state.contract.remaining_rounds = proposed.length

            negotiation_record = {
                "chat_messages": list(state.negotiation_chat_history),
                "final_decision": "accept",
                "final_contract": to_contract_data(proposed),
                "start_time": getattr(state, "_current_negotiation_start_time", None),
                "end_time": datetime.now().isoformat(),
            }
            state.negotiation_history.append(negotiation_record)
            repo.record_negotiation(db, session_id, negotiation_record)

            state.negotiation_chat_history = []
            state.negotiation_draft_contract = None
            state._current_negotiation_start_time = None

        elif decision == "counter":
            if counter_contract is not None:
                counter_contract_data = to_contract_data(counter_contract)
                state.negotiation_draft_contract = counter_contract

        elif decision == "reject":
            state.negotiation_chat_history.append(_msg("supplier", ai_message))

        else:
            raise HTTPException(status_code=500, detail="Invalid supplier decision")

        repo.save_game_state(db, session_id, state)
        log_event(db, "negotiation.propose", account_id=state.participant_id, session_id=session_id,
                  payload={
                      "decision": decision,
                      "proposal": {
                          "wholesale_price": request.wholesale_price,
                          "buyback_price": request.buyback_price,
                          "length": request.length,
                          "contract_type": request.contract_type,
                      },
                      "supplier_message": ai_message,
                  })
        db.commit()

        return NegotiateResponse(
            state=to_game_state_response(session_id, state),
            ai_message=ai_message,
            decision=decision,
            counter_contract=counter_contract_data,
            offer_version=state.negotiation_offer_version if counter_contract_data else None,
        )


@router.post("/game/negotiate/chat", response_model=NegotiationChatResponse)
def negotiation_chat(request: NegotiationChatRequest, db: Session = Depends(get_db)) -> NegotiationChatResponse:
    session_id = request.session_id
    with repo.session_lock(session_id):
        state = repo.load_game_state(db, session_id, for_update=True)
        if state is None:
            raise HTTPException(status_code=404, detail="Session not found")

        if is_game_over(state):
            raise HTTPException(status_code=400, detail="Game is over. Start a new game.")

        if has_active_contract(state):
            raise HTTPException(status_code=400, detail="A contract is already active.")

        # Resuming chat withdraws the previous offer before any AI work begins.
        previous_draft = state.negotiation_draft_contract
        state.negotiation_draft_contract = None
        state.negotiation_offer_version += 1

        state.negotiation_chat_history.append(_msg("student", request.message))

        initial_contract_type = state.initial_contract_type or "buyback"
        supplier_response = generate_chat_response(
            state.negotiation_chat_history,
            previous_draft,
            state,
            initial_contract_type,
        )

        state.negotiation_chat_history.append(
            _msg("supplier", supplier_response["message"])
        )

        state.negotiation_draft_contract = supplier_response.get("draft_contract")
        draft_contract_data = None
        if state.negotiation_draft_contract is not None:
            draft_contract_data = to_contract_data(state.negotiation_draft_contract)

        repo.save_game_state(db, session_id, state)
        log_event(db, "negotiation.chat", account_id=state.participant_id, session_id=session_id,
                  payload={
                      "student_message": request.message,
                      "supplier_message": supplier_response["message"],
                      "has_draft": draft_contract_data is not None,
                  })
        db.commit()

        return NegotiationChatResponse(
            supplier_message=supplier_response["message"],
            negotiation_draft_contract=draft_contract_data,
            offer_version=state.negotiation_offer_version if draft_contract_data else None,
        )


@router.post("/game/negotiate/accept-counter", response_model=AcceptCounterResponse)
def accept_counter(request: AcceptCounterRequest, db: Session = Depends(get_db)) -> AcceptCounterResponse:
    session_id = request.session_id
    with repo.session_lock(session_id):
        state = repo.load_game_state(db, session_id, for_update=True)
        if state is None:
            raise HTTPException(status_code=404, detail="Session not found")

        if is_game_over(state):
            raise HTTPException(status_code=400, detail="Game is over. Start a new game.")

        if has_active_contract(state):
            raise HTTPException(status_code=400, detail="A contract is already active.")

        if (
            state.negotiation_draft_contract is None
            or request.offer_version != state.negotiation_offer_version
        ):
            raise HTTPException(
                status_code=409,
                detail="This offer is no longer current. Review the latest supplier offer.",
            )

        if request.accept:
            state.negotiation_chat_history.append(
                _msg("student", "I accept the counteroffer.")
            )
            negotiation_record = {
                "chat_messages": list(state.negotiation_chat_history),
                "final_decision": "accept",
                "final_contract": to_contract_data(state.negotiation_draft_contract),
                "start_time": getattr(state, "_current_negotiation_start_time", None),
                "end_time": datetime.now().isoformat(),
            }
            state.negotiation_history.append(negotiation_record)
            repo.record_negotiation(db, session_id, negotiation_record)

            state.contract = state.negotiation_draft_contract
            state.contract.remaining_rounds = state.contract.length
            state.negotiation_chat_history = []
            state.negotiation_draft_contract = None
            state._current_negotiation_start_time = None
            decision = "accept"
        else:
            if state.negotiation_draft_contract:
                state.negotiation_chat_history.append(_msg(
                    "student",
                    "I've rejected the previous counteroffer. Let's continue discussing terms.",
                ))
            state.negotiation_draft_contract = None
            decision = "reject"

        repo.save_game_state(db, session_id, state)
        log_event(db, "negotiation.decide", account_id=state.participant_id, session_id=session_id,
                  payload={"accept": request.accept})
        db.commit()

        return AcceptCounterResponse(state=to_game_state_response(session_id, state))
