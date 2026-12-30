# M9 and M10 commit steps

How to add Milestones 9 and 10 as two branches with five commits each. All files are put in place once, at the start.
The commands then choose which files belong to which milestone. Run every command in Git Bash from the project
folder. Milestone 8 must be released first.

Several files serve both milestones, such as `main.py`. They are committed with Milestone 9 and already hold the
lines for Milestone 10. So the tag `m9` shows the work of Milestone 9, but does not start on its own. To run Lumi,
use `m10` or `main`.

## 1. Create the first branch

```bash
git switch dev
git switch -c feat/m9-assistants-workflows
```

## 2. Put all files in place

A name with ¹ means two files, `Name.tsx` and `Name.module.scss`, in a folder with this name.

**Replace** these files with their new content:

| Folder | Files |
|---|---|
| `docs` | `development.md`, `gap-log.md`, `shared-terms.md` |
| `server/app/api` | `dependencies.py`, `v1/chat.py`, `v1/records.py`, `v1/safety.py` |
| `server/app/core` | `database.py`, `records.py`, `rules.py`, `settings.py` |
| `server/app/models` | `tables.py` |
| `server/app/repositories` | `runs.py`, `safety.py`, `usage.py`, `work.py` |
| `server/app/schemas` | `records.py`, `work.py` |
| `server/app/services` | `assistants.py`, `chat.py`, `files.py`, `hooks.py`, `keeping.py`, `leaving.py`, `runs.py`, `safety.py` |
| `server/app` | `cli.py`, `main.py` |
| `server/tests` | `test_api.py`, `test_assistants.py`, `test_cli.py`, `test_database.py`, `test_keeping.py`, `test_leaving.py`, `test_records.py` |
| `client/src/api` | `lumiApi.ts` |
| `client/src/app` | `App.tsx` |
| `client/src/components/molecules` | Dialog¹, `SegmentedControl/SegmentedControl.module.scss` |
| `client/src/components/organisms` | `ApprovalCard/ApprovalCard.tsx`, ChatThread¹, NavRail¹, StatusMenu¹, `Toaster/Toaster.module.scss` |
| `client/src/components/templates` | AppShell¹ |
| `client/src/hooks` | `useLiveFeed.ts`, `useReply.ts` |
| `client/src/pages` | `AppFrame/AppFrame.tsx`, ChatPage¹, HomePage¹, `RulesPage/RulesPage.tsx`, `SettingsPage/SettingsPage.tsx`, `UsagePage/UsagePage.tsx` |
| `client/src/styles` | `_screens.scss`, `global.scss` |
| `client/src/types` | `models.ts`, `safety.ts`, `work.ts` |
| `client/src/utils` | `safety.ts`, `settings.ts`, `theme.ts`, `work.ts` |
| `client/tests` | `appFrame.test.tsx`, `chat.test.tsx`, `server.ts`, `settings.test.tsx` |
| `client` | `eslint.config.js`, `package-lock.json`, `package.json` |
| project folder | `.gitignore`, `README.md`, `server/pyproject.toml`, `server/requirements.txt` |

**Add** these new files:

| Folder | Files |
|---|---|
| `docs/m9` | `design.md`, `plan.md` |
| `docs/m10` | `commit-steps.md`, `design.md`, `plan.md`, `security-report.md` |
| `docs` | `guide.md` |
| `server/app/api` | `v1/extensions.py`, `v1/monitoring.py`, `v1/workflows.py`, `web.py` |
| `server/app/core` | `crashes.py`, `numbers.py`, `workflows.py` |
| `server/app/migrations` | `step_0012_workflows.py`, `step_0013_quality.py` |
| `server/app/repositories` | `evaluation.py`, `workflows.py` |
| `server/app/schemas` | `extensions.py`, `monitoring.py`, `workflows.py` |
| `server/app/services` | `drills.py`, `evaluation.py`, `extensions.py`, `monitoring.py`, `outside.py`, `router.py`, `routines.py`, `tools.py`, `triggers.py`, `workflows.py` |
| `server/app` | `evaluation/baseline.json`, `evaluation/cases.json`, `plugin_guard.py` |
| `server/tests` | `samples/records_format_m9.json`, `test_evaluation.py`, `test_extensions.py`, `test_monitoring.py`, `test_router.py`, `test_workflows.py` |
| `client/src/api` | `monitoringApi.ts`, `workflowsApi.ts` |
| `.github/workflows` | `checks.yml`, `release.yml` |
| `client/scripts` | `e2e.mjs`, `size.mjs` |
| `client/src/assets` | `icons/activity.svg`, `icons/menu.svg` |
| `server/scripts` | `build_package.py`, `check_libraries.py`, `demo.py` |
| `client/src/components/organisms` | `ChatThread/RoutePanel.tsx`, `FlowRun/FlowRun.module.scss`, `FlowRun/FlowRunView.tsx`, `FlowRun/StartFlow.tsx` |
| `client/src/pages` | AssistantsPage¹, `AssistantsPage/ExtensionForms.tsx`, BuilderPage¹, `BuilderPage/Canvas.tsx`, `BuilderPage/Fields.tsx`, `BuilderPage/StartPanel.tsx`, `BuilderPage/StepPanel.tsx`, `ChecksPage/CasesCard.tsx`, `ChecksPage/Checks.module.scss`, `ChecksPage/ChecksPage.tsx`, `ChecksPage/TestDialogs.tsx`, FlowHistoryPage¹, `MonitoringPage/CostChart.tsx`, `MonitoringPage/Monitoring.module.scss`, `MonitoringPage/MonitoringPage.tsx`, `MonitoringPage/MonitoringTabs.tsx`, WorkflowsPage¹ |
| `client/src/types` | `monitoring.ts`, `workflows.ts` |
| `client/src/utils` | `monitoring.ts`, `workflows.ts` |
| `client/tests` | `monitoring.test.tsx`, `workflows.test.tsx` |

