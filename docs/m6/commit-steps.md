# M5 and M6 commit steps

How to add Milestones 5 and 6 as two branches with five commits each. All files are put in place once, at the start.
The commands then choose which files belong to which milestone. Run every command in Git Bash from the project
folder. Milestone 4 must be released first.

Several files serve both milestones, such as `main.py`. They are committed with Milestone 5 and already hold the
lines for Milestone 6. So the tag `m5` shows the work of Milestone 5, but does not start on its own. To run Lumi,
use `m6` or `main`.

## 1. Create the first branch

```bash
git switch dev
git switch -c feat/m5-models-assistants
```

## 2. Put all files in place

A name with ¹ means two files, `Name.tsx` and `Name.module.scss`, in a folder with this name.

**Replace** these files with their new content:

| Folder | Files |
|---|---|
| `docs` | `development.md`, `gap-log.md`, `shared-terms.md` |
| `server/app/api` | `dependencies.py`, `v1/chat.py`, `v1/files.py`, `v1/system.py`, `v1/work.py` |
| `server/app/core` | `database.py`, `records.py`, `redaction.py`, `settings.py` |
| `server/app/models` | `tables.py` |
| `server/app/repositories` | `work.py` |
| `server/app/schemas` | `system.py`, `work.py` |
| `server/app/services` | `calendar.py`, `chat.py`, `files.py`, `keeping.py`, `settings.py`, `uploads.py` |
| `server/app` | `cli.py`, `main.py` |
| `server/tests` | `conftest.py`, `test_api.py`, `test_chat.py`, `test_cli.py`, `test_database.py`, `test_hooks.py`, `test_sessions.py`, `test_work.py` |
| `client/src/api` | `lumiApi.ts`, `request.ts`, `workApi.ts` |
| `client/src/app` | `App.tsx` |
| `client/src/components/organisms` | ChatThread¹, NavRail¹, StatusMenu¹, `UploadPanel/UploadPanel.tsx` |
| `client/src/components/templates` | AppShell¹ |
| `client/src/hooks` | `useLiveFeed.ts`, `useReply.ts` |
| `client/src/pages` | `AppFrame/AppFrame.tsx`, `CalendarPage/CalendarPage.tsx`, ChatPage¹, `JobsPage/JobsPage.tsx` |
| `client/src/types` | `api.ts`, `work.ts` |
| `client/src/utils` | `files.ts`, `settings.ts`, `work.ts` |
| `client/tests` | `appFrame.test.tsx`, `chat.test.tsx`, `records.ts`, `server.ts` |
| project folder | `README.md`, `server/requirements.txt` |

**Add** these new files:

| Folder | Files |
|---|---|
| `docs/m5` | `design.md`, `plan.md` |
| `docs/m6` | `commit-steps.md`, `design.md`, `plan.md` |
| `server/app/api` | `v1/documents.py`, `v1/models.py` |
| `server/app/core` | `providers.py` |
| `server/app/migrations` | `step_0008_models.py`, `step_0009_documents.py` |
| `server/app/repositories` | `documents.py`, `index.py`, `usage.py` |
| `server/app/schemas` | `documents.py`, `models.py` |
| `server/app/services` | `answers.py`, `assistants.py`, `choices.py`, `compatible.py`, `connections.py`, `contradictions.py`, `document_tools.py`, `gateway.py`, `knowledge.py`, `meaning.py`, `quality.py`, `readers.py`, `retrieval.py` |
| `server/tests` | `fake_models.py`, `sample_documents.py`, `samples/records_format_m5.json`, `test_answers.py`, `test_assistants.py`, `test_documents.py`, `test_gateway.py`, `test_readers.py` |
| `client/src/api` | `documentsApi.ts`, `modelsApi.ts` |
| `client/src/components/molecules` | SafeMarkdown¹ |
| `client/src/components/organisms` | CallList¹, ContradictionCard¹, PassageDialog¹ |
| `client/src/pages` | AskPage¹, DocumentsPage¹, `ModelsPage/CompareDialog.tsx`, `ModelsPage/ModelDialog.tsx`, ModelsPage¹, QualityPage¹, `UsagePage/CallTextDialog.tsx`, UsagePage¹ |
| `client/src/types` | `documents.ts`, `models.ts` |
| `client/src/utils` | `markdown.ts`, `money.ts` |
| `client/tests` | `documents.test.tsx`, `markdown.test.tsx`, `models.test.tsx` |

The files in `migrations` must be exact, because they change the database. Several files have the same name in
different folders, such as `models.py`, `documents.py` and `work.py`, so check the folder each time.

## 3. Install the new libraries

