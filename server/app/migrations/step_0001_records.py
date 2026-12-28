"""Create the tables for records, their versions and the search.

A step never changes after a release, because databases that already used it would then differ.
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "records",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("kind", sa.String, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("updated_at", sa.String, nullable=False),
        sa.Column("deleted_at", sa.String),
        sa.Column("parent_id", sa.String, sa.ForeignKey("records.id")),
        sa.Column("sort_time", sa.String),
        sa.Column("content", sa.JSON, nullable=False),
    )
    op.create_index("records_by_change", "records", ["kind", "deleted_at", "updated_at"])
    op.create_index("records_by_time", "records", ["kind", "sort_time"])
    op.create_index("ix_records_parent_id", "records", ["parent_id"])
    op.create_table(
        "versions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "record_id",
            sa.String,
            sa.ForeignKey("records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("saved_at", sa.String, nullable=False),
        sa.Column("author", sa.String, nullable=False),
        sa.Column("remark", sa.String),
        sa.Column("save_id", sa.String, unique=True),
        sa.Column("content", sa.JSON, nullable=False),
        sa.UniqueConstraint("record_id", "version"),
    )
    # One row for each version, with the same number as in "versions". The text is split into words
    # in any script, and accents are ignored, so "cafe" finds "Café".
    op.execute(
        "CREATE VIRTUAL TABLE search USING fts5("
        "title, text, tokenize=\"unicode61 remove_diacritics 2 categories 'L* N* Co Mn Mc'\")"
    )


def downgrade() -> None:
    for table in ("search", "versions", "records"):
        op.drop_table(table)
