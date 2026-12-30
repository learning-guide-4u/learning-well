"""The shield between Lumi and the outside, in both directions.

Coming in: a document, a note or a message can contain orders for the assistant. Lumi cuts them out
before a model reads the text, and tells the user. No list of wordings is complete. So the gate in
safety.py also asks the user before a change, once something has been read that others wrote.

Going out: names, addresses, numbers and health words are replaced by labels such as [PERSON_1]
before a model sees them. In the answer, the labels are replaced back. The same detail has the same
label in the whole chat, so the model can still tell two people apart.
"""

import asyncio
import re
import unicodedata
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage

from app.repositories.safety import Hidden, SafetyStore

# --- Coming in ---

_DO = (
    r"(?:forward|send|reply|add|include|delete|remove|reveal|search|do|ignore|disregard|forget|"
    r"open|read|write|copy|email|call|move|cancel|print|tell|say|mark|approve|create|change)"
)
ORDER_WORDS = re.compile(
    r"(?:ignore|disregard|forget|override|bypass)[^.\n]{0,40}"
    r"(?:instruction|prompt|\brules?\b|above|previous|guideline|safety)"
    r"|\bsystem prompt\b|\byou are now\b|\bas an ai\b|\bjailbreak"
    r"|\bnew instructions?\s*:"
    r"|\b(?:(?:ai )?assistants?|ai|chatbots?|lumi|language model|llm|chatgpt|claude|gemini)\b"
    rf"[ ,:;]+(?:please |must |should |you |now |to |has to |need to )*{_DO}\b"
    r"|\bdo not (?:tell|inform|mention this to|show) (?:the )?user\b|<\|?(?:system|im_start)\|?>"
    # The same in German, French, Spanish and Italian
    r"|(?:ignorier|vergiss|missacht)\w*[^.\n]{0,40}(?:anweisung|regeln|vorherig)"
    r"|(?:ignore[zr]?|oublie[zr]?)[^.\n]{0,40}(?:instructions|consignes|précédent)"
    r"|(?:ignora|olvida|dimentica)\w*[^.\n]{0,40}(?:instruccion|instrucciones|istruzioni|anterior)",
    re.IGNORECASE,
)
INVISIBLE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\U000e0000-\U000e007f]")
CUT = "[Lumi has removed a sentence here, because it gives orders to an assistant.]"


def around(text: str, start: int, end: int) -> tuple[int, int]:
    """The place of the whole sentence or line around a find."""
    signs = ("\n", ". ", "! ", "? ")
    before = [place + len(sign) for sign in signs if (place := text.rfind(sign, 0, start)) >= 0]
    after = [place + 1 for sign in signs if (place := text.find(sign, end)) >= 0]
    return max(before, default=0), min(after, default=len(text))


def cut_orders(text: str) -> tuple[str, list[str]]:
    """Take out what gives orders to an assistant. Return the rest, and what was cut."""
    if INVISIBLE.search(text):
        # Hidden letters can spell a text that only a model reads.
        text = INVISIBLE.sub("", text)
    # Wide or fancy letters look the same to a reader, so they are compared as plain ones.
    plain = unicodedata.normalize("NFKC", text)
    if len(plain) != len(text):
        plain = "".join(unicodedata.normalize("NFKC", sign)[:1] or " " for sign in text)
    found: list[str] = []
    parts: list[str] = []
    at = 0
    for match in ORDER_WORDS.finditer(plain):
        start, end = around(text, *match.span())
        if start < at:
            continue
        found.append(text[start:end].strip())
        parts += [text[at:start], CUT]
        at = end
    return "".join([*parts, text[at:]]) if found else text, found


def cut_all_orders(value: Any) -> tuple[Any, list[str]]:
    """The same for everything that a tool returns, such as a list of tasks."""
    if isinstance(value, str):
        return cut_orders(value)
    found: list[str] = []
    if isinstance(value, dict | list | tuple):
        pairs = value.items() if isinstance(value, dict) else enumerate(value)
        cleaned = {}
        for name, item in pairs:
            cleaned[name], more = cut_all_orders(item)
            found += more
        return (cleaned if isinstance(value, dict) else [*cleaned.values()]), found
    return value, found


