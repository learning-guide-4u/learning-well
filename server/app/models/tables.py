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


class JobRow(Base):
    """One piece of work in the background, waiting, under way or finished."""

    __tablename__ = "jobs"
    __table_args__ = (Index("jobs_by_turn", "status", "rank"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    title: Mapped[str]
    priority: Mapped[str]
    rank: Mapped[int]
    """The lowest number goes first. It is made from the time and the priority."""
    status: Mapped[str]
    due_at: Mapped[str]
    next_try_at: Mapped[str]
    tries: Mapped[int]
    done: Mapped[int]
    total: Mapped[int]
    """How many parts there are, or 0 if nobody knows yet."""
    note: Mapped[str]
    """What it is doing, what came out, or why it failed."""
    missed: Mapped[str]
    """Empty, or what happened because Lumi was off: late, merged or dropped."""
    times: Mapped[int]
    """How many times of a reminder this one job stands for."""
    seen: Mapped[bool]
    reminder_id: Mapped[str | None] = mapped_column(
        ForeignKey("records.id", ondelete="SET NULL"), index=True
    )
    key: Mapped[str | None] = mapped_column(unique=True)
    """Names the reason for the job, so that the same reason never makes two."""
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[str]
    started_at: Mapped[str | None]
    finished_at: Mapped[str | None]


class ScheduleRow(Base):
    """When a reminder is due next. It is worked out again when the record changes."""

    __tablename__ = "schedules"

    record_id: Mapped[str] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int]
    """The version of the record that was used, or 0 while the record is in the trash."""
    rule: Mapped[str]
    zone: Mapped[str]
    next_at: Mapped[str | None] = mapped_column(index=True)
    last_day: Mapped[str | None]
    """The last day on which a briefing was due, so that a trip cannot bring a second one."""


class UploadRow(Base):
    """A file that the user sends in pieces."""

    __tablename__ = "uploads"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    size: Mapped[int]
    stamp: Mapped[int]
    """When the file was last changed. The same name, size and stamp mean the same file."""
    received: Mapped[int]
    status: Mapped[str]
    note: Mapped[str]
    job_id: Mapped[str | None]
    created_at: Mapped[str]
    updated_at: Mapped[str]


class ModelRow(Base):
    """A language model that the user added, or whose price or state the user changed."""

    __tablename__ = "models"

    id: Mapped[str] = mapped_column(primary_key=True)
    input_price: Mapped[int]
    """In millionths of a dollar for a million tokens, like the other two."""
    output_price: Mapped[int]
    cached_price: Mapped[int | None]
    context: Mapped[int]
    is_on: Mapped[bool]


class ModelCallRow(Base):
    """One try to get an answer from a model, also if it failed. It stays when its chat is gone."""

    __tablename__ = "model_calls"
    __table_args__ = (Index("model_calls_by_time", "started_at"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(index=True)
    """The same for all tries to get one answer."""
    reply_id: Mapped[str | None] = mapped_column(index=True)
    """The message in the chat for which it was made."""
    purpose: Mapped[str]
    assistant: Mapped[str]
    instructions: Mapped[str]
    """A short code for the wording of the instructions. New wording gets a new code."""
    model: Mapped[str]
    result: Mapped[str]
    """Such as ok or timeout."""
    detail: Mapped[str]
    started_at: Mapped[str]
    ms: Mapped[int]
    messages: Mapped[int]
    """How many messages were sent along. A long chat makes each answer cost more."""
    input_tokens: Mapped[int]
    cached_tokens: Mapped[int]
    output_tokens: Mapped[int]
    is_estimate: Mapped[bool]
    """The provider did not say how many tokens it used, so Lumi has worked it out roughly."""
    cost: Mapped[int]
    """In millionths of a millionth of a dollar. A later change of the price does not change it."""


class ModelTextRow(Base):
    """What was sent and what came back. It goes with its chat, or when it is old."""

    __tablename__ = "model_texts"

    call_id: Mapped[str] = mapped_column(
        ForeignKey("model_calls.id", ondelete="CASCADE"), primary_key=True
    )
    conversation_id: Mapped[str | None] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), index=True
    )
    content: Mapped[bytes]
    """Compressed JSON, because each answer in a chat sends the earlier messages again."""


class IndexedFolderRow(Base):
    """A folder whose documents Lumi can search. What is in them is in the index, not here."""

    __tablename__ = "indexed_folders"

    id: Mapped[str] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(unique=True)
    added_at: Mapped[str]


class ContradictionRow(Base):
    """Two or more documents that say different things, and what the user has decided."""

    __tablename__ = "contradictions"

    id: Mapped[str] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(unique=True)
    """Made from the topic and the values, so the same one is saved once."""
    topic: Mapped[str]
    sides: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    found_by: Mapped[str]
    found_at: Mapped[str]
    status: Mapped[str]
    choice: Mapped[int | None]
    """Which side is right, counted from 0."""


class QuestionRow(Base):
    """A question with the place where its answer is. Lumi measures its search with these."""

    __tablename__ = "questions"

    id: Mapped[str] = mapped_column(primary_key=True)
    question: Mapped[str]
    file: Mapped[str]
    """Empty if the documents do not hold the answer."""
    text: Mapped[str]
    added_at: Mapped[str]


class QualityRunRow(Base):
    """The score of all questions at one time."""

    __tablename__ = "quality_runs"

    id: Mapped[str] = mapped_column(primary_key=True)
    made_at: Mapped[str]
    method: Mapped[str]
    """How Lumi searched. A new way of searching gets a new name."""
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON)


