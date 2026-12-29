"""Add the models, the record of each call, and what the assistants add to chats and memories.

Going back removes the costs. The backup that is made first still has them.
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"

# What each kind got in this step, and its format before.
ADDED = {
    "message": (2, ("assistant", "actions", "problem")),
    "conversation": (1, ("summary", "summary_until")),
    "memory": (1, ("assistant",)),
}


def upgrade() -> None:
    op.create_table(
        "models",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("input_price", sa.Integer, nullable=False),
        sa.Column("output_price", sa.Integer, nullable=False),
        sa.Column("cached_price", sa.Integer),
        sa.Column("context", sa.Integer, nullable=False),
        sa.Column("is_on", sa.Boolean, nullable=False),
    )
    op.create_table(
        "model_calls",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("request_id", sa.String, nullable=False),
        sa.Column("reply_id", sa.String),
        sa.Column("purpose", sa.String, nullable=False),
        sa.Column("assistant", sa.String, nullable=False),
        sa.Column("instructions", sa.String, nullable=False),
        sa.Column("model", sa.String, nullable=False),
        sa.Column("result", sa.String, nullable=False),
        sa.Column("detail", sa.String, nullable=False),
        sa.Column("started_at", sa.String, nullable=False),
        sa.Column("ms", sa.Integer, nullable=False),
        sa.Column("messages", sa.Integer, nullable=False),
        sa.Column("input_tokens", sa.Integer, nullable=False),
        sa.Column("cached_tokens", sa.Integer, nullable=False),
        sa.Column("output_tokens", sa.Integer, nullable=False),
        sa.Column("is_estimate", sa.Boolean, nullable=False),
        sa.Column("cost", sa.Integer, nullable=False),
    )
    op.create_index("model_calls_by_time", "model_calls", ["started_at"])
    op.create_index("ix_model_calls_request_id", "model_calls", ["request_id"])
    op.create_index("ix_model_calls_reply_id", "model_calls", ["reply_id"])
    op.create_table(
        "model_texts",
        sa.Column(
            "call_id",
            sa.String,
            sa.ForeignKey("model_calls.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("conversation_id", sa.String, sa.ForeignKey("records.id", ondelete="CASCADE")),
        sa.Column("content", sa.LargeBinary, nullable=False),
    )
    op.create_index("ix_model_texts_conversation_id", "model_texts", ["conversation_id"])


def downgrade() -> None:
    database = op.get_bind()
    for table in ("model_texts", "model_calls", "models"):
        op.drop_table(table)
    for table in ("records", "versions"):
        for kind, (old_format, names) in ADDED.items():
            changed = sa.text(
                f"SELECT id, content FROM {table} "
                "WHERE content ->> 'kind' = :kind AND content ->> 'format' = :format"
            )
            found = database.execute(changed, {"kind": kind, "format": old_format + 1}).all()
            for row_id, text in found:
                content = {n: v for n, v in json.loads(text).items() if n not in names}
                database.execute(
                    sa.text(f"UPDATE {table} SET content = :content WHERE id = :id"),
                    {"id": row_id, "content": json.dumps({**content, "format": old_format})},
                )
