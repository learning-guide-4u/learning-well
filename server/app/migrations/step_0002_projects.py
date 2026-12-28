"""Turn the project names inside tasks into project records.

Before this step a task held the name of its project, such as "Alpha". Now it holds the id of a
project record, so a project can be renamed or deleted in one place. The old versions of tasks
change too, so that they can still be restored.
"""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid5

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"

# The id is worked out from the name, so the same name always leads to the same project. This number
# must stay the same as in records.py.
PROJECT_IDS = UUID("5f0c1f0e-6d0a-4d8e-9b0f-2a4c7e5d1b36")


def upgrade() -> None:
    names: dict[str, str] = {}

    def to_id(content: dict[str, Any]) -> str | None:
        name = content.pop("project", None)
        project_id = str(uuid5(PROJECT_IDS, name.strip().casefold())) if name else None
        if project_id:
            names.setdefault(project_id, name.strip())
        content.update(format=2, project_id=project_id)
        return project_id

    parents = _change_tasks(from_format=1, change=to_id)
    now = datetime.now(UTC).isoformat(timespec="microseconds")
    for project_id, name in names.items():
        project = {
            "format": 1,
            "id": project_id,
            "version": 1,
            "created_at": now,
            "updated_at": now,
            "kind": "project",
            "title": name,
        }
        values = {"id": project_id, "now": now, "content": json.dumps(project)}
        _run(
            "INSERT INTO records (id, kind, version, created_at, updated_at, content) "
            "VALUES (:id, 'project', 1, :now, :now, :content)",
            **values,
        )
        _run(
            "INSERT INTO versions (record_id, version, saved_at, author, content) "
            "VALUES (:id, 1, :now, 'assistant', :content)",
            **values,
        )
    for task_id, project_id in parents.items():
        _run("UPDATE records SET parent_id = :parent WHERE id = :id", id=task_id, parent=project_id)


def downgrade() -> None:
    found = _run("SELECT id, content FROM records WHERE kind = 'project'")
    names = {project_id: json.loads(content)["title"] for project_id, content in found}

    def to_name(content: dict[str, Any]) -> None:
        name = names.get(content.pop("project_id", None))
        content.update(format=1, project=name)

    _change_tasks(from_format=2, change=to_name)
    _run("UPDATE records SET parent_id = NULL WHERE kind = 'task'")
    _run("DELETE FROM records WHERE kind = 'project'")


def _change_tasks(from_format: int, change: Any) -> dict[str, Any]:
    """Change every task and its old versions. Return what `change` returned for each task."""
    results: dict[str, Any] = {}
    for table in ("records", "versions"):
        for row_id, text in _run(f"SELECT id, content FROM {table}").all():
            content = json.loads(text)
            if content["kind"] == "task" and content["format"] == from_format:
                result = change(content)
                if table == "records":
                    results[row_id] = result
                _run(
                    f"UPDATE {table} SET content = :content WHERE id = :id",
                    id=row_id,
                    content=json.dumps(content),
                )
    return results


def _run(sql: str, **values: Any) -> Any:
    return op.get_bind().execute(sa.text(sql), values)
