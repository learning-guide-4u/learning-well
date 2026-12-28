"""The allowed folders, with the traps of the sample data: neighbours, links and long names."""

import os
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core import boundary
from app.core.boundary import PathError, check_new_folder
from app.core.settings import SettingsStore

FOLDERS, FILES, TEXT = "/api/v1/folders", "/api/v1/files", "/api/v1/files/text"
LONG = "very-long-folder-chain-sample-notes-for-the-weekly-alpha-programme-review-meeting"
only_windows = pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has this")


@pytest.fixture
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The folder "files" of the sample data. Only "workspace" is allowed in the tests."""
    root = Path(os.path.realpath(tmp_path_factory.mktemp("seed"))) / "files"
    for name, text in {
        "accountant/bank-statement-sample.txt": "secret",
        "workspace-old/old-contacts.csv": "secret",
        "workspace/archive/.keep": "",
        "workspace/drafts/beacon-interim-report (1).md": "# Beacon\r\n\r\nDraft\r\n",
        "workspace/drafts/beacon-interim-report FINAL FINAL.md": "Final",
        "workspace/trip/café-reservation.txt": "Table for two",
        "workspace/trip/केरल सूची .txt": "छाता",
    }.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode())
    return root


@pytest.fixture
def work(client: TestClient, root: Path) -> Path:
    allow(client, root / "workspace", can_write=True)
    return root / "workspace"


def allow(client: TestClient, path: Path | str, can_write: bool = False) -> dict[str, Any]:
    response = client.post(FOLDERS, json={"path": str(path), "can_write": can_write})
    assert response.status_code == 200, response.text
    folder: dict[str, Any] = response.json()
    return folder


def names(client: TestClient, path: Path | str) -> list[str]:
    response = client.get(FILES, params={"path": str(path)})
    assert response.status_code == 200, response.text
    return [entry["name"] for entry in response.json()["entries"]]


def read(client: TestClient, path: Path | str) -> Any:
    return client.get(TEXT, params={"path": str(path)})


def write(client: TestClient, path: Path | str, text: str, base: str | None = None) -> Any:
    return client.put(TEXT, json={"path": str(path), "text": text, "base_version": base})


def link(place: Path, target: Path) -> None:
    """Make a link to a folder. Windows allows this kind without special rights."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(place))
    else:
        place.symlink_to(target)


def test_nothing_is_open_before_a_folder_is_allowed(client: TestClient, root: Path) -> None:
    assert client.get(FOLDERS).json() == {"folders": []}
    assert client.get(FILES, params={"path": str(root)}).status_code == 403


def test_an_allowed_folder_can_be_browsed(client: TestClient, work: Path) -> None:
    [folder] = client.get(FOLDERS).json()["folders"]
    assert (folder["path"], folder["can_write"], folder["is_there"]) == (str(work), True, True)

    assert names(client, work) == ["archive", "drafts", "trip"]
    assert names(client, work / "trip") == ["café-reservation.txt", "केरल सूची .txt"]
    found = client.get(FILES, params={"path": str(work / "archive")}).json()
    assert (found["root"], found["entries"][0]["is_hidden"]) == (str(work), True)
    assert read(client, work / "trip" / "केरल सूची .txt").json()["text"] == "छाता"


def test_outside_the_answer_is_always_the_same(client: TestClient, root: Path, work: Path) -> None:
    outside: list[Path | str] = [
        root,
        root / "accountant",
        root / "accountant/bank-statement-sample.txt",
        root / "accountant/no-such-file.txt",
        root / "no-such-folder",
        root / "workspace-old",  # It only begins with the same letters.
        root / "workspace-old/old-contacts.csv",
        f"{work}{os.sep}..{os.sep}accountant",
        f"{work}{os.sep}drafts{os.sep}..{os.sep}..{os.sep}accountant",
        "drafts",  # Not a full path.
        "~",
        f"{work}\0",
    ]
    answers = set()
    for path in outside:
        listed = client.get(FILES, params={"path": str(path)})
        opened, saved = read(client, path), write(client, path, "x")
        for response in (listed, opened, saved):
            error = response.json()["error"]
            answers.add((response.status_code, error["code"], error["message"]))
    message = "This is outside the folders that you allowed. Nothing was opened."
    assert answers == {(403, "outside_folders", message)}


