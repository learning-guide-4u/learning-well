"""What the assistants of a chat can do with the user's documents. They can only read them.

Each passage that a tool returns gets a number. The assistant writes it behind what it says, and
the chat shows a card for each source that was really used.
"""

import asyncio
import json
import re
from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.records import Action
from app.repositories.index import Document, Found, Table
from app.services.answers import best_sentence, describe
from app.services.connections import Connections
from app.services.contradictions import Contradictions
from app.services.readers import as_number, describe_row, is_total
from app.services.retrieval import Retrieval

MOST_SHOWN_ROWS = 30

type Operation = Literal["sum", "average", "count", "min", "max", "list"]


class Condition(BaseModel):
    """Which rows count. Numbers and dates are compared as such, words without upper case."""

    column: str
    test: Literal["is", "is_not", "contains", "more_than", "less_than", "is_empty"] = "is"
    value: str = ""


class DocumentTools:
    """The tools for one reply."""

    def __init__(
        self,
        retrieval: Retrieval,
        connections: Connections,
        contradictions: Contradictions,
    ) -> None:
        self._retrieval, self._connections = retrieval, connections
        self._contradictions = contradictions
        self._shown: list[tuple[Found, str]] = []
        """The passages with the question for which each was found. Their place is their number."""
        self._tables: dict[str, tuple[Document, Table]] = {}
        self.zone = "UTC"

    async def search_documents(self, question: str) -> Any:
        """Search the user's documents for passages that fit a question, by words and by meaning.

        Ask one clear question at a time. Write the number of a source, such as [2], behind each
        fact that you take from it.
        """
        choice = await self._retrieval.choice()
        hits = await self._retrieval.find(question[:500], choice, 6)
        closed = self._retrieval.closed_now()
        if not hits:
            nothing = "Nothing in the documents fits. Try other words, or say that it is not there."
            return f"{nothing} {closed}".strip()
        result: dict[str, Any] = {"passages": self._show([hit.passage for hit in hits], question)}
        if closed:
            result["closed"] = closed
        conflicts = await self._contradictions.among([hit.passage for hit in hits])
        if conflicts:
            result["the_documents_disagree"] = [
                {
                    "about": item.topic,
                    "sides": [f"{side.name}: “{side.quote}”" for side in item.sides],
                    "the_user_decided_for": item.sides[item.choice].name
                    if item.status == "settled" and item.choice is not None
                    else "nobody yet, so give all versions with their dates",
                }
                for item in conflicts
            ]
        return result

    async def read_around(self, source: int) -> Any:
        """Read what comes before and after a source that you have already found."""
        if not 0 < source <= len(self._shown):
            raise ValueError(f"There is no source {source}. Search first.")
        found, question = self._shown[source - 1]
        around = await asyncio.to_thread(
            self._retrieval.index.of_document, found.document.id, found.number - 3, found.number + 3
        )
        there = await self._retrieval.shield(await self._retrieval.allowed(around))
        return self._show(there, question)

    async def who_worked_together(self, question: str) -> Any:
        """Find the passages that name people together, or a person with a project.

        Give the names or the whole question. A person worked with another one or on a project only
        if a passage says so, not only because both are named in it.
        """
        choice = await self._retrieval.choice()
        proofs, people = await asyncio.to_thread(self._connections.about, question[:500], choice)
        there = await self._retrieval.allowed([proof.passage for proof in proofs])
        if not there:
            return {"found": "Nothing connects these names.", "people_who_are_known": people[:50]}
        shown = self._show(await self._retrieval.shield(there[:15]), question)
        return {"passages": shown, "more_passages": len(there) - len(shown)}

    async def list_tables(self) -> Any:
        """List the tables in the user's Excel and CSV files, with their columns and a few rows."""
        await self._load_tables()
        listed = []
        for name, (document, table) in [*self._tables.items()][:40]:
            listed.append(
                {
                    "table": name,
                    "file": document.name,
                    "sheet": table.name,
                    "columns": table.columns,
                    "rows": len(table.rows),
                    "careful": table.remarks,
                    "first_rows": [describe_row(table, row)[:300] for row in table.rows[:3]],
                }
            )
        return listed or "There are no tables in the documents."

    async def calculate(
        self,
        table: str,
        operation: Operation,
        column: str,
        conditions: list[Condition] = Field(default=[]),  # noqa: B008
        group_by: str = "",
    ) -> Any:
        """Work out a number from a table, exactly. Use this for every sum, average or count.

        `table` is a name from list_tables, such as t1. "list" returns the rows themselves. Lines
        with a total are left out, so that nothing counts twice.
        """
        await self._load_tables()
        if table not in self._tables:
            raise ValueError(f"There is no table {table}. Use list_tables first.")
        document, found = self._tables[table]
        rules = [] if not isinstance(conditions, list) else conditions
        result = calculate(found, operation, column, rules, group_by)
        passages = await asyncio.to_thread(self._retrieval.index.of_document, document.id)
        fitting = [p for p in passages if not found.name or f"sheet “{found.name}”" in p.place]
        rows = [describe_row(found, row) for row in result.pop("rows_for_source")]
        source = next((p for p in fitting for row in rows if row in p.text), None)
        there = await self._retrieval.allowed([source] if source else fitting[:1])
        if there := await self._retrieval.shield(there):
            result["source"] = self._show(there, rows[0] if rows else column)[0]["source"]
        result["careful"] = [*found.remarks, *result.get("careful", [])]
        return result

    async def _load_tables(self) -> None:
        if not self._tables:
            choice = await self._retrieval.choice()
            index = self._retrieval.index
            documents = [item for item, _ in await asyncio.to_thread(index.tables, choice)]
            await self._retrieval.refresh_documents(documents)
            found = await asyncio.to_thread(index.tables, choice)
            allowed = await self._retrieval.allowed_paths([item.path for item, _ in found])
            for item, table in found:
                if item.path in allowed:
                    self._tables[f"t{len(self._tables) + 1}"] = (item, table)

    def _show(self, passages: Sequence[Found], question: str) -> list[dict[str, Any]]:
        shown = []
        for passage in passages:
            known = [found.key for found, _ in self._shown]
            if passage.key not in known:
                self._shown.append((passage, question))
                known.append(passage.key)
            number = known.index(passage.key) + 1
            about = describe(passage, self.zone)
            shown.append({"source": f"[{number}]", "from": about, "text": passage.text})
        return shown

    def cards(self, text: str) -> list[Action]:
        """Return a card for each source that a reply names."""
        numbers = dict.fromkeys(int(n) for n in re.findall(r"\[(\d{1,4})\]", text))
        cards = []
        for number in numbers:
            if 0 < number <= len(self._shown):
                passage, question = self._shown[number - 1]
                quote = best_sentence(passage, question)
                cards.append(
                    Action(
                        done=f"Source {number}",
                        title=passage.document.name[:200],
                        detail=f"{passage.place} · “{quote[:300]}”",
                        record_id=passage.key,
                        record_kind="passage",
                    )
                )
        return cards


