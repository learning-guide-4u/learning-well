"""Add what Lumi learns from corrections, the plug-ins and tool servers, and the state of triggers.

Going back removes these, and the runs of workflows. Workflows and own assistants go too, because
the older release cannot read them. What the workflows have changed stays.
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"


def _text(name: str, is_key: bool = False) -> sa.Column[str]:
    return sa.Column(name, sa.String, primary_key=is_key, nullable=False)


def upgrade() -> None:
    op.create_table(
        "corrections",
        _text("id", is_key=True),
        *map(_text, ("words", "wrong", "assistant", "created_at")),
    )
    op.create_table(
        "tools",
        _text("id", is_key=True),
        *map(_text, ("kind", "title", "about", "mode")),
        sa.Column("source", sa.JSON, nullable=False),
        sa.Column("is_on", sa.Boolean, nullable=False),
        _text("code"),
        sa.Column("tools", sa.JSON, nullable=False),
        _text("problem"),
        _text("added_at"),
    )
    op.create_table(
        "triggers",
        sa.Column(
            "workflow_id",
            sa.String,
            sa.ForeignKey("records.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        _text("trigger_id", is_key=True),
        sa.Column("state", sa.JSON, nullable=False),
    )
    op.create_index("runs_by_status", "runs", ["kind", "status"])


def downgrade() -> None:
    database = op.get_bind()
    op.drop_index("runs_by_status", "runs")
    for table in ("triggers", "tools", "corrections"):
        op.drop_table(table)
    for query in (
        "DELETE FROM runs WHERE kind = 'workflow'",
        "DELETE FROM jobs WHERE kind = 'workflow'",
        "DELETE FROM hooks WHERE name = 'Workflows of Lumi'",
        "DELETE FROM records WHERE kind IN ('workflow', 'assistant')",
        "UPDATE model_calls SET purpose = 'reply' WHERE purpose IN ('route', 'workflow')",
    ):
        database.execute(sa.text(query))
    # The older release knows neither the own assistants nor the choice of Lumi.
    for table in ("records", "versions"):
        rows = database.execute(
            sa.text(
                f"SELECT id, content FROM {table} WHERE content ->> 'kind' IN ('message', 'memory')"
            )
        ).all()
        for row_id, text in rows:
            content = json.loads(text)
            if content["kind"] == "message" and content["format"] == 4:
                content["format"] = 3
                content.pop("routes", None)
            if content.get("assistant") == "auto" or content.get("assistant", "").startswith(
                "own:"
            ):
                content["assistant"] = "personal" if content["kind"] == "message" else ""
            if content != json.loads(text):
                database.execute(
                    sa.text(f"UPDATE {table} SET content = :content WHERE id = :id"),
                    {"id": row_id, "content": json.dumps(content)},
                )
