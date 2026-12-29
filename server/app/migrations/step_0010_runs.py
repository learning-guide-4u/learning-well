"""Add the runs of the assistants with their steps, the promises from meetings, and more about
each memory.

Going back removes the runs. The tasks that came from them stay. Memories that were merged or
dropped go to the trash, because the older release would use them again.
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"

ADDED = ("origin", "confidence", "proof", "said_at", "until", "state", "reason", "related",
         "settled")  # fmt: skip


def _record(column: str, is_key: bool = False) -> sa.Column[str]:
    """A link to a record. What hangs on it goes with it."""
    link = sa.ForeignKey("records.id", ondelete="CASCADE")
    return sa.Column(column, sa.String, link, primary_key=is_key, nullable=False)


def upgrade() -> None:
    op.create_table(
        "runs",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("kind", sa.String, nullable=False),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("problem", sa.String, nullable=False),
        sa.Column("key", sa.String, nullable=False),
        sa.Column("input", sa.JSON, nullable=False),
        sa.Column("settings", sa.JSON, nullable=False),
        sa.Column("result", sa.JSON),
        sa.Column("root_id", sa.String, nullable=False),
        sa.Column("parent_id", sa.String),
        sa.Column("from_step", sa.String, nullable=False),
        sa.Column("is_main", sa.Boolean, nullable=False),
        sa.Column("job_id", sa.String),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("finished_at", sa.String),
    )
    op.create_index("runs_by_kind", "runs", ["kind", "is_main", "created_at"])
    op.create_index("ix_runs_root_id", "runs", ["root_id"])
    op.create_table(
        "run_steps",
        sa.Column(
            "run_id",
            sa.String,
            sa.ForeignKey("runs.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("key", sa.String, primary_key=True),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("level", sa.Integer, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("tries", sa.Integer, nullable=False),
        sa.Column("problem", sa.String, nullable=False),
        sa.Column("is_temporary", sa.Boolean, nullable=False),
        sa.Column("is_copied", sa.Boolean, nullable=False),
        sa.Column("started_at", sa.String),
        sa.Column("ms", sa.Integer, nullable=False),
        sa.Column("cost", sa.Integer, nullable=False),
        sa.Column("model", sa.String, nullable=False),
        sa.Column("digest", sa.String, nullable=False),
        sa.Column("output", sa.JSON),
    )
    op.create_table(
        "promises",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("meeting_key", sa.String, nullable=False),
        sa.Column("meeting", sa.String, nullable=False),
        sa.Column("said_on", sa.String, nullable=False),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("owner", sa.String, nullable=False),
        sa.Column("lines", sa.JSON, nullable=False),
        sa.Column("quote", sa.String, nullable=False),
        _record("task_id"),
    )
    op.create_index("ix_promises_meeting_key", "promises", ["meeting_key"])
    op.create_index("ix_promises_task_id", "promises", ["task_id"])
    op.create_table(
        "memory_uses",
        _record("memory_id", is_key=True),
        sa.Column("assistant", sa.String, primary_key=True),
        sa.Column("times", sa.Integer, nullable=False),
        sa.Column("last_at", sa.String, nullable=False),
    )
    op.create_table(
        "learned_chats",
        _record("chat_id", is_key=True),
        sa.Column("until", sa.String, nullable=False),
    )
    op.create_table("forgotten", sa.Column("mark", sa.String, primary_key=True))


def downgrade() -> None:
    database = op.get_bind()
    tables = ("forgotten", "learned_chats", "memory_uses", "promises", "run_steps", "runs")
    for table in tables:
        op.drop_table(table)
    database.execute(sa.text("DELETE FROM jobs WHERE kind = 'run'"))
    # The older release does not know these purposes, but their costs must still count.
    database.execute(
        sa.text(
            "UPDATE model_calls SET purpose = 'documents' "
            "WHERE purpose IN ('meeting', 'slides', 'email', 'learn')"
        )
    )
    database.execute(
        sa.text(
            "UPDATE records SET deleted_at = updated_at WHERE kind = 'memory' "
            "AND deleted_at IS NULL AND content ->> 'state' IN ('merged', 'dropped')"
        )
    )
    for table in ("records", "versions"):
        found = database.execute(
            sa.text(
                f"SELECT id, content FROM {table} "
                "WHERE content ->> 'kind' = 'memory' AND content ->> 'format' = 3"
            )
        ).all()
        for row_id, text in found:
            content = {name: v for name, v in json.loads(text).items() if name not in ADDED}
            database.execute(
                sa.text(f"UPDATE {table} SET content = :content WHERE id = :id"),
                {"id": row_id, "content": json.dumps({**content, "format": 2})},
            )
