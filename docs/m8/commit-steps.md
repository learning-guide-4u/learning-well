# M7 and M8 commit steps

How to add Milestones 7 and 8 as two branches with five commits each. All files are put in place once, at the start.
The commands then choose which files belong to which milestone. Run every command in Git Bash from the project
folder. Milestone 6 must be released first.

Several files serve both milestones, such as `main.py`. They are committed with Milestone 7 and already hold the
lines for Milestone 8. So the tag `m7` shows the work of Milestone 7, but does not start on its own. To run Lumi,
use `m8` or `main`.

## 1. Create the first branch

```bash
git switch dev
git switch -c feat/m7-runs-memory
```

## 2. Put all files in place

A name with ¹ means two files, `Name.tsx` and `Name.module.scss`, in a folder with this name.

**Replace** these files with their new content:

| Folder | Files |
|---|---|
| `docs` | `development.md`, `gap-log.md`, `shared-terms.md` |
| `server/app/api` | `dependencies.py`, `requests.py`, `v1/chat.py`, `v1/documents.py`, `v1/work.py` |
| `server/app/core` | `database.py`, `records.py`, `settings.py` |
| `server/app/models` | `tables.py` |
| `server/app/repositories` | `documents.py`, `index.py`, `records.py`, `usage.py`, `work.py` |
| `server/app/schemas` | `documents.py`, `work.py` |
| `server/app/services` | `answers.py`, `assistants.py`, `calendar_files.py`, `contradictions.py`, `document_tools.py`, `files.py`, `gateway.py`, `hooks.py`, `jobs.py`, `keeping.py`, `knowledge.py`, `retrieval.py`, `settings.py` |
| `server/app` | `cli.py`, `main.py` |
| `server/tests` | `conftest.py`, `test_answers.py`, `test_assistants.py`, `test_database.py`, `test_gateway.py`, `test_work.py` |
| `client/src/api` | `lumiApi.ts`, `request.ts`, `workApi.ts` |
| `client/src/app` | `App.tsx` |
| `client/src/components/atoms` | Pill¹, TextInput¹ |
| `client/src/components/molecules` | Banner¹, `ListState/ListState.tsx` |
| `client/src/components/organisms` | `ChatThread/ChatThread.tsx`, NavRail¹ |
| `client/src/hooks` | `useLiveFeed.ts` |
| `client/src/pages` | `AppFrame/AppFrame.tsx`, `AskPage/AskPage.tsx`, ChatPage¹, TrashPage¹, `UsagePage/UsagePage.tsx` |
| `client/src/types` | `api.ts`, `documents.ts`, `models.ts`, `work.ts` |
| `client/src/utils` | `settings.ts`, `work.ts` |
| `client/tests` | `documents.test.tsx`, `server.ts`, `work.test.tsx` |
| `client` | `vite.config.ts` |
| project folder | `README.md` |

**Add** these new files:

| Folder | Files |
|---|---|
| `docs/m7` | `design.md`, `plan.md` |
| `docs/m8` | `commit-steps.md`, `design.md`, `plan.md`, `security-review.md` |
| `server/app/api` | `v1/runs.py`, `v1/safety.py` |
| `server/app/core` | `rules.py` |
| `server/app/migrations` | `step_0010_runs.py`, `step_0011_safety.py` |
| `server/app/repositories` | `memories.py`, `runs.py`, `safety.py` |
| `server/app/schemas` | `runs.py`, `safety.py` |
| `server/app/services` | `emails.py`, `leaving.py`, `meetings.py`, `memories.py`, `runs.py`, `safety.py`, `shield.py`, `slides.py` |
| `server/tests` | `samples/records_format_m7.json`, `test_leaving.py`, `test_memories.py`, `test_runs.py`, `test_safety.py`, `test_shield.py` |
| `client/src/api` | `runsApi.ts`, `safetyApi.ts` |
| `client/src/components/organisms` | ApprovalCard¹, `ApprovalCard/ApprovalPopup.tsx`, RunPanel¹ |
| `client/src/pages` | ApprovalsPage¹, AuditPage¹, DraftsPage¹, `DraftsPage/EmailResult.tsx`, MeetingsPage¹, MemoryPage¹, PrivacyPage¹, RulesPage¹, `RunsPage/CompareRuns.tsx`, RunsPage¹ |
| `client/src/types` | `runs.ts`, `safety.ts` |
| `client/src/utils` | `runs.ts`, `safety.ts` |
| `client/tests` | `runs.test.tsx`, `safety.test.tsx` |