@only_windows
def test_windows_spellings_do_not_open_a_way_out(
    client: TestClient, root: Path, work: Path
) -> None:
    secret = root / "accountant"
    for path in (
        f"\\\\?\\{secret}",
        f"\\\\.\\{secret}",
        f"//?/{secret}",
        f"\\\\localhost\\c$\\{str(secret)[3:]}",
        f"{work}\\trip\\café-reservation.txt:hidden",
        f"{work}\\NUL",
        f"{work}.",
        f"{work}\\trip \\café-reservation.txt",
        str(secret)[2:],
        f"{str(secret)[:2]}accountant",
    ):
        assert read(client, path).status_code == 403, path
    # These are only other spellings of the allowed folder.
    assert names(client, str(work).upper()) == names(client, str(work).replace("\\", "/"))
    assert names(client, f'"{work}"') == names(client, f"{work}\\drafts\\..")


def test_a_link_does_not_open_a_way_out(client: TestClient, root: Path, work: Path) -> None:
    link(work / "shortcut", root / "accountant")
    link(work / "inside", work / "trip")

    entries = client.get(FILES, params={"path": str(work)}).json()["entries"]
    kinds = {entry["name"]: (entry["kind"], entry["size"]) for entry in entries}
    assert kinds["shortcut"] == ("blocked", None)
    assert kinds["inside"] == ("folder", None)
    assert read(client, work / "shortcut" / "bank-statement-sample.txt").status_code == 403
    assert write(client, work / "shortcut" / "new.txt", "x").status_code == 403
    assert not (root / "accountant" / "new.txt").exists()
    assert "café-reservation.txt" in names(client, work / "inside")


def test_an_allowed_folder_that_becomes_a_link_is_closed(
    client: TestClient, root: Path, work: Path
) -> None:
    work.rename(root / "moved")
    [folder] = client.get(FOLDERS).json()["folders"]
    assert folder["is_there"] is False
    link(work, root / "accountant")
    assert read(client, work / "bank-statement-sample.txt").status_code == 403


