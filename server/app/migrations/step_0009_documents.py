"""Add the indexed folders, the contradictions, and the questions that measure the search.

The passages themselves are in the index, which is a file of its own. Going back leaves that file
where it is. The older release does not use it.
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.create_table(
        "indexed_folders",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("path", sa.String, nullable=False, unique=True),
        sa.Column("added_at", sa.String, nullable=False),
    )
    op.create_table(
        "contradictions",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("key", sa.String, nullable=False, unique=True),
        sa.Column("topic", sa.String, nullable=False),
        sa.Column("sides", sa.JSON, nullable=False),
        sa.Column("found_by", sa.String, nullable=False),
        sa.Column("found_at", sa.String, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("choice", sa.Integer),
    )
    op.create_table(
        "questions",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("question", sa.String, nullable=False),
        sa.Column("file", sa.String, nullable=False),
        sa.Column("text", sa.String, nullable=False),
        sa.Column("added_at", sa.String, nullable=False),
    )
    op.create_table(
        "quality_runs",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("made_at", sa.String, nullable=False),
        sa.Column("method", sa.String, nullable=False),
        sa.Column("results", sa.JSON, nullable=False),
    )


def downgrade() -> None:
    database = op.get_bind()
    for table in ("quality_runs", "questions", "contradictions", "indexed_folders"):
        op.drop_table(table)
    database.execute(sa.text("DELETE FROM jobs WHERE kind = 'index'"))
    # The older release knows only its four assistants, so the general one takes their place.
    for table in ("records", "versions"):
        rows = database.execute(
            sa.text(
                f"SELECT id, content FROM {table} "
                "WHERE content ->> 'assistant' IN ('documents', 'research', 'tables')"
            )
        ).all()
        for row_id, text in rows:
            database.execute(
                sa.text(f"UPDATE {table} SET content = :content WHERE id = :id"),
                {"id": row_id, "content": json.dumps({**json.loads(text), "assistant": "general"})},
            )
