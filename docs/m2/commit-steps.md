# M2 commit steps

How to add Milestone 2 as eleven small commits, each with one purpose, and release it. Run every command in
Git Bash from the project folder. Milestone 1 must be released first.

## 1. Create the branch

```bash
git switch dev
git switch -c feat/m2-data-tasks-notes
```

## 2. Put the files in place

**Delete** these two, because their folders now have other files:

- `server/app/models/.gitkeep`
- `server/app/repositories/.gitkeep`

**Replace** these files of Milestone 1 with their new content:

| Folder | Files |
|---|---|
| project folder | `README.md` |
| `docs` | `development.md`, `gap-log.md`, `shared-terms.md` |
| `server` | `requirements.txt` |
| `server/app` | `cli.py`, `main.py` |
| `server/app/api` | `dependencies.py`, `errors.py` |
| `server/app/core` | `observability.py`, `records.py`, `settings.py` |
| `server/tests` | `conftest.py`, `test_api.py`, `test_cli.py`, `test_records.py`, `samples/records_format_1.json` |
| `client` | `index.html`, `package.json`, `vite.config.ts` |
| `client/src/api` | `lumiApi.ts`, `request.ts`, `session.ts` |
| `client/src/app` | `App.tsx` |
| `client/src/components/atoms` | `Button/Button.tsx`, `Button/Button.module.scss`, `Select/Select.tsx` |
| `client/src/components/molecules` | `FormField/FormField.tsx`, `SegmentedControl/SegmentedControl.tsx` |
| `client/src/components/templates` | `AppShell/AppShell.tsx`, `AppShell/AppShell.module.scss` |
| `client/src/hooks` | `useBackendMonitor.ts` |
| `client/src/pages` | `AppFrame/AppFrame.tsx`, `SettingsPage/SettingsPage.tsx`, `SettingsPage/SettingsPage.module.scss` |
| `client/src/styles` | `global.scss` |
| `client/src/types` | `api.ts`, `failure.ts` |
| `client/src/utils` | `connection.ts`, `settings.ts` |
| `client/tests` | `setup.ts` |

**Add** these new files. A component name means its `.tsx` file and its `.module.scss` file, in a folder
with the same name:

| Folder | Files |
|---|---|
| `docs/m2` | `plan.md`, `design.md`, `commit-steps.md` |
| `server/app` | `api/v1/records.py`, `core/database.py`, `models/tables.py`, `repositories/records.py`, `schemas/records.py`, `services/keeping.py`, `services/sample_data.py` |
| `server/app/migrations` | `step_0001_records.py`, `step_0002_projects.py`, `step_0003_search.py` |
| `server/tests` | `test_database.py`, `test_keeping.py`, `test_record_store.py`, `test_records_api.py`, `test_sample_data.py`, `test_search.py`, `samples/records_format_2.json` |
| `client/public` | `robots.txt` |
| `client/src/components/atoms` | `Marked.tsx` (one file, without a folder) |
| `client/src/components/molecules` | Dialog, ListState, Pagination, SearchBox, WindowedList |
| `client/src/components/organisms` | CommandPalette, ConflictDialog, NoteEditor, NoteHistory, ProjectsDialog, TaskForm, TaskTable, Toaster |
| `client/src/pages` | NotesPage, TasksPage, TrashPage, and `AppFrame/Shortcuts.tsx` |
| `client/src/hooks` | `useBrowser.ts`, `useRecords.ts` |
| `client/src/utils` | `autosave.ts`, `compare.ts`, `dates.ts`, `draft.ts`, `saveWithRetry.ts`, `schema.ts`, `tasks.ts` |
| `client/tests` | `dates.test.ts`, `notes.test.tsx`, `records.ts`, `shortcuts.test.tsx`, `tasks.test.tsx` |

Not needed:

- `client/package-lock.json`: `npm install` updates it in the next step.
- `ill-conflict.svg`, `ill-empty-list.svg`, `ill-empty-search.svg` and `ill-error.svg` in
  `client/src/assets/illustrations`: they are part of the asset pack. Keep the originals.

The three files in `migrations` must be exact, because they change the database.

## 3. Install and check

```bash
cd server
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .
.venv/Scripts/python -m mypy
cd ../client
npm.cmd install
npm.cmd run check
npm.cmd run build
cd ..
```

Expected: **268 passed** for the server and **99 passed** for the client. Do not commit until both are
right.

If the client tests stop with "failed to find the runner", the folder was opened with a small `c:`. Run
`cd` with the full path and a capital `C:`, then try again.

## 4. Commit in this order

```bash
# 1
git add docs/m2/plan.md docs/gap-log.md docs/development.md
git commit -m "docs: add M2 plan and gap log"

# 2
git add -A server/requirements.txt server/app/core server/app/migrations server/app/models server/tests/{test_database,test_records}.py server/tests/samples docs/shared-terms.md
git commit -m "feat(server): add database with upgrades and backups"

# 3
git add -A server/app/repositories server/tests/{test_record_store,test_search}.py
git commit -m "feat(server): add records with history, conflicts and search"

# 4
git add server/app/services server/app/cli.py server/tests/{conftest,test_api,test_cli,test_sample_data}.py
git commit -m "feat(server): add keeping rules and sample data"

# 5
git add -A server
git commit -m "feat(server): add API for records, history and trash"

# 6
git add client/package.json client/package-lock.json client/vite.config.ts client/index.html client/public client/src/assets client/src/utils/{schema,connection}.ts client/src/api/session.ts
git commit -m "perf(client): serve the finished build and load less code"

# 7
git add client/src/{api,types,utils} client/src/hooks/useBrowser.ts client/tests/{dates.test,records,setup}.ts
git commit -m "feat(client): add calls, dates and autosave for records"

# 8
git add client/src/components/{atoms,molecules} client/src/styles
git commit -m "feat(client): add dialogs, list states and windowed list"

# 9
git add client/src/components/organisms client/src/hooks/useRecords.ts
git commit -m "feat(client): add task, note and quick menu components"

# 10
git add -A client
git commit -m "feat(client): add tasks, notes and trash screens with shortcuts"

# 11
git add README.md docs/m2
git commit -m "docs: add M2 design note and guide"
```

Then run `git status`. It should say "nothing to commit, working tree clean".

## 5. Try it

Follow the demonstration in the [design note](design.md#demonstration).

## 6. Release the milestone

```bash
git switch dev
git merge --no-ff feat/m2-data-tasks-notes -m "merge: M2 data layer, tasks, notes and history"
git branch -d feat/m2-data-tasks-notes
git switch main
git merge --no-ff dev -m "release: M2 data layer, tasks, notes and history"
git tag m2
git switch dev
```
