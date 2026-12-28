"""The database tables.

Every kind of record is in one table. Its content is kept as JSON, in the form that records.py
defines and checks. The other columns repeat what is needed to find, sort and link records.
"""

from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class RecordRow(Base):
    """The current state of one record. All times are UTC text, so that they sort correctly."""

    __tablename__ = "records"
    __table_args__ = (
        Index("records_by_change", "kind", "deleted_at", "updated_at"),
        Index("records_by_time", "kind", "sort_time"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    version: Mapped[int]
    created_at: Mapped[str]
    updated_at: Mapped[str]
    deleted_at: Mapped[str | None]
    """When it went to the trash."""
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("records.id"), index=True)
    """The project of a task, or the conversation of a message."""
    sort_time: Mapped[str | None]
    """When a task is due or an event starts."""
    content: Mapped[dict[str, Any]] = mapped_column(JSON)


class FolderRow(Base):
    """A folder that the user allows Lumi to use."""

    __tablename__ = "folders"

    id: Mapped[str] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(unique=True)
    """The real path, after links were followed."""
    can_write: Mapped[bool]
    added_at: Mapped[str]


class HookRow(Base):
    """A local script that is told about changes."""

    __tablename__ = "hooks"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    changes: Mapped[list[str]] = mapped_column(JSON)
    command: Mapped[list[str]] = mapped_column(JSON)


class HookMessageRow(Base):
    """One message for one script. It goes with its record when that is removed for good."""

    __tablename__ = "hook_messages"
    __table_args__ = (Index("hook_messages_due", "status", "next_try_at"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    hook_id: Mapped[str] = mapped_column(ForeignKey("hooks.id", ondelete="CASCADE"), index=True)
    record_id: Mapped[str] = mapped_column(ForeignKey("records.id", ondelete="CASCADE"), index=True)
    change: Mapped[str]
    status: Mapped[str]
    tries: Mapped[int]
    created_at: Mapped[str]
    next_try_at: Mapped[str]
    finished_at: Mapped[str | None]
    answer: Mapped[str]
    content: Mapped[dict[str, Any]] = mapped_column(JSON)


class VersionRow(Base):
    """A full copy of one version of a record, including the current one."""

    __tablename__ = "versions"
    __table_args__ = (UniqueConstraint("record_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[str] = mapped_column(ForeignKey("records.id", ondelete="CASCADE"))
    version: Mapped[int]
    saved_at: Mapped[str]
    author: Mapped[str]
    remark: Mapped[str | None]
    """Why the version was made, such as "Restored version 5"."""
    save_id: Mapped[str | None] = mapped_column(unique=True)
    """Chosen by the caller for each save, so that a repeated save is recognised."""
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
