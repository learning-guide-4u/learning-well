"""The rules that say what each assistant may do. They are settings, not code.

A rule has four parts: who, what, where, and the decision. Before an assistant does anything, Lumi
looks for the rules that fit:

1. If one of them blocks it, it is blocked.
2. If a rule says "only here" and this is another place, it is blocked too.
3. Otherwise the more exact rule wins: one for this assistant before one for all, a narrower place
   before a wider one, and one kind of action before several. Of two equal ones, the careful wins.
4. If no rule fits, Lumi asks the user.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fnmatch import fnmatchcase
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.records import is_own

type Deed = Literal["read", "write", "delete", "send", "use", "spend", "reveal"]
type RuleAction = Literal[
    "any", "read", "write", "read_write", "delete", "send", "use", "spend", "reveal"
]
type Decision = Literal["allow", "ask", "block", "only"]

WHO = {
    "all": "All assistants",
    "general": "General assistant",
    "personal": "Personal assistant",
    "calendar": "Calendar assistant",
    "tasks": "Task assistant",
    "documents": "Documents assistant",
    "research": "Research assistant",
    "tables": "Tables assistant",
    "meeting": "Meeting notes",
    "slides": "Presentations",
    "email": "Email assistant",
    "memory": "Memory",
    "knowledge": "Knowledge",
    "workflow": "Workflows",
    "router": "Entry point",
    "outside": "Other programs (MCP)",
}
"""Everything in Lumi that acts by itself. Knowledge reads the folders that can be searched."""
AREAS = {
    "tasks": "tasks",
    "calendar": "the calendar",
    "notes": "notes",
    "chats": "earlier chats",
    "memories": "what Lumi remembers",
    "files": "files",
    "people": "other people",
    "tools": "plug-ins and outside tools",
}
"""The places that are not a folder. "files" means all files in the allowed folders."""
OWN_NAMES: dict[str, str] = {}
"""What the user's own assistants are called. services/extensions.py keeps it up to date."""
ANYWHERE = "*"
# Which kinds of action a rule covers. "any" leaves out costs, because they have no place.
_COVERS: dict[str, tuple[str, ...]] = {
    "any": ("read", "write", "delete", "send", "use"),
    "read_write": ("read", "write"),
}


def name_of(who: str) -> str:
    return WHO.get(who) or OWN_NAMES.get(who) or ("An own assistant" if is_own(who) else who)


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    number: int = Field(ge=1, le=9999)
    """Its name in the log, such as R3. A number is never used for another rule."""
    who: str = "all"
    action: RuleAction
    where: str = Field(default=ANYWHERE, max_length=500)
    usd: Decimal | None = Field(default=None, ge=0, le=10_000, decimal_places=2)
    """Only for spending: how much each assistant may spend in a day."""
    decision: Decision

    @field_validator("who")
    @classmethod
    def know_who(cls, value: str) -> str:
        if value not in WHO and not is_own(value):
            raise ValueError("Lumi has no assistant with this name")
        return value

    @field_validator("where")
    @classmethod
    def check_where(cls, value: str) -> str:
        value = value.strip().replace("/", "\\") or ANYWHERE
        value = value.lower() if value.lower() in AREAS else value
        if problem := pattern_problem(value):
            raise ValueError(problem)
        return value

    @model_validator(mode="after")
    def check_whole(self) -> Rule:
        if self.action == "spend" and self.usd is None:
            raise ValueError("Say how much may be spent in a day")
        if self.usd == 0 and self.decision == "ask":
            raise ValueError("Write an amount above 0, or choose Block")
        if self.action != "spend" and self.usd is not None:
            raise ValueError("Only a rule for spending has an amount")
        if self.action in ("spend", "reveal") and self.where != ANYWHERE:
            raise ValueError("This kind of action has no place. Use * for anything")
        if self.action in ("spend", "reveal") and self.decision == "only":
            raise ValueError("Only here needs an action that has a place")
        if (
            self.action == "use"
            and self.where not in (ANYWHERE, "tools")
            and not is_tool(self.where)
        ):
            raise ValueError("Using a tool needs a place such as tools\\weather")
        if self.decision == "only" and self.where == ANYWHERE:
            raise ValueError("Only here needs a place, such as a folder")
        return self

    @property
    def name(self) -> str:
        return f"R{self.number}"

    def covers(self, who: str, deed: str) -> bool:
        return self.who in ("all", who) and deed in _COVERS.get(self.action, (self.action,))


