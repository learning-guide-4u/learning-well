"""Add the tests of the assistants, their scores, and the test questions for own assistants.

Going back removes these. The cost of the tests stays, but counts as a check of a model.
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"


def _text(name: str, is_key: bool = False, can_miss: bool = False) -> sa.Column[str]:
    return sa.Column(name, sa.String, primary_key=is_key, nullable=can_miss)


def upgrade() -> None:
    op.create_table(
        "quality_tests",
        _text("id", is_key=True),
        *map(_text, ("kind", "status", "problem")),
        sa.Column("content", sa.JSON, nullable=False),
        _text("job_id", can_miss=True),
        _text("created_at"),
        _text("finished_at", can_miss=True),
    )
    op.create_index("ix_quality_tests_created_at", "quality_tests", ["created_at"])
    op.create_table(
        "scores",
        sa.Column(
            "test_id",
            sa.String,
            sa.ForeignKey("quality_tests.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        _text("side", is_key=True),
        _text("case_id", is_key=True),
        sa.Column("number", sa.Integer, primary_key=True),
        _text("category"),
        sa.Column("score", sa.Double, nullable=False),
        sa.Column("detail", sa.JSON, nullable=False),
        sa.Column("cost", sa.Integer, nullable=False),
        sa.Column("ms", sa.Integer, nullable=False),
    )
    op.create_table(
        "cases",
        _text("id", is_key=True),
        _text("assistant"),
        sa.Column("content", sa.JSON, nullable=False),
        sa.Column("is_on", sa.Boolean, nullable=False),
        _text("created_at"),
    )
    op.create_index("ix_cases_assistant", "cases", ["assistant"])


def downgrade() -> None:
    op.drop_table("cases")
    op.drop_table("scores")
    op.drop_table("quality_tests")
    for query in (
        "DELETE FROM jobs WHERE kind = 'test'",
        "UPDATE model_calls SET purpose = 'check' WHERE purpose IN ('test', 'judge')",
    ):
        op.get_bind().execute(sa.text(query))
