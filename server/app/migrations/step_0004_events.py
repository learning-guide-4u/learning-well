"""Events got a place, a project, a repeat and more.

Going forward needs no change, because an event of the old form still loads and is saved in the new
form with its next change. Going back removes what the previous release cannot read, so a repeating
event keeps only its first time.
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"

NEW_FIELDS = ("location", "attendees", "project_id", "notes", "repeat", "exceptions")


def upgrade() -> None:
    pass


def downgrade() -> None:
    database = op.get_bind()
    for table in ("records", "versions"):
        for row_id, text in database.execute(sa.text(f"SELECT id, content FROM {table}")).all():
            content = json.loads(text)
            if content["kind"] == "event" and content["format"] == 2:
                for name in NEW_FIELDS:
                    content.pop(name, None)
                database.execute(
                    sa.text(f"UPDATE {table} SET content = :content WHERE id = :id"),
                    {"id": row_id, "content": json.dumps({**content, "format": 1})},
                )
    database.execute(sa.text("UPDATE records SET parent_id = NULL WHERE kind = 'event'"))