Stop Lumi first. This installs the libraries for both milestones. The server needs six new ones, which bring many
others along, so it can take some minutes. The client needs none.

```bash
cd server
.venv/Scripts/python -m pip install -r requirements-dev.txt
cd ..
```

## 4. Check everything once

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

Expected: **706 passed** for the server and **227 passed** for the client. Do not commit until both are right.
A yellow note of the build about the size of a file is fine.

If the client tests stop with "failed to find the runner", the folder was opened with a small `c:`. Run `cd` with
the full path and a capital `C:`, then try again.

## 5. Commit Milestone 5

Do not use `git add server`, `git add client` or `git add .` here. They would also take the files of Milestone 6.

```bash
# 1
git add README.md docs/*.md docs/m5
git commit -m "docs: add M5 plan, design note and guide"

# 2
git add server/requirements.txt server/app/{core,models} server/app/migrations/step_0008_models.py server/app/repositories/usage.py
git commit -m "feat(server): add providers, prices and usage records"

# 3
git add server/app/{main,cli}.py server/app/api/dependencies.py server/app/api/v1/{chat,models,system}.py
git add server/app/schemas/{models,system,work}.py
git add server/app/services/{assistants,calendar,chat,choices,compatible,gateway,keeping,settings}.py
git add server/tests/{conftest,fake_models,test_api,test_assistants,test_chat,test_cli,test_database,test_gateway,test_hooks,test_sessions}.py
git add server/tests/samples
git commit -m "feat(server): add model gateway with fallback, and four assistants"

# 4
git add client/src/api/{lumiApi,modelsApi,request,workApi}.ts client/src/components/{molecules,templates}
git add client/src/components/organisms/{CallList,ChatThread,StatusMenu} client/src/components/organisms/NavRail/NavRail.module.scss
git add client/src/hooks/useReply.ts client/src/types/{api,models,work}.ts client/src/utils/{markdown,money,settings}.ts
git commit -m "feat(client): show answers safely, with action cards and costs"

# 5
git add client/src/app client/src/pages/{AppFrame,CalendarPage,ChatPage,ModelsPage,UsagePage}
git add client/tests/{appFrame,chat,markdown,models}.test.tsx client/tests/{records,server}.ts
git commit -m "feat(client): add models and usage screens"
```

Now run `git status`. It still lists the files of Milestone 6, and that is right. **Do not commit them yet.**

## 6. Release Milestone 5

The files of Milestone 6 stay in the folder while the branch changes.

```bash
git switch dev
git merge --no-ff feat/m5-models-assistants -m "merge: M5 language models and assistants"
git switch main
git merge --no-ff dev -m "release: M5 language models and assistants"
git tag m5
git switch dev
```

## 7. Commit Milestone 6

```bash
git switch -c feat/m6-documents-answers

# 1
git add docs/m6/plan.md
git commit -m "docs: add M6 plan"

# 2
git add server/app/{migrations,repositories} server/app/services
git commit -m "feat(server): index documents and answer with checked sources"

# 3
git add server
git commit -m "feat(server): add document routes and tests"

# 4
git add client
git commit -m "feat(client): add documents, ask and quality screens"

# 5
git add docs
git commit -m "docs: add M6 design note"
```

Now `git status` should say "nothing to commit, working tree clean". `.env` must never appear there. It holds the
keys, and it belongs in Lumi's own folder, not in the project.

## 8. Release Milestone 6

```bash
git switch dev
git merge --no-ff feat/m6-documents-answers -m "merge: M6 documents and answers with sources"
git switch main
git merge --no-ff dev -m "release: M6 documents and answers with sources"
git tag m6
git switch dev
```

## 9. Try it

Download the model for the search by meaning once. It needs the internet and is about 90 MB:

```bash
cd server
.venv/Scripts/python -m app get-model
cd ..
```

Add a key as the [README](../../README.md#language-models-and-keys) describes. If it came with an address (base URL), it
needs three lines in `.env` in Lumi's own folder, exactly as they were given:

```text
LLM_API_KEY=your-key
LLM_BASE_URL=https://llm.example.com/v1
LLM_MODEL=@anthropic/claude-opus-5-6
```

To test the key, ask "Hello" in the chat, and then "What is on my calendar today?". Then follow the
demonstrations in the design notes of [M5](../m5/design.md#demonstration) and [M6](design.md#demonstration). When
Lumi starts for the first time, it makes a backup of the database and then upgrades it. Your data stays as it is.

## 10. Publish

```bash
git push origin main dev feat/m5-models-assistants feat/m6-documents-answers m5 m6
```

The two branches stay on GitHub, so that each milestone can be seen on its own.