class RunRow(Base):
    """One run of an assistant that works in several steps, such as for the notes of a meeting."""

    __tablename__ = "runs"
    __table_args__ = (
        Index("runs_by_kind", "kind", "is_main", "created_at"),
        Index("runs_by_status", "kind", "status"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    title: Mapped[str]
    status: Mapped[str]
    problem: Mapped[str]
    key: Mapped[str]
    """Made from the input, so that the same transcript is known again."""
    input: Mapped[dict[str, Any]] = mapped_column(JSON)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON)
    """What can differ between a run and its replay, such as the model."""
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    root_id: Mapped[str] = mapped_column(index=True)
    """The first run. All its replays have the same one."""
    parent_id: Mapped[str | None]
    from_step: Mapped[str]
    """Where it left its parent, or empty if it began at the start."""
    is_main: Mapped[bool]
    """Only one run of a family counts. The others are there to compare."""
    job_id: Mapped[str | None]
    created_at: Mapped[str]
    finished_at: Mapped[str | None]


class RunStepRow(Base):
    """One step of a run with what came out. A finished step is never done again."""

    __tablename__ = "run_steps"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str]
    level: Mapped[int]
    """Steps with the same number run side by side."""
    status: Mapped[str]
    tries: Mapped[int]
    problem: Mapped[str]
    is_temporary: Mapped[bool]
    """The problem can go away by itself, so another try makes sense."""
    is_copied: Mapped[bool]
    """It was taken over from the run that this one branched from."""
    started_at: Mapped[str | None]
    ms: Mapped[int]
    cost: Mapped[int]
    model: Mapped[str]
    digest: Mapped[str]
    """Made from what the step got. If that changes, the step is done again."""
    output: Mapped[Any | None] = mapped_column(JSON)


class PromiseRow(Base):
    """Something that a person promised in a meeting, and the task that follows it."""

    __tablename__ = "promises"

    id: Mapped[str] = mapped_column(primary_key=True)
    meeting_key: Mapped[str] = mapped_column(index=True)
    meeting: Mapped[str]
    said_on: Mapped[str]
    title: Mapped[str]
    owner: Mapped[str]
    lines: Mapped[list[int]] = mapped_column(JSON)
    quote: Mapped[str]
    task_id: Mapped[str] = mapped_column(ForeignKey("records.id", ondelete="CASCADE"), index=True)


class MemoryUseRow(Base):
    """How often an assistant got a memory along."""

    __tablename__ = "memory_uses"

    memory_id: Mapped[str] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), primary_key=True
    )
    assistant: Mapped[str] = mapped_column(primary_key=True)
    times: Mapped[int]
    last_at: Mapped[str]


class LearnedChatRow(Base):
    """Up to which message Lumi has looked for facts in a chat."""

    __tablename__ = "learned_chats"

    chat_id: Mapped[str] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), primary_key=True
    )
    until: Mapped[str]


class ForgottenRow(Base):
    """A mark for something that must not be learned again. The text cannot be read from it."""

    __tablename__ = "forgotten"

    mark: Mapped[str] = mapped_column(primary_key=True)


