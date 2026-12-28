# M2 plan: data layer, tasks, notes and history

**Goal.** Lumi remembers everything safely. Tasks and notes are saved, searchable and recoverable, and
two people or programs changing the same item never lose each other's work.

## What we build

| Part | Outcome |
|---|---|
| Database | One SQLite file in the data folder for tasks, events, notes, projects, conversations, messages, workflows and memory |
| Structure changes | Numbered steps that go forward and back, with a backup before each upgrade |
| Data access | One simple interface to save, read, list, search, delete and restore |
| Links | A written rule for what happens to linked items when one is deleted |
| Search | Full-text search in notes, tasks and messages, and in older versions of them |
| History | Every version is kept with its time and author, and can be compared and restored |
| Two writers | Changes to different fields are combined. Changes to the same field are decided by the user |
| Keeping rules | Trash and old data are removed on a schedule that the user can see and change |
| Sample data | A command that loads the seed data, and can run twice without duplicates |
| Client | Tasks, notes, note history, trash and "changed elsewhere" screens |

**Stretch items included:** soft delete and restore, a structure change that converts existing data, a view
of what expires soon, undo for delete, and keyboard shortcuts.

**Extras included, because the parts are already being built:** a shortcut help window, a command palette
(Ctrl+K), and a windowed list tested with 10,000 rows.

## Key decisions

- **Tools:** SQLAlchemy for the database, Alembic for structure changes, SQLite's own FTS5 for search.
- **One table for all kinds of records.** The classes of M1 describe and check the content, so nothing is
  described twice, and later milestones can add new kinds easily.
- **A save is complete or did not happen.** Record, history and search change in one transaction.
- **History** stores a full copy of each version. It is simple, and restoring cannot fail halfway.
- **Conflicts:** each save names the version it started from. If someone else saved first, the changes are
  compared with that starting version. This is safer than "the last save wins", which loses work silently.
- **Retries:** each save carries its own id. The same id is never carried out twice.
- **Deleting** moves an item to the trash. Only the keeping rules remove it for good.

## Risks

| Risk | How we reduce it |
|---|---|
| The computer stops in the middle of a save | Transactions with full disk sync, tested by killing the process |
| An upgrade damages a year of data | Backup first, then upgrade in one transaction, tested with an older database |
| Deleting a project removes more than expected | Its tasks stay. The question before deleting says how many are affected |
| A cleaning rule removes something the user wanted | Old items go to the trash first, and the screen shows what expires soon |
| Autosave fills the history | Quick saves in a row are shown as one version, and thinned out after a day |
| Search stops working or finds deleted text | The index changes with the record, and is tested after every kind of change |
| Tests touch real user data | Every test uses its own temporary folder, and fails if it opens the real one |

## Assumptions

- One server uses the database at a time. Several requests and jobs inside it may write together.
- A year of use means thousands of records, not millions.
- Assistants and jobs arrive later. They will use the same data access and the same rules.

## What the brief does not say

The open points and our answers are in the [gap log](../gap-log.md). The main ones are how to combine
changes, how long to keep data, and what a deleted project takes with it.

## Done when

1. Everything saved is still there after the process is killed in the middle of a save.
2. A database from the previous release opens after an upgrade with nothing lost, and can go back.
3. Deleting a project leaves its tasks. Restoring it brings the links back.
4. A word that is only in an old version of a note can be found, and that version can be restored.
5. Two changes to different fields are both kept. Two changes to the same field show both versions.
6. A save that is sent three times creates one record and one version.
7. The user can see what will be removed, when and why, before it happens.
8. Search works with accents, Hindi text and symbols, and never fails on what the user types.
9. A list of 10,000 rows scrolls smoothly and draws only the rows in view.
10. Every list has its loading, empty, no results, error, offline and out-of-date state.
11. All M1 checks still pass.