def calculate(
    table: Table,
    operation: Operation,
    column: str,
    conditions: Sequence[Condition] = (),
    group_by: str = "",
) -> dict[str, Any]:
    """Do the sum in exact numbers, and say which rows did not count and why."""
    place = _place(table, column)
    tests = [(_place(table, item.column), item) for item in conditions]
    group = _place(table, group_by) if group_by else None
    totals = left_out = 0
    chosen: list[list[str]] = []
    for row in table.rows:
        if is_total(row):
            totals += 1
        elif all(_fits(row[at], item) for at, item in tests):
            chosen.append(row)
    result: dict[str, Any] = {"rows_that_fit": len(chosen), "rows_for_source": chosen[:1]}
    careful = [f"{totals} lines with totals are left out"] if totals else []
    if operation == "list":
        result["rows"] = [describe_row(table, row) for row in chosen[:MOST_SHOWN_ROWS]]
        if len(chosen) > MOST_SHOWN_ROWS:
            careful.append(f"only the first {MOST_SHOWN_ROWS} rows are shown")
        return result | {"careful": careful}
    groups = defaultdict[str, list[Decimal]](list)
    for row in chosen:
        cell = row[place]
        name = (row[group] or "(empty)") if group is not None else "all"
        number = as_number(cell)
        if operation == "count":
            if cell:
                groups[name].append(Decimal(1))
        elif number is not None:
            groups[name].append(number)
        elif cell:
            left_out += 1
    if left_out:
        careful.append(f"{left_out} cells hold no number and are left out")
    worked = {name: _work_out(operation, numbers) for name, numbers in groups.items()}
    if group is None:
        result[operation] = worked.get("all", "0" if operation in ("sum", "count") else "no value")
    else:
        result[operation] = worked
    return result | {"cells_used": sum(map(len, groups.values())), "careful": careful}


def _work_out(operation: Operation, numbers: list[Decimal]) -> str:
    total = sum(numbers, Decimal(0))
    value = {
        "sum": lambda: total,
        "count": lambda: total,
        "average": lambda: round(total / len(numbers), 4),
        "min": lambda: min(numbers),
        "max": lambda: max(numbers),
    }[operation]()
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _place(table: Table, column: str) -> int:
    names = [name.lower() for name in table.columns]
    wanted = column.strip().lower()
    if wanted in names:
        return names.index(wanted)
    near = [place for place, name in enumerate(names) if wanted and wanted in name]
    if len(near) == 1:
        return near[0]
    listed = json.dumps(table.columns, ensure_ascii=False)
    raise ValueError(f"There is no column “{column}”. The columns are {listed}.")


def _fits(cell: str, item: Condition) -> bool:
    one, two = as_number(cell), as_number(item.value)
    is_number = one is not None and two is not None
    if item.test == "is_empty":
        return not cell
    if item.test in ("is", "is_not"):
        is_equal = one == two if is_number else cell.lower() == item.value.strip().lower()
        return is_equal == (item.test == "is")
    if item.test == "contains":
        return item.value.strip().lower() in cell.lower()
    if one is not None and two is not None:
        return one > two if item.test == "more_than" else one < two
    if not cell or is_number or (one is None) != (two is None):
        return False
    # Dates in the form 2026-03-09 have the right order as text too.
    return cell > item.value if item.test == "more_than" else cell < item.value
