# M5 commit steps

How to add Milestone 5 as one branch with five commits, and release it. Run every command in Git Bash from the
project folder. Milestone 4 must be released first.

## 1. Create the branch

```bash
git switch dev
git switch -c feat/m5-models-assistants
```

## 2. Put the files in place

A name with ¹ means two files, `Name.tsx` and `Name.module.scss`, in a folder with this name.

**Replace** these files with their new content:

| Folder | Files |
|---|---|
| `docs` | `development.md`, `gap-log.md`, `shared-terms.md` |
| `server/app/api` | `dependencies.py`, `v1/chat.py`, `v1/system.py` |
| `server/app/core` | `database.py`, `records.py`, `redaction.py`, `settings.py` |
| `server/app/models` | `tables.py` |
| `server/app/schemas` | `system.py`, `work.py` |
| `server/app/services` | `calendar.py`, `chat.py`, `keeping.py`, `settings.py` |
| `server/app` | `cli.py`, `main.py` |
| `server/tests` | `conftest.py`, `test_api.py`, `test_chat.py`, `test_cli.py`, `test_database.py`, `test_hooks.py`, `test_sessions.py` |
| `client/src/api` | `lumiApi.ts`, `request.ts`, `workApi.ts` |
| `client/src/app` | `App.tsx` |
| `client/src/components/organisms` | ChatThread¹, `NavRail/NavRail.module.scss`, StatusMenu¹ |
| `client/src/hooks` | `useReply.ts` |
| `client/src/pages` | `AppFrame/AppFrame.tsx`, `CalendarPage/CalendarPage.tsx`, ChatPage¹ |
| `client/src/types` | `api.ts`, `work.ts` |
| `client/src/utils` | `settings.ts` |
| `client/tests` | `appFrame.test.tsx`, `chat.test.tsx`, `records.ts`, `server.ts` |
| `client` | AppShell¹ |
| project folder | `README.md`, `server/requirements.txt` |

**Add** these new files:

| Folder | Files |
|---|---|
| `docs/m5` | `commit-steps.md`, `design.md`, `plan.md` |
| `server/app/api` | `v1/models.py` |
| `server/app/core` | `providers.py` |
| `server/app/migrations` | `step_0008_models.py` |
| `server/app/repositories` | `usage.py` |
| `server/app/schemas` | `models.py` |
| `server/app/services` | `assistants.py`, `choices.py`, `compatible.py`, `gateway.py` |
| `server/tests` | `fake_models.py`, `samples/records_format_m5.json`, `test_assistants.py`, `test_gateway.py` |
| `client/src/api` | `modelsApi.ts` |
| `client/src/components/molecules` | SafeMarkdown¹ |
| `client/src/components/organisms` | CallList¹ |
| `client/src/pages` | `ModelsPage/CompareDialog.tsx`, `ModelsPage/ModelDialog.tsx`, ModelsPage¹, `UsagePage/CallTextDialog.tsx`, UsagePage¹ |
| `client/src/types` | `models.ts` |
| `client/src/utils` | `markdown.ts`, `money.ts` |
| `client/tests` | `markdown.test.tsx`, `models.test.tsx` |

The file in `migrations` must be exact, because it changes the database. `models.py` is there twice, in
`server/app/api/v1` and in `server/app/schemas`, so check the folder each time.

## 3. Install the new libraries

Stop Lumi first. The server needs four new libraries, which bring about 40 others along. The client needs none.

```bash
cd server
.venv/Scripts/python -m pip install -r requirements-dev.txt
cd ..
```

## 4. Check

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

Expected: **645 passed** for the server and **214 passed** for the client. Do not commit until both are right.

If the client tests stop with "failed to find the runner", the folder was opened with a small `c:`. Run `cd` with
the full path and a capital `C:`, then try again.

## 5. Commit

```bash
# 1
git add README.md docs
git commit -m "docs: add M5 plan, design note and guide"

# 2
git add server/requirements.txt server/app/{core,migrations,models,repositories}
git commit -m "feat(server): add providers, prices and usage records"

# 3
git add server
git commit -m "feat(server): add model gateway with fallback, and four assistants"

# 4
git add client/src/{api,components,hooks,types,utils}
git commit -m "feat(client): show answers safely, with action cards and costs"

# 5
git add client
git commit -m "feat(client): add models and usage screens"
```

Then run `git status`. It should say "nothing to commit, working tree clean".

`.env` must never appear in `git status`. It holds the keys, and it belongs in Lumi's own folder, not in the
project.

## 6. Try it

Add a key of any provider as the [README](../../README.md#language-models-and-keys) describes, and follow the
[demonstration](design.md#demonstration). When Lumi starts for the first time, it makes a backup of the database
and then upgrades it. Your data stays as it is.

## 7. Release

```bash
git switch dev
git merge --no-ff feat/m5-models-assistants -m "merge: M5 language models and assistants"
git switch main
git merge --no-ff dev -m "release: M5 language models and assistants"
git tag m5
git switch dev
```

## 8. Publish

```bash
git push origin main dev feat/m5-models-assistants m5
```
