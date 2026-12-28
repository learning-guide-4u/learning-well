"""Keep the search up to date by itself, and add what was saved before.

The database adds each new version to the search and removes each deleted one. No code can forget
it, and a record and its search entry are always saved together.
"""

from alembic import op

revision = "0003"
down_revision = "0002"

# The words of a note include its tags, so that a note can be found by them.
WORDS = """
    coalesce({row}.content ->> 'title', ''),
    coalesce({row}.content ->> 'text', {row}.content ->> 'notes', '') || coalesce(
        (SELECT char(10) || group_concat(value, ' ') FROM json_each({row}.content, '$.tags')), ''
    )
"""
SEARCHED = "{row}.content ->> 'kind' IN ('note', 'task', 'message')"


def upgrade() -> None:
    # Overwrite deleted words in the search too.
    op.execute("INSERT INTO search (search, rank) VALUES ('secure-delete', 1)")
    op.execute(
        "INSERT INTO search (rowid, title, text) "
        f"SELECT v.id, {WORDS.format(row='v')} FROM versions v WHERE {SEARCHED.format(row='v')}"
    )
    op.execute(
        f"CREATE TRIGGER search_add AFTER INSERT ON versions WHEN {SEARCHED.format(row='new')} "
        "BEGIN INSERT INTO search (rowid, title, text) "
        f"VALUES (new.id, {WORDS.format(row='new')}); END"
    )
    op.execute(
        "CREATE TRIGGER search_remove AFTER DELETE ON versions "
        "BEGIN DELETE FROM search WHERE rowid = old.id; END"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER search_add")
    op.execute("DROP TRIGGER search_remove")
    op.execute("DELETE FROM search")