def test_a_link_that_appears_while_a_file_is_opened_is_noticed(
    client: TestClient, root: Path, work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_stat = os.stat

    def swap(path: Any, **options: Any) -> os.stat_result:
        """Put a link in place just after the path was checked."""
        if str(path).endswith("bank-statement-sample.txt") and not (root / "moved").exists():
            (work / "trip").rename(root / "moved")
            link(work / "trip", root / "accountant")
        return real_stat(path, **options)

    (work / "trip" / "bank-statement-sample.txt").write_text("harmless")
    monkeypatch.setattr(os, "stat", swap)
    response = read(client, work / "trip" / "bank-statement-sample.txt")
    assert response.status_code == 403 and "secret" not in response.text


def test_very_long_paths_work(client: TestClient, work: Path) -> None:
    folder = work / "projects" / "alpha" / LONG / LONG / LONG
    exact = f"{boundary._EXACT}{folder}"
    os.makedirs(exact)
    assert len(str(folder)) > 260
    saved = write(client, folder / f"{LONG}.txt", "Everyone attended")
    assert saved.status_code == 200, saved.text
    assert names(client, folder) == [f"{LONG}.txt"]
    assert read(client, folder / f"{LONG}.txt").json()["text"] == "Everyone attended"


def test_lumis_own_folders_stay_closed(client: TestClient, store: SettingsStore) -> None:
    home, data = store.file.parent, store.current.data_folder
    for path in (home, data, data / "activity"):
        assert client.post(FOLDERS, json={"path": str(path)}).status_code == 422

    # The folder around them can be allowed, and they are still closed and not in the list.
    allow(client, home.parent, can_write=True)
    assert home.name not in names(client, home.parent)
    for path in (home / ".env", data / "lumi-data.json"):
        assert read(client, path).status_code == 403
        assert write(client, path, "x").status_code == 403


def test_folders_that_are_too_large_or_missing_are_refused(client: TestClient, root: Path) -> None:
    for path, reason in {
        str(root / "missing"): "no such folder",
        str(root / "accountant" / "bank-statement-sample.txt"): "no such folder",
        "workspace": "full path",
        str(Path.home()): "whole user folder",
        str(Path.home().parent): "whole user folder",
        Path.home().anchor: "whole user folder",
    }.items():
        response = client.post(FOLDERS, json={"path": path})
        assert response.status_code == 422, path
        [problem] = response.json()["error"]["fields"]
        assert problem["field"] == "path" and reason in problem["message"]
    with pytest.raises(PathError):
        check_new_folder("//server/share", [])


def test_read_only_and_the_inner_folder_decides(client: TestClient, work: Path) -> None:
    allow(client, work / "trip", can_write=False)
    refused = write(client, work / "trip" / "new.txt", "x")
    assert refused.status_code == 400 and "only read" in refused.json()["error"]["message"]
    assert write(client, work / "new.txt", "x").status_code == 200

    # Allowing it again only changes what Lumi may do there.
    allow(client, work / "trip", can_write=True)
    assert len(client.get(FOLDERS).json()["folders"]) == 2
    assert write(client, work / "trip" / "new.txt", "x").status_code == 200


def test_removing_a_folder_closes_it_and_keeps_its_files(client: TestClient, work: Path) -> None:
    [folder] = client.get(FOLDERS).json()["folders"]
    assert client.delete(f"{FOLDERS}/{folder['id']}").status_code == 204
    assert client.delete(f"{FOLDERS}/{folder['id']}").status_code == 404
    assert client.get(FILES, params={"path": str(work)}).status_code == 403
    assert (work / "trip" / "café-reservation.txt").exists()


def test_a_change_by_another_program_is_not_overwritten(client: TestClient, work: Path) -> None:
    file = work / "drafts" / "beacon-interim-report (1).md"
    opened = read(client, file).json()
    # The browser sends \n only. The line ends of the file stay as they are.
    saved = write(client, file, "# Beacon\n\nMine\n", opened["version"])
    assert saved.status_code == 200
    assert file.read_bytes() == b"# Beacon\r\n\r\nMine\r\n"
    retried = write(client, file, "# Beacon\n\nMine\n", opened["version"])
    assert retried.json() == saved.json()

    file.write_text("Theirs", encoding="utf-8")
    for base in (saved.json()["version"], None):
        refused = write(client, file, "Mine again", base)
        assert refused.status_code == 409
        assert refused.json()["error"]["code"] == "changed_elsewhere"
    assert file.read_text(encoding="utf-8") == "Theirs"
    file.unlink()
    assert write(client, file, "Mine again", saved.json()["version"]).status_code == 409
    assert not file.exists()


def test_a_failed_save_keeps_the_old_file(
    client: TestClient, work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = work / "trip" / "café-reservation.txt"
    opened = read(client, file).json()

    def fail(*_: Any) -> None:
        raise PermissionError

    monkeypatch.setattr(os, "replace", fail)
    assert write(client, file, "New", opened["version"]).status_code == 400
    assert file.read_text(encoding="utf-8") == "Table for two"
    assert names(client, work / "trip") == ["café-reservation.txt", "केरल सूची .txt"]


def test_encodings_and_files_that_are_not_text(client: TestClient, work: Path) -> None:
    for number, (content, text) in enumerate(
        (
            ("छाता".encode("utf-16"), "छाता"),
            (b"\xef\xbb\xbfcaf\xc3\xa9", "café"),
            (b"caf\xe9", "café"),
            (b"", ""),
        )
    ):
        file = work / f"{number}.txt"
        file.write_bytes(content)
        opened = read(client, file).json()
        assert opened["text"] == text
        assert write(client, file, f"{text}!", opened["version"]).status_code == 200
        assert file.read_bytes()[:3] == (content or b"!")[:3]
    (work / "photo.jpg").write_bytes(b"\xff\xd8\0\0")
    (work / "large.txt").write_bytes(b"x" * 1_000_001)
    reasons = {"photo.jpg": "text files", "large.txt": "too large", "trip": "a folder"}
    for name, reason in reasons.items():
        refused = read(client, work / name)
        assert refused.status_code == 400 and reason in refused.json()["error"]["message"]
    assert read(client, work / "missing.txt").status_code == 404
    assert client.get(FILES, params={"path": str(work / "large.txt")}).status_code == 400
