"""add account_id to negotiation_messages

Revision ID: 0002_neg_msg_account
Revises: 0001_initial
Create Date: 2026-11-29

Adds a denormalized `account_id` to `negotiation_messages` so every message
directly carries the learner whose game session it belongs to, and backfills
existing rows from negotiations -> game_sessions.account_id.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_neg_msg_account"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "negotiation_messages",
        sa.Column("account_id", sa.String(36), sa.ForeignKey("accounts.id"), nullable=True),
    )
    op.create_index(
        "ix_negotiation_messages_account_id", "negotiation_messages", ["account_id"]
    )

    # Backfill existing rows: message -> negotiation -> session -> account.
    op.execute(
        """
        UPDATE negotiation_messages AS m
        SET account_id = s.account_id
        FROM negotiations AS n, game_sessions AS s
        WHERE m.negotiation_id = n.id
          AND n.session_id = s.id
          AND s.account_id IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_index("ix_negotiation_messages_account_id", table_name="negotiation_messages")
    op.drop_column("negotiation_messages", "account_id")
