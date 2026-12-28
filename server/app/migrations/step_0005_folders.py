"""Add the folders that the user allows. Going back forgets the list, and never touches a file."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.create_table(
        "folders",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("path", sa.String, nullable=False, unique=True),
        sa.Column("can_write", sa.Boolean, nullable=False),
        sa.Column("added_at", sa.String, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("folders")
