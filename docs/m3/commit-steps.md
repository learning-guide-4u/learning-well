# M3 commit steps

How to add Milestone 3 as eleven small commits, each with one purpose, and release it. Run every command in
Git Bash from the project folder. Milestone 2 must be released first.

## 1. Create the branch

```bash
git switch dev
git switch -c feat/m3-calendar-files-api
```

## 2. Put the files in place

No file is deleted in this milestone, and no library is added.

**Replace** these files with their new content:

| Folder | Files |
|---|---|
| project folder | `README.md` |
| `docs` | `development.md`, `gap-log.md`, `shared-terms.md` |
| `server/app` | `cli.py`, `main.py` |
| `server/app/api` | `dependencies.py`, `errors.py`, `requests.py`, `v1/records.py` |
| `server/app/core` | `database.py`, `records.py`, `redaction.py` |
| `server/app/models` | `tables.py` |
| `server/app/repositories` | `records.py` |
| `server/app/services` | `sample_data.py` |
| `server/tests` | `conftest.py`, `test_api.py`, `test_database.py`, `test_keeping.py`, `test_sample_data.py`, `test_search.py`, `test_sessions.py` |
| `client` | `vite.config.ts` |
| `client/src/api` | `lumiApi.ts`, `request.ts` |
| `client/src/app` | `App.tsx` |
| `client/src/components/molecules` | `SegmentedControl/SegmentedControl.module.scss` |
| `client/src/components/organisms` | `CommandPalette/CommandPalette.tsx`, `ConflictDialog/ConflictDialog.tsx` |
| `client/src/hooks` | `useBrowser.ts` |
| `client/src/pages/AppFrame` | `AppFrame.tsx`, `Shortcuts.tsx` |
| `client/src/types` | `api.ts`, `failure.ts` |
| `client/src/utils` | `dates.ts`, `formatTime.ts`, `saveWithRetry.ts` |
| `client/tests` | `connect.test.tsx`, `notes.test.tsx`, `request.test.ts`, `setup.ts`, `tasks.test.tsx` |

**Add** these new files. A component name means its `.tsx` file and its `.module.scss` file, in a folder
with the same name:

| Folder | Files |
|---|---|
| `docs/m3` | `plan.md`, `design.md`, `commit-steps.md` |
| `server/app/api` | `protection.py`, `v1/calendar.py`, `v1/files.py`, `v1/hooks.py` |
| `server/app/core` | `boundary.py`, `phrases.py`, `repeats.py` |
| `server/app/migrations` | `step_0004_events.py`, `step_0005_folders.py`, `step_0006_hooks.py` |
| `server/app/repositories` | `folders.py`, `hooks.py` |
| `server/app/schemas` | `calendar.py`, `files.py`, `hooks.py` |
| `server/app/services` | `calendar.py`, `calendar_files.py`, `files.py`, `hooks.py` |
| `server/tests` | `test_calendar.py`, `test_calendar_files.py`, `test_files.py`, `test_hooks.py`, `test_phrases.py`, `test_protection.py`, `test_repeats.py`, `samples/records_format_2_events.json` |
| `client/src/components/organisms` | AllowedFolders, CalendarGrid, EventDetails, EventForm, FileBrowser, and also `EventForm/ScopeDialog.tsx` and `FileBrowser/FileDialog.tsx` |
| `client/src/hooks` | `useEvents.ts` |
| `client/src/pages` | CalendarPage, FilesPage |
| `client/src/utils` | `calendar.ts`, `events.ts`, `files.ts` |
| `client/tests` | `calendar.test.tsx`, `files.test.tsx` |

Not needed: `ill-no-folder.svg` in `client/src/assets/illustrations` is part of the asset pack. Keep the
original.

The three files in `migrations` must be exact, because they change the database. Several files have the
same name in different folders, such as `calendar.py` and `hooks.py`, so check the folder each time.

## 3. Check

Stop Lumi first.

```bash
cd server
.venv/Scripts/python -m pytest
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .
.venv/Scripts/python -m mypy
cd ../client
npm.cmd run check
npm.cmd run build
cd ..
```

Expected: **508 passed** for the server and **163 passed** for the client. Do not commit until both are
right.

If the client tests stop with "failed to find the runner", the folder was opened with a small `c:`. Run
`cd` with the full path and a capital `C:`, then try again.

## 4. Commit in this order

```bash
# 1
git add docs/m3/plan.md docs/gap-log.md docs/development.md
git commit -m "docs: add M3 plan and gap log"

# 2
git add server/app/core/{records,repeats,phrases,database}.py server/app/migrations server/app/models server/app/repositories/{records,hooks}.py server/tests/{conftest,test_repeats,test_database,test_keeping,test_search}.py server/tests/samples docs/shared-terms.md
git commit -m "feat(server): add repeating events and dates in words"

# 3
git add server/app/services/{calendar,calendar_files,sample_data}.py server/tests/{test_calendar_files,test_sample_data}.py
git commit -m "feat(server): add calendar rules and calendar file import"

# 4
git add server/app/core/redaction.py server/app/services/hooks.py server/app/cli.py
git commit -m "feat(server): tell local scripts about changes"

# 5
git add server/app/core/boundary.py server/app/repositories/folders.py server/app/services/files.py
git commit -m "feat(server): confine files to allowed folders"

# 6
git add -A server
git commit -m "feat(server): add calendar and file API with limits and versions"

# 7
git add client/src/{api,types,utils} client/src/hooks/useBrowser.ts client/vite.config.ts client/tests/{request.test,setup}.ts client/tests/{connect,notes,tasks}.test.tsx
git commit -m "feat(client): add calls and helpers for events and files"

# 8
git add client/src/components/organisms/{CalendarGrid,EventDetails,EventForm,ConflictDialog} client/src/hooks/useEvents.ts
git commit -m "feat(client): add calendar grid and event editor"

# 9
git add client/src/components/organisms/{AllowedFolders,FileBrowser} client/src/components/molecules
git commit -m "feat(client): add folder list and file browser"

# 10
git add -A client
git commit -m "feat(client): add calendar and files screens"

# 11
git add README.md docs/m3
git commit -m "docs: add M3 design note and guide"
```

Then run `git status`. It should say "nothing to commit, working tree clean".

## 5. Try it

Follow the demonstration in the [design note](design.md#demonstration). When Lumi starts for the first
time, it makes a backup of the database and then upgrades it. Your tasks and notes stay as they are.

## 6. Release the milestone

```bash
git switch dev
git merge --no-ff feat/m3-calendar-files-api -m "merge: M3 calendar, files and local API"
git branch -d feat/m3-calendar-files-api
git switch main
git merge --no-ff dev -m "release: M3 calendar, files and local API"
git tag m3
git switch dev
```

To publish it, run `git push origin main dev m3`.