DEFAULT_RULES = (
    Rule(number=1, action="read_write", decision="allow"),
    Rule(number=2, action="delete", decision="ask"),
    Rule(number=3, action="send", decision="ask"),
    Rule(number=4, action="spend", usd=Decimal("2.00"), decision="ask"),
    Rule(number=5, action="reveal", decision="allow"),
)


@dataclass(frozen=True)
class Verdict:
    decision: Literal["allow", "ask", "block"]
    rule: str
    """Such as R3, or the name of a fixed guard."""
    why: str


def pattern_problem(where: str) -> str:
    """Say what is wrong with a place in words for the user, or return nothing."""
    if where == ANYWHERE or where in AREAS:
        return ""
    if is_tool(where):
        return "" if re.fullmatch(r"tools(\\[\w.*-]+){1,2}", where) else "Write tools\\name\\tool"
    if re.search(r"\[[^\]]*$", where):
        return "This pattern is not valid. Close the bracket or remove it"
    if ".." in where.split("\\"):
        return "Write the folder without .."
    if not re.match(r"[A-Za-z]:\\|\*", where):
        listed = ", ".join(AREAS)
        return f"Write a full folder such as D:\\Work\\*, or one of these: {listed}"
    return ""


def is_tool(place: str) -> bool:
    """Such as tools\\weather\\forecast."""
    return place.lower().startswith("tools\\")


def fits(where: str, place: str) -> bool:
    """Whether a place is covered. A folder without a star covers everything in it too."""
    if where in (ANYWHERE, place):
        return True
    if place in AREAS:
        return False
    if where in AREAS:
        # Every place that is not an area is a tool, or the path of a file.
        return where == ("tools" if is_tool(place) else "files")
    pattern, path = where.casefold().rstrip("\\"), place.casefold()
    folder = pattern.removesuffix("\\*")
    if not re.search(r"[*?\[]", folder):
        return path == folder or path.startswith(f"{folder}\\")
    return fnmatchcase(path, pattern) or fnmatchcase(path, f"{pattern}\\*")


def decide(rules: Iterable[Rule], who: str, deed: Deed, place: str) -> Verdict:
    """Ask the rules about one action. Spending is worked out with `limits` instead."""
    fitting = [rule for rule in rules if rule.covers(who, deed)]
    there = [rule for rule in fitting if fits(rule.where, place)]
    if blocking := next((rule for rule in there if rule.decision == "block"), None):
        return Verdict("block", blocking.name, f"The rule {blocking.name} blocks this.")
    only = [rule for rule in fitting if rule.decision == "only"]
    if only and not any(rule in there for rule in only):
        names = ", ".join(rule.where for rule in only[:3])
        why = f"The rule {only[0].name} lets {name_of(who)} do this only in {names}."
        return Verdict("block", only[0].name, why)
    if not there:
        return Verdict("ask", "No rule", "No rule covers this, so Lumi asks first.")
    best = max(there, key=lambda rule: (*_exactness(rule), rule.decision == "ask", -rule.number))
    if best.decision == "ask":
        return Verdict("ask", best.name, f"The rule {best.name} says that Lumi asks first.")
    return Verdict("allow", best.name, f"The rule {best.name} allows this.")


def _exactness(rule: Rule) -> tuple[bool, int, bool]:
    place = 0 if rule.where == ANYWHERE else len(rule.where)
    return rule.who != "all", place, rule.action not in _COVERS


def spending_rule(rules: Iterable[Rule], who: str) -> Rule | None:
    """The rule for the costs of an assistant. Its own rule wins, then the lowest amount."""
    fitting = [rule for rule in rules if rule.covers(who, "spend") and rule.decision != "allow"]
    free = any(r.covers(who, "spend") and r.decision == "allow" and r.who == who for r in rules)
    own = [rule for rule in fitting if rule.who == who]
    if free and not own:
        return None
    return min(own or fitting, key=lambda rule: rule.usd or Decimal(0), default=None)


def check_rules(rules: Sequence[Rule]) -> None:
    numbers = [rule.number for rule in rules]
    if len(numbers) != len(set(numbers)):
        raise ValueError("Two rules have the same number")
    if len(numbers) > 200:
        raise ValueError("There can be at most 200 rules")


def read_rules(value: Any) -> list[Rule]:
    return [rule if isinstance(rule, Rule) else Rule.model_validate(rule) for rule in value]


assert {*get_args(RuleAction.__value__)} >= {*get_args(Deed.__value__)}
