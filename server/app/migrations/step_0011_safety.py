"""Add what the assistants did or want to do, the log, hidden details, alerts and file access.

Going back removes all of it. What the assistants have changed stays.
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"


def _text(name: str, is_key: bool = False, nullable: bool = False) -> sa.Column[str]:
    return sa.Column(name, sa.String, primary_key=is_key, nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "operations",
        _text("id", is_key=True),
        _text("who"),
        sa.Column("chat_id", sa.String, sa.ForeignKey("records.id", ondelete="CASCADE")),
        *map(_text, ("source_id", "asked", "rule", "why", "status", "title", "detail")),
        sa.Column("lines", sa.JSON, nullable=False),
        sa.Column("content", sa.JSON, nullable=False),
        sa.Column("made", sa.JSON, nullable=False),
        _text("problem"),
        _text("record_id", nullable=True),
        _text("created_at"),
        _text("expires_at", nullable=True),
        _text("decided_at", nullable=True),
    )
    op.create_index("operations_by_status", "operations", ["status", "created_at"])
    op.create_index("ix_operations_chat_id", "operations", ["chat_id"])
    op.create_index("ix_operations_record_id", "operations", ["record_id"])
    op.create_table(
        "audit",
        sa.Column("number", sa.Integer, primary_key=True),
        *map(_text, ("at", "who", "deed", "decision", "rule")),
        _text("words", nullable=True),
        _text("salt", nullable=True),
        _text("mark"),
        _text("seal"),
        _text("record_id", nullable=True),
        _text("chat_id", nullable=True),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_audit_record_id", "audit", ["record_id"])
    op.create_index("ix_audit_chat_id", "audit", ["chat_id"])
    op.create_table(
        "hidden",
        _text("scope", is_key=True),
        _text("label", is_key=True),
        *map(_text, ("kind", "value", "key")),
    )
    op.create_table(
        "alerts",
        _text("id", is_key=True),
        *map(_text, ("kind", "title", "detail", "created_at")),
        _text("seen_at", nullable=True),
    )
    op.create_table(
        "file_access",
        _text("day", is_key=True),
        _text("who", is_key=True),
        sa.Column("files", sa.Integer, nullable=False),
        sa.Column("blocked", sa.Integer, nullable=False),
    )


def downgrade() -> None:
    for table in ("file_access", "alerts", "hidden", "audit", "operations"):
        op.drop_table(table)
