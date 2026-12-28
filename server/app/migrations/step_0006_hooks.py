"""Add the scripts that are told about changes, and the messages for them."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.create_table(
        "hooks",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("name", sa.String, nullable=False, unique=True),
        sa.Column("changes", sa.JSON, nullable=False),
        sa.Column("command", sa.JSON, nullable=False),
    )
    op.create_table(
        "hook_messages",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column(
            "hook_id", sa.String, sa.ForeignKey("hooks.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "record_id",
            sa.String,
            sa.ForeignKey("records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("change", sa.String, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("tries", sa.Integer, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("next_try_at", sa.String, nullable=False),
        sa.Column("finished_at", sa.String),
        sa.Column("answer", sa.String, nullable=False),
        sa.Column("content", sa.JSON, nullable=False),
    )
    op.create_index("hook_messages_due", "hook_messages", ["status", "next_try_at"])
    op.create_index("ix_hook_messages_hook_id", "hook_messages", ["hook_id"])
    op.create_index("ix_hook_messages_record_id", "hook_messages", ["record_id"])


def downgrade() -> None:
    op.drop_table("hook_messages")
    op.drop_table("hooks")
