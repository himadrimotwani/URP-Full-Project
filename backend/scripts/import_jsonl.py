"""
One-time importer for legacy append-only JSONL records into the database.

Reads the old files (if present):
    storage/participants.jsonl
    storage/rounds.jsonl
    storage/chat_logs.jsonl

and writes them into the accounts / game_sessions / round_results /
negotiations / negotiation_messages tables. Legacy participants had no
password, so imported accounts get a disabled password hash (they must
re-register to log in). Placeholder game_sessions are created for any
session_id referenced by rounds/chat logs.

Run from the backend/ directory:
    python -m scripts.import_jsonl
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.db.base import Base
from app.db.session import SessionLocal, engine
import app.db.models  # noqa: F401
from app.db.models import (
    Account,
    GameSession,
    Negotiation,
    NegotiationMessage,
    RoundResult,
)
from app.services import config_store

STORAGE = Path("storage")
DISABLED_HASH = "disabled-legacy-import"  # not a valid bcrypt hash -> cannot log in


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _ensure_placeholder_session(db, session_id, account_id, params) -> None:
    if not session_id or db.get(GameSession, session_id):
        return
    db.add(GameSession(
        id=session_id,
        account_id=account_id,
        status="finished",
        round_number=1,
        total_rounds=0,
        demand_method="bootstrap",
        cumulative_buyer_profit=0.0,
        cumulative_supplier_profit=0.0,
        total_demand=0, total_sales=0, total_returns=0, total_leftovers=0,
        ended_early=True,
        contract_wholesale_price=0.0, contract_buyback_price=0.0,
        contract_length=0, contract_remaining_rounds=0, contract_type="buyback",
        econ_retail_price=params.retail_price,
        econ_buyer_salvage_value=params.buyer_salvage_value,
        econ_supplier_salvage_value=params.supplier_salvage_value,
        econ_supplier_cost=params.supplier_cost,
        econ_return_shipping_buyer=params.return_shipping_buyer,
        econ_return_handling_supplier=params.return_handling_supplier,
        negotiation_config_snapshot={},
        historical_demands=[],
        negotiation_offer_version=0,
        negotiation_chat_history=[],
    ))
    db.flush()


def main() -> None:
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        config_store.ensure_seeded(db)
        params = config_store.get_economic_params(db)

        # 1) participants -> accounts
        p_count = 0
        for rec in _read_jsonl(STORAGE / "participants.jsonl"):
            pid = rec.get("participant_id")
            if not pid or db.get(Account, pid):
                continue
            db.add(Account(
                id=pid, role="student",
                name=rec.get("name") or "Imported",
                email=(rec.get("email") or None),
                student_id=(rec.get("student_id") or None),
                section=(rec.get("section") or None),
                password_hash=DISABLED_HASH,
            ))
            p_count += 1
        db.flush()

        # 2) rounds -> round_results (+ placeholder sessions)
        r_count = 0
        for rec in _read_jsonl(STORAGE / "rounds.jsonl"):
            sid = rec.get("session_id")
            account_id = rec.get("participant_id")
            _ensure_placeholder_session(db, sid, account_id, params)
            rnd = rec.get("round") or {}
            out = rec.get("round_output") or {}
            db.add(RoundResult(
                session_id=sid,
                round_index=rnd.get("round_index", 0),
                order_quantity=rnd.get("order_quantity", out.get("order_quantity", 0)),
                realized_demand=rnd.get("realized_demand", out.get("realized_demand", 0)),
                sales=out.get("sales", 0), unsold=out.get("unsold", 0),
                returns=out.get("returns", 0), leftovers=out.get("leftovers", 0),
                buyer_revenue=rnd.get("buyer_revenue", 0.0),
                buyer_cost=rnd.get("buyer_cost", 0.0),
                buyer_profit=rnd.get("buyer_profit", 0.0),
                supplier_revenue=rnd.get("supplier_revenue", 0.0),
                supplier_cost=rnd.get("supplier_cost", 0.0),
                supplier_profit=rnd.get("supplier_profit", 0.0),
                retail_revenue=out.get("retail_revenue", 0.0),
                salvage_revenue_buyer=out.get("salvage_revenue_buyer", 0.0),
                buyback_refund_buyer=out.get("buyback_refund_buyer", 0.0),
                wholesale_cost_buyer=out.get("wholesale_cost_buyer", 0.0),
                return_shipping_cost_buyer=out.get("return_shipping_cost_buyer", 0.0),
                wholesale_revenue_supplier=out.get("wholesale_revenue_supplier", 0.0),
                salvage_revenue_supplier=out.get("salvage_revenue_supplier", 0.0),
                production_cost_supplier=out.get("production_cost_supplier", 0.0),
                buyback_cost_supplier=out.get("buyback_cost_supplier", 0.0),
                return_handling_cost_supplier=out.get("return_handling_cost_supplier", 0.0),
                wholesale_price=rnd.get("wholesale_price", 0.0),
                buyback_price=rnd.get("buyback_price", 0.0),
                contract_length=rnd.get("contract_length", 0),
                remaining_rounds=rnd.get("remaining_rounds", 0),
                contract_type=rnd.get("contract_type", "buyback"),
            ))
            r_count += 1
        db.flush()

        # 3) chat_logs -> negotiations (+ messages)
        n_count = 0
        for rec in _read_jsonl(STORAGE / "chat_logs.jsonl"):
            sid = rec.get("session_id")
            account_id = rec.get("participant_id")
            _ensure_placeholder_session(db, sid, account_id, params)
            fc = rec.get("final_contract") or {}
            neg = Negotiation(
                session_id=sid,
                final_decision=rec.get("final_decision"),
                final_wholesale_price=fc.get("wholesale_price"),
                final_buyback_price=fc.get("buyback_price"),
                final_length=fc.get("length"),
                final_contract_type=fc.get("contract_type"),
                start_time=rec.get("start_time"),
                end_time=rec.get("end_time"),
            )
            for i, msg in enumerate(rec.get("chat_messages") or []):
                if not isinstance(msg, dict):
                    continue
                neg.messages.append(NegotiationMessage(
                    ordinal=i, account_id=account_id,
                    role=str(msg.get("role", "unknown")),
                    content=str(msg.get("content", "")), timestamp=msg.get("timestamp"),
                ))
            db.add(neg)
            n_count += 1

        db.commit()
        print(f"Imported {p_count} accounts, {r_count} rounds, {n_count} negotiations.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
