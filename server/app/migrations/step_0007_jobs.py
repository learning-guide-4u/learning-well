"""Add the jobs, the times of reminders and the uploads. A message got a state.

Going back removes the reminders, because the previous release does not know them. The backup
that is made first still has them.
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("kind", sa.String, nullable=False),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("priority", sa.String, nullable=False),
        sa.Column("rank", sa.Integer, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("due_at", sa.String, nullable=False),
        sa.Column("next_try_at", sa.String, nullable=False),
        sa.Column("tries", sa.Integer, nullable=False),
        sa.Column("done", sa.Integer, nullable=False),
        sa.Column("total", sa.Integer, nullable=False),
        sa.Column("note", sa.String, nullable=False),
        sa.Column("missed", sa.String, nullable=False),
        sa.Column("times", sa.Integer, nullable=False),
        sa.Column("seen", sa.Boolean, nullable=False),
        sa.Column("reminder_id", sa.String, sa.ForeignKey("records.id", ondelete="SET NULL")),
        sa.Column("key", sa.String, unique=True),
        sa.Column("content", sa.JSON, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("started_at", sa.String),
        sa.Column("finished_at", sa.String),
    )
    op.create_index("jobs_by_turn", "jobs", ["status", "rank"])
    op.create_index("ix_jobs_reminder_id", "jobs", ["reminder_id"])
    op.create_table(
        "schedules",
        sa.Column(
            "record_id",
            sa.String,
            sa.ForeignKey("records.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("rule", sa.String, nullable=False),
        sa.Column("zone", sa.String, nullable=False),
        sa.Column("next_at", sa.String),
        sa.Column("last_day", sa.String),
    )
    op.create_index("ix_schedules_next_at", "schedules", ["next_at"])
    op.create_table(
        "uploads",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("size", sa.Integer, nullable=False),
        sa.Column("stamp", sa.Integer, nullable=False),
        sa.Column("received", sa.Integer, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("note", sa.String, nullable=False),
        sa.Column("job_id", sa.String),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("updated_at", sa.String, nullable=False),
    )


def downgrade() -> None:
    database = op.get_bind()
    for table in ("uploads", "schedules", "jobs"):
        op.drop_table(table)
    database.execute(sa.text("DELETE FROM records WHERE kind = 'reminder'"))
    for table in ("records", "versions"):
        changed = sa.text(
            f"SELECT id, content FROM {table} "
            "WHERE content ->> 'kind' = 'message' AND content ->> 'format' = 2"
        )
        for row_id, text in database.execute(changed).all():
            content = json.loads(text)
            content.pop("state", None)
            database.execute(
                sa.text(f"UPDATE {table} SET content = :content WHERE id = :id"),
                {"id": row_id, "content": json.dumps({**content, "format": 1})},
            )