The files in `migrations` must be exact, because they change the database. Several files have the same name in
different folders, such as `runs.py`, `safety.py`, `memories.py` and `settings.py`, so check the folder each time.
No new libraries are needed.

## 3. Check everything once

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

Expected: **842 passed** for the server, which takes about six minutes, and **256 passed** for the client. Do not commit
until both are right. A yellow note of the build about the size of a file is fine.

If the client tests stop with "failed to find the runner", the folder was opened with a small `c:`. Run `cd` with
the full path and a capital `C:`, then try again.

## 4. Commit Milestone 7

Do not use `git add server`, `git add client` or `git add .` here. They would also take the files of Milestone 8.

```bash
# 1
git add README.md docs/*.md docs/m7
git commit -m "docs: add M7 plan, design note and guide"

# 2
git add server/app/core/{database,records,settings}.py server/app/models server/app/migrations/step_0010_runs.py
git add server/app/repositories/{memories,records,runs,usage,work}.py
git commit -m "feat(server): store runs, steps, promises and memories"

# 3
git add server/app/main.py server/app/api/dependencies.py server/app/api/v1/{chat,runs,work}.py
git add server/app/schemas/{runs,work}.py
git add server/app/services/{assistants,contradictions,emails,gateway,hooks,meetings,memories,runs,slides}.py
git add server/tests/{test_database,test_gateway,test_memories,test_runs,test_work}.py server/tests/samples
git commit -m "feat(server): add meeting, slides and email assistants, and memory"

# 4
git add client/vite.config.ts client/src/api/{lumiApi,runsApi,workApi}.ts client/src/hooks
git add client/src/components/atoms/TextInput client/src/components/molecules/ListState client/src/components/organisms/RunPanel
git add client/src/types/{api,models,runs,work}.ts client/src/utils/{runs,settings,work}.ts
git commit -m "feat(client): show the steps, state and result of a run"

# 5
git add client/src/app client/src/pages/{AppFrame,ChatPage,DraftsPage,MeetingsPage,MemoryPage,RunsPage,UsagePage}
git add client/tests/runs.test.tsx
git commit -m "feat(client): add meeting notes, slides, runs and memory screens"
```

Now run `git status`. It still lists the files of Milestone 8, and that is right. **Do not commit them yet.**

## 5. Release Milestone 7

The files of Milestone 8 stay in the folder while the branch changes.

```bash
git switch dev
git merge --no-ff feat/m7-runs-memory -m "merge: M7 assistants in steps and memory"
git switch main
git merge --no-ff dev -m "release: M7 assistants in steps and memory"
git tag m7
git switch dev
```

## 6. Commit Milestone 8

```bash
git switch -c feat/m8-safety-trust

# 1
git add docs/m8/plan.md
git commit -m "docs: add M8 plan"

# 2
git add server/app/{core,migrations,repositories,services}
git commit -m "feat(server): add rules, approvals, sealed log, hidden details and erasing"

# 3
git add server
git commit -m "feat(server): add safety routes, commands and tests"

# 4
git add client
git commit -m "feat(client): add approvals, rules, audit log and privacy screens"

# 5
git add docs
git commit -m "docs: add M8 design note and security review"
```

Now `git status` should say "nothing to commit, working tree clean". `.env` must never appear there. It holds the
keys, and it belongs in Lumi's own folder, not in the project.

## 7. Release Milestone 8

```bash
git switch dev
git merge --no-ff feat/m8-safety-trust -m "merge: M8 safety, control and trust"
git switch main
git merge --no-ff dev -m "release: M8 safety, control and trust"
git tag m8
git switch dev
```

## 8. Try it

Start Lumi as the [README](../../README.md#run) describes. When it starts for the first time, it makes a backup of the
database and then upgrades it. Your data stays as it is. Then follow the demonstrations in the design notes of
[M7](../m7/design.md#demonstration) and [M8](design.md#demonstration).

Try "Erase everything" only with test data. To keep it apart from your own, set `LUMI_HOME` to another folder, run
`setup` there and start Lumi from the same terminal:

```bash
cd server
export LUMI_HOME="$HOME/lumi-test"
.venv/Scripts/python -m app setup
.venv/Scripts/python -m app run
```

## 9. Publish

```bash
git push origin main dev feat/m7-runs-memory feat/m8-safety-trust m7 m8
```

The two branches stay on GitHub, so that each milestone can be seen on its own.
