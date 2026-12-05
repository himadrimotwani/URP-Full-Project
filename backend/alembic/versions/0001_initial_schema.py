"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-23

Creates all tables for the URP database migration: accounts, game_sessions,
round_results, negotiations, negotiation_messages, economic_config,
negotiation_config, config_audit, event_logs.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# JSONB on Postgres, JSON elsewhere — matches app.db.base.JSONType.
def _json():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _dt():
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("student_id", sa.String(64), nullable=True),
        sa.Column("section", sa.String(64), nullable=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("created_at", _dt(), nullable=False),
        sa.UniqueConstraint("email", name="uq_accounts_email"),
        sa.UniqueConstraint("student_id", name="uq_accounts_student_id"),
    )

    op.create_table(
        "game_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("accounts.id"), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("round_number", sa.Integer, nullable=False),
        sa.Column("total_rounds", sa.Integer, nullable=False),
        sa.Column("demand_method", sa.String(16), nullable=False),
        sa.Column("personality", sa.String(32), nullable=True),
        sa.Column("cumulative_buyer_profit", sa.Float, nullable=False),
        sa.Column("cumulative_supplier_profit", sa.Float, nullable=False),
        sa.Column("total_demand", sa.Integer, nullable=False),
        sa.Column("total_sales", sa.Integer, nullable=False),
        sa.Column("total_returns", sa.Integer, nullable=False),
        sa.Column("total_leftovers", sa.Integer, nullable=False),
        sa.Column("initial_contract_type", sa.String(32), nullable=True),
        sa.Column("ended_early", sa.Boolean, nullable=False),
        sa.Column("contract_wholesale_price", sa.Float, nullable=False),
        sa.Column("contract_buyback_price", sa.Float, nullable=False),
        sa.Column("contract_length", sa.Integer, nullable=False),
        sa.Column("contract_remaining_rounds", sa.Integer, nullable=False),
        sa.Column("contract_type", sa.String(32), nullable=False),
        sa.Column("econ_retail_price", sa.Float, nullable=False),
        sa.Column("econ_buyer_salvage_value", sa.Float, nullable=False),
        sa.Column("econ_supplier_salvage_value", sa.Float, nullable=False),
        sa.Column("econ_supplier_cost", sa.Float, nullable=False),
        sa.Column("econ_return_shipping_buyer", sa.Float, nullable=False),
        sa.Column("econ_return_handling_supplier", sa.Float, nullable=False),
        sa.Column("negotiation_config_snapshot", _json(), nullable=False),
        sa.Column("historical_demands", _json(), nullable=False),
        sa.Column("negotiation_offer_version", sa.Integer, nullable=False),
        sa.Column("negotiation_draft_contract", _json(), nullable=True),
        sa.Column("negotiation_chat_history", _json(), nullable=False),
        sa.Column("current_negotiation_start_time", sa.String(64), nullable=True),
        sa.Column("created_at", _dt(), nullable=False),
        sa.Column("updated_at", _dt(), nullable=False),
    )
    op.create_index("ix_game_sessions_account_id", "game_sessions", ["account_id"])

    op.create_table(
        "round_results",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("game_sessions.id"), nullable=False),
        sa.Column("round_index", sa.Integer, nullable=False),
        sa.Column("order_quantity", sa.Integer, nullable=False),
        sa.Column("realized_demand", sa.Integer, nullable=False),
        sa.Column("sales", sa.Integer, nullable=False),
        sa.Column("unsold", sa.Integer, nullable=False),
        sa.Column("returns", sa.Integer, nullable=False),
        sa.Column("leftovers", sa.Integer, nullable=False),
        sa.Column("buyer_revenue", sa.Float, nullable=False),
        sa.Column("buyer_cost", sa.Float, nullable=False),
        sa.Column("buyer_profit", sa.Float, nullable=False),
        sa.Column("supplier_revenue", sa.Float, nullable=False),
        sa.Column("supplier_cost", sa.Float, nullable=False),
        sa.Column("supplier_profit", sa.Float, nullable=False),
        sa.Column("retail_revenue", sa.Float, nullable=False),
        sa.Column("salvage_revenue_buyer", sa.Float, nullable=False),
        sa.Column("buyback_refund_buyer", sa.Float, nullable=False),
        sa.Column("wholesale_cost_buyer", sa.Float, nullable=False),
        sa.Column("return_shipping_cost_buyer", sa.Float, nullable=False),
        sa.Column("wholesale_revenue_supplier", sa.Float, nullable=False),
        sa.Column("salvage_revenue_supplier", sa.Float, nullable=False),
        sa.Column("production_cost_supplier", sa.Float, nullable=False),
        sa.Column("buyback_cost_supplier", sa.Float, nullable=False),
        sa.Column("return_handling_cost_supplier", sa.Float, nullable=False),
        sa.Column("wholesale_price", sa.Float, nullable=False),
        sa.Column("buyback_price", sa.Float, nullable=False),
        sa.Column("contract_length", sa.Integer, nullable=False),
        sa.Column("remaining_rounds", sa.Integer, nullable=False),
        sa.Column("contract_type", sa.String(32), nullable=False),
        sa.Column("logged_at", _dt(), nullable=False),
    )
    op.create_index("ix_round_results_session_id", "round_results", ["session_id"])

    op.create_table(
        "negotiations",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("game_sessions.id"), nullable=False),
        sa.Column("final_decision", sa.String(16), nullable=True),
        sa.Column("final_wholesale_price", sa.Float, nullable=True),
        sa.Column("final_buyback_price", sa.Float, nullable=True),
        sa.Column("final_length", sa.Integer, nullable=True),
        sa.Column("final_contract_type", sa.String(32), nullable=True),
        sa.Column("start_time", sa.String(64), nullable=True),
        sa.Column("end_time", sa.String(64), nullable=True),
        sa.Column("logged_at", _dt(), nullable=False),
    )
    op.create_index("ix_negotiations_session_id", "negotiations", ["session_id"])

    op.create_table(
        "negotiation_messages",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("negotiation_id", sa.Integer, sa.ForeignKey("negotiations.id"), nullable=False),
        sa.Column("ordinal", sa.Integer, nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("timestamp", sa.String(64), nullable=True),
    )
    op.create_index("ix_negotiation_messages_negotiation_id", "negotiation_messages", ["negotiation_id"])

    op.create_table(
        "economic_config",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("retail_price", sa.Float, nullable=False),
        sa.Column("buyer_salvage_value", sa.Float, nullable=False),
        sa.Column("supplier_salvage_value", sa.Float, nullable=False),
        sa.Column("supplier_cost", sa.Float, nullable=False),
        sa.Column("return_shipping_buyer", sa.Float, nullable=False),
        sa.Column("return_handling_supplier", sa.Float, nullable=False),
        sa.Column("default_demand_history", _json(), nullable=False),
        sa.Column("updated_at", _dt(), nullable=False),
    )

    op.create_table(
        "negotiation_config",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("contract_types_available", _json(), nullable=False),
        sa.Column("length_min", sa.Integer, nullable=False),
        sa.Column("length_max", sa.Integer, nullable=False),
        sa.Column("system_prompt_template", sa.Text, nullable=False),
        sa.Column("example_dialog", _json(), nullable=False),
        sa.Column("updated_at", _dt(), nullable=False),
    )

    op.create_table(
        "config_audit",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("changed_by", sa.String(36), sa.ForeignKey("accounts.id"), nullable=True),
        sa.Column("changed_at", _dt(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("old_value", _json(), nullable=True),
        sa.Column("new_value", _json(), nullable=True),
    )

    op.create_table(
        "event_logs",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("ts", _dt(), nullable=False),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("accounts.id"), nullable=True),
        sa.Column("session_id", sa.String(36), nullable=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("payload", _json(), nullable=True),
    )
    op.create_index("ix_event_logs_ts", "event_logs", ["ts"])
    op.create_index("ix_event_logs_account_id", "event_logs", ["account_id"])
    op.create_index("ix_event_logs_session_id", "event_logs", ["session_id"])
    op.create_index("ix_event_logs_event_type", "event_logs", ["event_type"])


def downgrade() -> None:
    op.drop_table("event_logs")
    op.drop_table("config_audit")
    op.drop_table("negotiation_config")
    op.drop_table("economic_config")
    op.drop_table("negotiation_messages")
    op.drop_table("negotiations")
    op.drop_table("round_results")
    op.drop_table("game_sessions")
    op.drop_table("accounts")