The files in `migrations` must be exact, because they change the database. Several files have the same name in
different folders, such as `workflows.py`, `extensions.py`, `monitoring.py` and `evaluation.py`, so check the folder
each time. The folder `.github` begins with a dot. No new libraries are needed: the six
new lines in `requirements.txt` name some that others have already brought along.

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

Expected: **979 passed** for the server, which takes about nine minutes, and **286 passed** for the client. Do not commit
until both are right. A yellow note of the build about the size of a file is fine.

If the client tests stop with "failed to find the runner", the folder was opened with a small `c:`. Run `cd` with
the full path and a capital `C:`, then try again.

Two more checks are optional. The first measures the size of the build. The second goes through the main flows in Edge or
Chrome, with a server of its own and invented data, and takes about two minutes:

```bash
cd client
npm.cmd run size
npm.cmd run e2e
cd ..
```

## 4. Commit Milestone 9

Do not use `git add server`, `git add client` or `git add .` here. They would also take the files of Milestone 10.

```bash
# 1
git add README.md docs/{development,gap-log,shared-terms}.md docs/m9
git commit -m "docs: add M9 plan, design note and guide"

# 2
git add server/app/core/{database,records,rules,workflows}.py server/app/models server/app/migrations/step_0012_workflows.py
git add server/app/plugin_guard.py server/app/repositories/{runs,safety,usage,work,workflows}.py
git commit -m "feat(server): store assistants, tools, workflows and their runs"

# 3
git add server/app/{cli,main}.py server/app/api/dependencies.py server/app/api/v1/{chat,extensions,records,safety,workflows}.py
git add server/app/schemas/{extensions,records,work,workflows}.py
git add server/app/services/{assistants,chat,extensions,files,hooks,leaving,outside,router,routines,runs,safety,tools,triggers,workflows}.py
git add server/tests/{test_assistants,test_database,test_extensions,test_keeping,test_records,test_router,test_workflows}.py server/tests/samples
git commit -m "feat(server): add routing, own assistants, plug-ins and workflows"

# 4
git add client/src/api/{lumiApi,workflowsApi}.ts client/src/hooks client/src/types/{models,safety,work,workflows}.ts
git add client/src/utils/{safety,work,workflows}.ts client/src/components/organisms/{ApprovalCard,ChatThread,FlowRun}
git commit -m "feat(client): show the chosen assistant and the run of a workflow"

# 5
git add client/src/app client/src/components/organisms/NavRail/NavRail.tsx
git add client/src/pages/{AppFrame,AssistantsPage,BuilderPage,ChatPage,FlowHistoryPage,HomePage,RulesPage,UsagePage,WorkflowsPage}
git add client/tests/{chat.test.tsx,server.ts,workflows.test.tsx}
git commit -m "feat(client): add home, assistants and workflow screens"
```

Now run `git status`. It still lists the files of Milestone 10, and that is right. **Do not commit them yet.**

## 5. Release Milestone 9

The files of Milestone 10 stay in the folder while the branch changes.

```bash
git switch dev
git merge --no-ff feat/m9-assistants-workflows -m "merge: M9 own assistants and workflows"
git switch main
git merge --no-ff dev -m "release: M9 own assistants and workflows"
git tag m9
git switch dev
```

## 6. Commit Milestone 10

```bash
git switch -c feat/m10-monitoring-shipping

# 1
git add docs/m10/plan.md
git commit -m "docs: add M10 plan"

# 2
git add server/app
git commit -m "feat(server): add monitoring, quality tests, crash reports and drills"

# 3
git add client/src client/tests
git commit -m "feat(client): add monitoring and test screens, menu and looks"

# 4
git add .github .gitignore server client
git commit -m "build: add package, automatic checks and browser tests"

# 5
git add docs
git commit -m "docs: add M10 design note, security report and guide"
```

Now `git status` should say "nothing to commit, working tree clean". `.env` must never appear there. It holds the
keys, and it belongs in Lumi's own folder, not in the project.

## 7. Release Milestone 10

```bash
git switch dev
git merge --no-ff feat/m10-monitoring-shipping -m "merge: M10 monitoring, evaluation and shipping"
git switch main
git merge --no-ff dev -m "release: M10 monitoring, evaluation and shipping"
git tag m10
git switch dev
```

## 8. Try it

Stop Lumi if it still runs. The first command adds demo data, and the second starts Lumi. The build from step 3 must be
there.

```bash
cd server
.venv/Scripts/python -m scripts.demo
.venv/Scripts/python -m app start
```

At the first start, it makes a backup of the database and then upgrades it. Your data stays as it is. Then follow
the [guide](../guide.md), screen by screen.

## 9. Publish

```bash
git push origin main dev feat/m9-assistants-workflows feat/m10-monitoring-shipping m9 m10
```

The two branches stay on GitHub, so that each milestone can be seen on its own.

This push also starts the automatic checks. Look at the page **Actions** of the project on GitHub: a green tick means that
all passed. If the push is refused with a message about the "workflow scope", the saved sign-in may not change files in
`.github/workflows`. Sign in to GitHub again in the browser window that Git opens, or give the access token this right.
