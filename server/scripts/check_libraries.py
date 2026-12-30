"""Look up every library that Lumi uses in OSV, the open list of known security problems.

It checks what is really installed for the server, and the lock file of the client. Only the names
and versions of public libraries are sent. Exit code 0: nothing known, 1: a problem, 2: no answer.
"""

import json
import sys
from collections.abc import Sequence
from importlib.metadata import distributions
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

LOCK = Path(__file__).resolve().parent.parent.parent / "client" / "package-lock.json"
API = "https://api.osv.dev/v1"
AT_ONCE = 500
OWN = {"lumi-server", "lumi-client"}
ACCEPTED: dict[str, str] = {}
"""Known problems that cannot happen in Lumi, with the reason: {"GHSA-...": "why"}."""

type Library = tuple[str, str, str]


def used_by_server() -> set[Library]:
    found = {("PyPI", item.metadata["Name"], item.version) for item in distributions()}
    return {item for item in found if item[1] and item[1] not in OWN}


def used_by_client(lock: dict[str, Any]) -> set[Library]:
    return {
        ("npm", place.rpartition("node_modules/")[2], item["version"])
        for place, item in lock["packages"].items()
        if place and "version" in item and not item.get("link")
    }


def ask(path: str, body: object = None) -> Any:
    data = None if body is None else json.dumps(body).encode()
    request = Request(f"{API}/{path}", data, {"Content-Type": "application/json"})
    with urlopen(request, timeout=60) as answer:
        return json.load(answer)


def find_problems(libraries: Sequence[Library]) -> list[tuple[Library, str]]:
    found = []
    for first in range(0, len(libraries), AT_ONCE):
        part = libraries[first : first + AT_ONCE]
        queries = [
            {"package": {"ecosystem": system, "name": name}, "version": version.partition("+")[0]}
            for system, name, version in part
        ]
        results = ask("querybatch", {"queries": queries})["results"]
        for library, result in zip(part, results, strict=True):
            found += [(library, item["id"]) for item in result.get("vulns", [])]
    return found


def main() -> int:
    server = used_by_server()
    client = used_by_client(json.loads(LOCK.read_text("utf-8")))
    try:
        found = find_problems(sorted(server | client))
        details = {name: ask(f"vulns/{name}") for name in sorted({name for _, name in found})}
    except (URLError, TimeoutError, ValueError, KeyError) as error:
        print(f"The list could not be asked: {error}")
        return 2
    is_bad = False
    for (_, name, version), problem in found:
        reason = ACCEPTED.get(problem)
        is_bad |= reason is None
        says = details[problem].get("summary") or details[problem].get("details", "")[:200]
        print(f"{'ACCEPTED' if reason else 'PROBLEM'} {name} {version}: {problem} {says}")
        if reason:
            print(f"  Why it cannot happen here: {reason}")
    print(
        f"Checked {len(server)} Python and {len(client)} JavaScript libraries: "
        f"{len(found)} known problems."
    )
    return 1 if is_bad else 0


if __name__ == "__main__":
    sys.exit(main())
