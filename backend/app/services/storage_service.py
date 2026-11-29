"""
Instructor-facing record queries and CSV exports, backed by the database.

This module used to append JSONL files; records now live in the `accounts`,
`round_results`, `negotiations` and `negotiation_messages` tables. Writing of
records happens in app.db.repositories (record_round / record_negotiation);
this module only reads and exports for instructors.
"""

from __future__ import annotations

import csv
import json
from io import StringIO
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Account, GameSession, Negotiation, RoundResult


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return value.isoformat()
    except AttributeError:
        return str(value)


def _participant_fields(account: Account | None) -> dict[str, Any]:
    if account is None:
        return {"name": None, "email": None, "student_id": None, "section": None}
    return {
        "name": account.name,
        "email": account.email,
        "student_id": account.student_id,
        "section": account.section,
    }


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------
def list_participant_records(db: Session) -> list[dict[str, Any]]:
    accounts = db.execute(select(Account).order_by(Account.created_at)).scalars().all()
    return [{
        "participant_id": a.id,
        "name": a.name,
        "email": a.email,
        "student_id": a.student_id,
        "section": a.section,
        "role": a.role,
        "created_at": _iso(a.created_at),
    } for a in accounts]


def list_round_records(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(
        select(RoundResult, GameSession, Account)
        .join(GameSession, RoundResult.session_id == GameSession.id)
        .outerjoin(Account, GameSession.account_id == Account.id)
        .order_by(RoundResult.logged_at)
    ).all()
    records = []
    for r, _session, account in rows:
        records.append({
            "logged_at": _iso(r.logged_at),
            "participant_id": account.id if account else None,
            "participant": _participant_fields(account),
            "session_id": r.session_id,
            "round_index": r.round_index,
            "order_quantity": r.order_quantity,
            "realized_demand": r.realized_demand,
            "sales": r.sales,
            "returns": r.returns,
            "leftovers": r.leftovers,
            "buyer_revenue": r.buyer_revenue,
            "buyer_cost": r.buyer_cost,
            "buyer_profit": r.buyer_profit,
            "supplier_revenue": r.supplier_revenue,
            "supplier_cost": r.supplier_cost,
            "supplier_profit": r.supplier_profit,
            "wholesale_price": r.wholesale_price,
            "buyback_price": r.buyback_price,
            "contract_length": r.contract_length,
            "remaining_rounds": r.remaining_rounds,
            "contract_type": r.contract_type,
        })
    return records


def list_chat_log_records(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Negotiation, GameSession, Account)
        .join(GameSession, Negotiation.session_id == GameSession.id)
        .outerjoin(Account, GameSession.account_id == Account.id)
        .order_by(Negotiation.logged_at)
    ).all()
    records = []
    for neg, _session, account in rows:
        messages = [{"role": m.role, "content": m.content} for m in neg.messages]
        records.append({
            "logged_at": _iso(neg.logged_at),
            "participant_id": account.id if account else None,
            "participant": _participant_fields(account),
            "session_id": neg.session_id,
            "final_decision": neg.final_decision,
            "start_time": neg.start_time,
            "end_time": neg.end_time,
            "chat_messages": messages,
            "final_contract": {
                "wholesale_price": neg.final_wholesale_price,
                "buyback_price": neg.final_buyback_price,
                "length": neg.final_length,
                "contract_type": neg.final_contract_type,
            } if neg.final_wholesale_price is not None else None,
        })
    return records


def get_records_summary(db: Session, limit: int = 25) -> dict[str, Any]:
    participants = list_participant_records(db)
    rounds = list_round_records(db)
    return {
        "participant_count": len(participants),
        "round_count": len(rounds),
        "participants": participants[-limit:],
        "rounds": rounds[-limit:],
    }


# ---------------------------------------------------------------------------
# CSV exports
# ---------------------------------------------------------------------------
def _csv_response(rows: list[dict[str, Any]], fields: list[str]) -> str:
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return output.getvalue()


def participants_csv(db: Session) -> str:
    return _csv_response(
        list_participant_records(db),
        ["participant_id", "name", "email", "student_id", "section", "role", "created_at"],
    )


def rounds_csv(db: Session) -> str:
    rows = []
    for record in list_round_records(db):
        participant = record.get("participant") or {}
        rows.append({
            "logged_at": record.get("logged_at"),
            "participant_id": record.get("participant_id"),
            "name": participant.get("name"),
            "email": participant.get("email"),
            "student_id": participant.get("student_id"),
            "section": participant.get("section"),
            "session_id": record.get("session_id"),
            "round_index": record.get("round_index"),
            "order_quantity": record.get("order_quantity"),
            "realized_demand": record.get("realized_demand"),
            "sales": record.get("sales"),
            "returns": record.get("returns"),
            "leftovers": record.get("leftovers"),
            "buyer_revenue": record.get("buyer_revenue"),
            "buyer_cost": record.get("buyer_cost"),
            "buyer_profit": record.get("buyer_profit"),
            "supplier_revenue": record.get("supplier_revenue"),
            "supplier_cost": record.get("supplier_cost"),
            "supplier_profit": record.get("supplier_profit"),
            "wholesale_price": record.get("wholesale_price"),
            "buyback_price": record.get("buyback_price"),
            "contract_length": record.get("contract_length"),
            "remaining_rounds": record.get("remaining_rounds"),
            "contract_type": record.get("contract_type"),
        })
    return _csv_response(
        rows,
        [
            "logged_at", "participant_id", "name", "email", "student_id", "section",
            "session_id", "round_index", "order_quantity", "realized_demand", "sales",
            "returns", "leftovers", "buyer_revenue", "buyer_cost", "buyer_profit",
            "supplier_revenue", "supplier_cost", "supplier_profit", "wholesale_price",
            "buyback_price", "contract_length", "remaining_rounds", "contract_type",
        ],
    )


def chat_logs_csv(db: Session) -> str:
    rows = []
    for record in list_chat_log_records(db):
        participant = record.get("participant") or {}
        final_contract = record.get("final_contract") or {}
        chat_messages = record.get("chat_messages") or []
        transcript = "\n".join(
            f"{msg.get('role', 'unknown')}: {msg.get('content', '')}"
            for msg in chat_messages
            if isinstance(msg, dict)
        )
        rows.append({
            "logged_at": record.get("logged_at"),
            "participant_id": record.get("participant_id"),
            "name": participant.get("name"),
            "email": participant.get("email"),
            "student_id": participant.get("student_id"),
            "section": participant.get("section"),
            "session_id": record.get("session_id"),
            "final_decision": record.get("final_decision"),
            "start_time": record.get("start_time"),
            "end_time": record.get("end_time"),
            "wholesale_price": final_contract.get("wholesale_price"),
            "buyback_price": final_contract.get("buyback_price"),
            "contract_length": final_contract.get("length"),
            "contract_type": final_contract.get("contract_type"),
            "chat_transcript": transcript,
            "chat_messages_json": json.dumps(chat_messages),
        })
    return _csv_response(
        rows,
        [
            "logged_at", "participant_id", "name", "email", "student_id", "section",
            "session_id", "final_decision", "start_time", "end_time",
            "wholesale_price", "buyback_price", "contract_length", "contract_type",
            "chat_transcript", "chat_messages_json",
        ],
    )