class OperationRow(Base):
    """One thing that an assistant did, wants to do, or would do. It holds the exact change."""

    __tablename__ = "operations"
    __table_args__ = (Index("operations_by_status", "status", "created_at"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    """The same step of the same reply gets the same id, so nothing is asked or done twice."""
    who: Mapped[str]
    chat_id: Mapped[str | None] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str]
    """The reply or the run that it belongs to. The user decides about all of them together."""
    asked: Mapped[str]
    """What the user had asked for."""
    rule: Mapped[str]
    why: Mapped[str]
    status: Mapped[str]
    title: Mapped[str]
    detail: Mapped[str]
    lines: Mapped[list[str]] = mapped_column(JSON)
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    """What to do, so that it can be done later without asking a model again."""
    made: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    """What was changed, so that it can be taken back."""
    problem: Mapped[str]
    record_id: Mapped[str | None] = mapped_column(index=True)
    created_at: Mapped[str]
    expires_at: Mapped[str | None]
    decided_at: Mapped[str | None]


class AuditRow(Base):
    """One line of the log. Its seal is made from its content and the seal of the line before.

    The words are apart from that. When something is removed for good, its words go too, and the
    chain of seals still holds.
    """

    __tablename__ = "audit"
    __table_args__ = {"sqlite_autoincrement": True}

    number: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[str]
    who: Mapped[str]
    deed: Mapped[str]
    decision: Mapped[str]
    rule: Mapped[str]
    words: Mapped[str | None]
    """JSON with what it was about, where, and why."""
    salt: Mapped[str | None]
    mark: Mapped[str]
    """Made from the salt and the words. Without the salt, nobody can guess the words from it."""
    seal: Mapped[str]
    record_id: Mapped[str | None] = mapped_column(index=True)
    chat_id: Mapped[str | None] = mapped_column(index=True)


class HiddenRow(Base):
    """A personal detail and the label that a model saw in its place."""

    __tablename__ = "hidden"

    scope: Mapped[str] = mapped_column(primary_key=True)
    """The chat, the run or the request. Inside it, the same detail has the same label."""
    label: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    value: Mapped[str]
    key: Mapped[str]
    """The detail in a plain form, so that two ways to write a number count as one."""


class AlertRow(Base):
    """Something unusual that the user should look at."""

    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(primary_key=True)
    """Names the reason and the day, so that the same thing is told once."""
    kind: Mapped[str]
    title: Mapped[str]
    detail: Mapped[str]
    created_at: Mapped[str]
    seen_at: Mapped[str | None]


class AccessRow(Base):
    """How many files a part of Lumi read, or tried to, on one day."""

    __tablename__ = "file_access"

    day: Mapped[str] = mapped_column(primary_key=True)
    who: Mapped[str] = mapped_column(primary_key=True)
    files: Mapped[int]
    blocked: Mapped[int]


class CorrectionRow(Base):
    """The user has said which assistant is the right one for these words."""

    __tablename__ = "corrections"

    id: Mapped[str] = mapped_column(primary_key=True)
    words: Mapped[str]
    wrong: Mapped[str]
    assistant: Mapped[str]
    created_at: Mapped[str]


class ToolRow(Base):
    """A plug-in or a tool server, with the tools that it had when the user looked at it."""

    __tablename__ = "tools"

    id: Mapped[str] = mapped_column(primary_key=True)
    """A short name, such as weather. The rules use it."""
    kind: Mapped[str]
    title: Mapped[str]
    about: Mapped[str]
    mode: Mapped[str]
    """Ask first, only tools that read, or free."""
    source: Mapped[dict[str, Any]] = mapped_column(JSON)
    """The folder of a plug-in, or the program of a server."""
    is_on: Mapped[bool]
    code: Mapped[str]
    """Made from the files or the list of tools. If it changes, the user has to look again."""
    tools: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    problem: Mapped[str]
    added_at: Mapped[str]


class TriggerRow(Base):
    """What a trigger has seen already, so that each thing starts a workflow only once."""

    __tablename__ = "triggers"

    workflow_id: Mapped[str] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), primary_key=True
    )
    trigger_id: Mapped[str] = mapped_column(primary_key=True)
    state: Mapped[dict[str, Any]] = mapped_column(JSON)


class QualityTestRow(Base):
    """One test of the assistants, or a comparison of two wordings of their instructions."""

    __tablename__ = "quality_tests"

    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    status: Mapped[str]
    problem: Mapped[str]
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    """What was tested, and with which wording."""
    job_id: Mapped[str | None]
    created_at: Mapped[str] = mapped_column(index=True)
    finished_at: Mapped[str | None]


class ScoreRow(Base):
    """One answer to one test question."""

    __tablename__ = "scores"

    test_id: Mapped[str] = mapped_column(
        ForeignKey("quality_tests.id", ondelete="CASCADE"), primary_key=True
    )
    side: Mapped[str] = mapped_column(primary_key=True)
    """Old or new wording."""
    case_id: Mapped[str] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    """The same question is asked several times, because the answers differ."""
    category: Mapped[str]
    score: Mapped[float]
    detail: Mapped[dict[str, Any]] = mapped_column(JSON)
    cost: Mapped[int]
    ms: Mapped[int]


class CaseRow(Base):
    """A test question for an own assistant. Lumi wrote it, and the user has looked at it."""

    __tablename__ = "cases"

    id: Mapped[str] = mapped_column(primary_key=True)
    assistant: Mapped[str] = mapped_column(index=True)
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    is_on: Mapped[bool]
    created_at: Mapped[str]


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