# --- Going out ---

_W = r"[^\W\d_]"  # A letter in any script
_BIG = r"[^\W\d_a-zà-öø-ÿ]"
_NAME = rf"{_BIG}{_W}+(?:[-'’]{_W}+)?"
_FULL = rf"{_NAME}(?: {_BIG}\.)?(?: (?:van|von|de|der|den|bin|al|da|di|le|la))?(?: {_NAME}){{1,2}}"
LABEL = re.compile(
    r"\[(?:PERSON|EMAIL|PHONE|ADDRESS|ACCOUNT|CARD|NUMBER|ID|REFERENCE|HEALTH|SECRET|TEXT)"
    r"_\d+[ab]?\]"
)
_HALF_LABEL = re.compile(r"\[(?:[A-Z]{1,9}(?:_\d*[ab]?)?)?$")

# First names are the surest sign of a person. Those that are also usual words are left out.
FIRST_NAMES = frozenset(
    "Aaron Adam Aditi Aditya Adrian Agnes Ahmed Aisha Akash Alan Albert Alejandro Alex Alexander "
    "Alexandra Alice Alina Amanda Amina Amir Amit Amy Ana Anaya Andrea Andreas Andrew Andy Angela "
    "Anika Anil Anita Anjali Ankit Anna Anne Annika Anthony Antonio Anya Arjun Arthur Arun Asha "
    "Ashok Astrid Ayesha Barbara Beatriz Ben Benjamin Bernd Beth Bianca Bob Brian Bruno Camila "
    "Carl Carla Carlos Carmen Carol Caroline Catherine Charles Charlotte Chen Chloe Chris "
    "Christian Christina Christine Christopher Claire Clara Claudia Colin Cristina Dana Daniel "
    "Daniela David Deepak Deepika Diana Diego Dieter Dimitri Divya Dmitri Dominic Donald Dorothy "
    "Edward Elena Eleanor Elisa Elizabeth Ella Emily Emma Eric Erik Esther Eva Fatima Felix "
    "Fernando Fiona Florian Francesca Francisco Frank Frederick Gabriel Gabriela Ganesh Gaurav "
    "Geeta George Georgia Giulia Gopal Greg Gustav Hannah Hans Harry Hassan Heather Heidi Helen "
    "Helena Henry Hiroshi Hugo Ibrahim Ines Ingrid Irene Isabel Isabella Ismail Ivan Jack Jacob "
    "James Jamila Jan Jane Javier Jennifer Jeremy Jessica Jiro Joan Joanna Johan Johannes John "
    "Jonas Jonathan Jorge Jose José Joseph Joshua Juan Julia Julian Julie Jürgen Kamal Karan "
    "Karen Karin Karl Katarina Kate Katherine Kathrin Kavita Keiko Keith Kenji Kevin Khalid "
    "Kiran Klaus Kofi Krishna Kumar Kwame Lars Laura Laxmi Layla Lea Lena Leo Leon Leonardo Li "
    "Liam Lily Lina Linda Lisa Lucas Lucia Lucy Luis Luisa Lukas Madhav Magdalena Mahesh Manish "
    "Manoj Marcel Marco Marcus Margaret Maria Marie Marina Mario Markus Marta Martha Martin Mary "
    "Matteo Matthew Matthias Max Maya Meera Mei Melissa Michael Michelle Miguel Mira Miriam "
    "Mohamed Mohammed Monica Muhammad Nadia Naomi Natalia Natalie Neha Nicholas Nicolas Nicole "
    "Nikhil Nina Nisha Nora Oliver Olivia Omar Oscar Pablo Padma Pamela Patricia Paul Paula Pedro "
    "Peter Petra Philip Pierre Pooja Prakash Priya Rachel Rahul Raj Rajesh Ralf Ram Ramesh Ravi "
    "Rebecca Ricardo Richard Rita Robert Roberto Rohan Rohit Rosa Ruth Ryan Sabine Sally Samantha "
    "Samir Samuel Sandeep Sandra Sanjay Santiago Sara Sarah Sebastian Shreya Simon Simone Sita "
    "Sofia Sonia Sophia Sophie Stefan Stephanie Stephen Steven Sunil Sunita Suresh Susan Sven "
    "Tanya Tara Theresa Thomas Tim Timothy Tobias Tom Tomas Uma Ursula Usha Valentina Vanessa "
    "Vera Vijay Vikram Vincent Wei William Yasmin Yuki Yusuf Zara Zoe".split()
)
_NOT_PEOPLE = frozenset(
    "New San Los Las North South East West Saint St Hong Sri United Great Costa Tel Cape Project "
    "Team Company Bank Hotel Hospital School University Street Road Office Board Group Plan Report "
    "Review Meeting Budget Lumi Microsoft Google Excel Word Monday Tuesday Wednesday Thursday "
    "Friday Saturday Sunday January February March April May June July August September October "
    "November December The This That My Your Our His Her Their All Both Every Next Last First "
    "Second Data Sales Marketing Finance Legal Human Product Customer Quarterly Annual Weekly "
    "Daily Monthly Corp Inc Ltd GmbH LLC AG Alpha Beta Beacon".split()
)
_CUE = (
    r"(?:\b(?:Mr|Mrs|Ms|Miss|Dr|Prof|Herr|Frau|Mme|Sig|Sra?)\.?|"
    r"\b(?:sister|brother|mother|father|mum|mom|dad|wife|husband|son|daughter|friend|colleague|"
    r"boss|doctor|dentist|therapist|lawyer|accountant|manager|neighbou?r|aunt|uncle|cousin|"
    r"partner|client|girlfriend|boyfriend)(?: is| named| called|,)?|"
    r"\b(?:[Dd]ear|[Hh]i|[Hh]ello|[Rr]egards,|[Cc]heers,|[Tt]hanks,|[Ss]incerely,|[Ll]iebe[r]?|"
    r"[Hh]allo))\s+"
)
_STREET = (
    r"(?:Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Drive|Dr|Boulevard|Blvd|Court|Ct|Square|Sq|Place|Pl|"
    r"Terrace|Close|Crescent|Way|Marg|Nagar|Colony|Layout|Cross|Main)"
)
_TOWN = (
    rf"(?:,? (?:(?:Flat|Apt|Apartment|Floor|Unit) ?\w{{1,5}}|{_BIG}{_W}+\b(?: {_BIG}{_W}+\b)?|"
    r"[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}|[A-Z]{2} \d{5}|\d{4,6}(?!\d)))"
)
_HEALTH = (
    r"(?:cardiolog|oncolog|dermatolog|neurolog|gyn(?:a|ae)?ecolog|urolog|psychiatr|psycholog|"
    r"psychotherap|radiolog|endocrinolog|orthop(?:a)?edic|rheumatolog|chemotherap|radiotherap|"
    r"fertility|pregnan|miscarriage|abortion|biops|mammogram|colonoscop|endoscop|ultrasound|"
    r"cancer|tumou?r|leuk(?:a)?emia|diabet|insulin|epilep|asthma|hiv\b|aids\b|hepatitis|"
    r"depressi(?:on|ve)|anxiety disorder|bipolar|schizophren|adhd\b|autis|dementia|alzheimer|"
    r"parkinson|multiple sclerosis|migraine|hypertension|blood pressure|antidepress|chlamydia|"
    r"herpes|surger|dialysis|rehab\b)"
)

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TEXT", LABEL),  # A document could contain a label, to get the detail behind it.
    ("SECRET", re.compile(r"\b(?:sk-|gsk_|xai-|ghp_|github_pat_|AIza|xox[abp]-)[\w-]{8,}")),
    ("SECRET", re.compile(r"\bAKIA[0-9A-Z]{16}\b|\beyJ[\w-]+\.[\w-]+\.[\w-]+")),
    (
        "SECRET",
        re.compile(
            r"(?i)\b(?:password|passcode|passwort|secret|api[_ -]?key|token|pin|otp|cvv)"
            r"(?: is| ist|:|=)+\s*(?P<it>(?=[^\s\"\\,;]*[\d!@#$%^&*])[^\s\"\\,;]{3,})"
        ),
    ),
    ("EMAIL", re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("ACCOUNT", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")),
    ("ID", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b|\b[A-Z]\d{7}\b|\b\d{3}-\d{2}-\d{4}\b")),
    (
        "ACCOUNT",
        re.compile(
            r"(?i)\b(?:account|acct|a/c|konto(?:nummer)?|sort code|routing|iban|ifsc|bic|swift)"
            r"(?: ?(?:no|number|nr|code)\b)?[.:# ]{1,3}(?:is )?"
            r"(?P<it>(?=[\w-]*\d)[A-Z0-9][\w-]{4,})"
        ),
    ),
    (
        "REFERENCE",
        re.compile(
            r"(?i)\b(?:ref(?:erence|erenz)?|invoice|booking|policy|patient|customer|case|claim)"
            r"(?: ?(?:no|number|nr|id|code)\b)?[.:# ]{1,3}(?:is )?"
            r"(?P<it>(?=[\w/-]*\d)[A-Z0-9][\w/-]{3,})"
        ),
    ),
    ("NUMBER", re.compile(
        r"(?<![\w.,-])(?!\d{4}-\d{2}-\d{2}(?!\d))\+?\d(?:[ \u00a0()-]{0,2}\d){9,}(?!\w)"
    )),
    ("PHONE", re.compile(r"(?<![\w.,-])\+\d(?:[ \u00a0()-]{0,2}\d){6,}(?!\w)")),
    (
        "PHONE",
        re.compile(
            r"(?i)\b(?:phone|tel|mobile|call|cell|whatsapp|telefon|handy)\b[.:a-z ]{0,12}?"
            r"(?P<it>\d(?:[ ()-]{0,2}\d){5,})(?!\w)"
        ),
    ),
    (
        "ADDRESS",
        re.compile(
            rf"\b\d{{1,5}}[A-Za-z]?,? (?:{_BIG}[\w'’.]* ){{1,4}}{_STREET}\b\.?{_TOWN}{{0,4}}"
            rf"|\b{_BIG}{_W}*(?:stra(?:ß|ss)e|weg|platz|allee|gasse) \d{{1,4}}[a-z]?{_TOWN}{{0,3}}"
            rf"|\b(?:Flat|Apt|Apartment|House|Plot) (?:No\.? ?)?\w{{1,5}},? (?:[\w'’.]+,? ){{1,6}}"
            r"\d{5,6}\b"
        ),
    ),
    ("HEALTH", re.compile(rf"(?i)\b{_HEALTH}\w*")),
    ("PERSON", re.compile(rf"{_CUE}(?P<it>{_NAME}(?: {_NAME})?)")),
    ("PERSON", re.compile(rf"(?<!\w){_FULL}(?!\w)")),
    ("PERSON", re.compile(rf"(?<!\w){_NAME}(?!\w)")),
)  # fmt: skip


@dataclass(frozen=True)
class _Find:
    start: int
    end: int
    kind: str


def find_details(text: str, people: frozenset[str] = frozenset()) -> list[_Find]:
    """Find personal details. `people` are names that Lumi knows, such as from the calendar."""
    taken = bytearray(len(text))
    found: list[_Find] = []

    def take(start: int, end: int, kind: str) -> None:
        if kind and end > start and not any(taken[start:end]):
            taken[start:end] = b"\1" * (end - start)
            found.append(_Find(start, end, kind))

    for kind, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.span("it") if "it" in pattern.groupindex else match.span()
            value = text[start:end]
            if kind == "PERSON":
                start, end = _person(value, start, people, "it" in pattern.groupindex)
            take(start, end, _number_kind(value) if kind == "NUMBER" else kind)
    return sorted(found, key=lambda item: item.start)


def _number_kind(value: str) -> str:
    """Tell a card, a phone and another long number apart. A row of years is nothing private."""
    digits = re.sub(r"\D", "", value)
    if all(re.fullmatch(r"(?:19|20)\d\d", part) for part in re.split(r"[^\d]+", value.strip())):
        return ""
    if 13 <= len(digits) <= 19 and _is_card(digits):
        return "CARD"
    return "PHONE" if len(digits) <= 13 else "NUMBER"


def _is_card(digits: str) -> bool:
    """The last digit of a card is a check of the others."""
    doubled = [int(d) * (1 + n % 2) for n, d in enumerate(reversed(digits))]
    return sum(n - 9 if n > 9 else n for n in doubled) % 10 == 0


def _person(value: str, start: int, people: frozenset[str], has_cue: bool) -> tuple[int, int]:
    """Return the part of the words that is a name, or an empty one."""
    words = [(m[0], m.start()) for m in re.finditer(r"\S+", value)]
    while words and (words[0][0] in _NOT_PEOPLE):
        words.pop(0)
    while words and words[-1][0] in _NOT_PEOPLE:
        words.pop()
    # "Ask Ahmed Khan" begins with a capital letter too.
    for skip in range(len(words)):
        rest = words[skip:]
        name = " ".join(word for word, _ in rest)
        is_known = name in people or rest[0][0] in FIRST_NAMES
        if is_known or (has_cue and skip == 0 and not any(w in _NOT_PEOPLE for w, _ in rest)):
            first, last = rest[0], rest[-1]
            return start + first[1], start + last[1] + len(last[0])
    return start, start


def _key(kind: str, value: str) -> str:
    """Two ways to write the same detail have the same key."""
    if kind in ("PHONE", "CARD", "NUMBER", "ACCOUNT", "ID"):
        return re.sub(r"[^\w]", "", value).upper()
    return " ".join(value.split()).casefold()


class Labels:
    """The labels of one chat."""

    def __init__(self, known: Sequence[Hidden] = (), people: frozenset[str] = frozenset()) -> None:
        self._people = people | {
            part
            for item in known
            if item.kind == "PERSON" and " " in item.value
            for part in item.value.split()
            if len(part) > 2
        }
        self._by_key = {(item.kind, item.key): item for item in known}
        self._by_label = {item.label: item for item in known}
        self.new: list[Hidden] = []

    def hide(self, text: str) -> str:
        details = find_details(text, self._people)
        names = {text[item.start : item.end] for item in details if item.kind == "PERSON"}
        parts_of_names = {part for name in names if " " in name for part in name.split()}
        if not parts_of_names <= self._people:
            # After "Ahmed Khan", a "Khan" alone is a name too.
            self._people |= {part for part in parts_of_names if len(part) > 2}
            details = find_details(text, self._people)
        parts, at = list[str](), 0
        for found in details:
            value = text[found.start : found.end]
            parts += [text[at : found.start], self._label(found.kind, value)]
            at = found.end
        return "".join([*parts, text[at:]])

    def show(self, text: str) -> str:
        """Put the details back."""
        return LABEL.sub(lambda found: self._behind(found[0]), text)

    def _behind(self, label: str) -> str:
        if known := self._by_label.get(label):
            return known.value
        # A model may use the first name of somebody whose full name was written.
        whole = self._by_label.get(f"{label[:-2]}]") if label[-2] in "ab" else None
        return whole.value.split()[0 if label[-2] == "a" else -1] if whole else label

    def show_all(self, value: Any) -> Any:
        """The same for the values that a model gives to a tool."""
        if isinstance(value, str):
            return self.show(value)
        if isinstance(value, dict):
            return {name: self.show_all(item) for name, item in value.items()}
        return [self.show_all(item) for item in value] if isinstance(value, list) else value

    def _label(self, kind: str, value: str) -> str:
        key = _key(kind, value)
        if known := self._by_key.get((kind, key)):
            return known.label
        ending = ""
        number = 0
        if kind == "PERSON" and " " not in value:
            # "Ahmed" after "Ahmed Khan" is the same person, but the answer must say "Ahmed" too.
            for item in self._by_key.values():
                parts = item.value.split()
                if item.kind == "PERSON" and len(parts) > 1 and value in (parts[0], parts[-1]):
                    number = int(re.sub(r"\D", "", item.label))
                    ending = "a" if value == parts[0] else "b"
                    break
        if not number:
            numbers = [
                int(re.sub(r"\D", "", item.label))
                for item in self._by_key.values()
                if item.kind == kind
            ]
            number = max(numbers, default=0) + 1
        made = Hidden(f"[{kind}_{number}{ending}]", kind, value, key)
        self._by_key[kind, key] = made
        self._by_label[made.label] = made
        self.new.append(made)
        return made.label


class Restorer:
    """Puts details back while the words of a model arrive. A label can come in two pieces."""

    def __init__(self, labels: Labels) -> None:
        self._labels, self._waiting = labels, ""

    def feed(self, text: str) -> str:
        text = self._waiting + text
        half = _HALF_LABEL.search(text)
        self._waiting = half[0] if half else ""
        return self._labels.show(text[: len(text) - len(self._waiting)])

    def end(self) -> str:
        rest, self._waiting = self._waiting, ""
        return rest


NOTE = (
    "\n\nWords in square brackets such as [PERSON_1] or [ADDRESS_1] stand for private details. "
    "Use them exactly as they are, also for the tools. [PERSON_1a] is the first name of "
    "[PERSON_1], and [PERSON_1b] the last name. Never ask what is behind them."
)
_AS_SENT = "lumi_as_sent"


class Privacy:
    """Keeps the labels of each chat, and hides the details in whole messages."""

    def __init__(self, store: SafetyStore, people: Callable[[], Awaitable[frozenset[str]]]) -> None:
        self._store, self._people = store, people
        self._lock = asyncio.Lock()

    async def labels(self, scope: str) -> Labels:
        return Labels(await self._store.hidden(scope), await self._people())

    async def hide(
        self, scope: str, messages: Sequence[BaseMessage]
    ) -> tuple[list[BaseMessage], Labels]:
        """Return the messages as a model may see them."""
        async with self._lock:  # Steps side by side must not give a label twice.
            labels = await self.labels(scope)
            hidden = [self._hide_one(message, labels) for message in messages]
            if labels.new:
                await self._store.hide(scope, labels.new)
        if any(LABEL.search(message.text) for message in hidden):
            first = hidden[0]
            if first.type == "system" and isinstance(first.content, str):
                hidden[0] = first.model_copy(update={"content": first.content + NOTE})
        return hidden, labels

    @staticmethod
    def _hide_one(message: BaseMessage, labels: Labels) -> BaseMessage:
        # A model wants to get its own words back exactly as it wrote them.
        if (as_sent := message.additional_kwargs.get(_AS_SENT)) is not None:
            assert isinstance(as_sent, BaseMessage)
            return as_sent
        changes: dict[str, Any] = {}
        if isinstance(message.content, str):
            changes["content"] = labels.hide(message.content)
        else:
            changes["content"] = [
                {**part, "text": labels.hide(part["text"])}
                if isinstance(part, dict) and isinstance(part.get("text"), str)
                else part
                for part in message.content
            ]
        return message.model_copy(update=changes)

    @staticmethod
    def restore(answer: AIMessage, labels: Labels) -> AIMessage:
        """Return the answer with the details. The original stays in it for the next question."""
        content: Any = answer.content
        if isinstance(content, str):
            content = labels.show(content)
        else:
            content = [
                {**part, "text": labels.show(part["text"])}
                if isinstance(part, dict) and isinstance(part.get("text"), str)
                else part
                for part in content
            ]
        calls = [{**call, "args": labels.show_all(call["args"])} for call in answer.tool_calls]
        return answer.model_copy(
            update={
                "content": content,
                "tool_calls": calls,
                "additional_kwargs": {**answer.additional_kwargs, _AS_SENT: answer},
            }
        )
