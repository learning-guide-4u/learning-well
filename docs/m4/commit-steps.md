# M3 and M4 commit steps

How to add Milestones 3 and 4 as two branches with five commits each, and release each of them. Run every
command in Git Bash from the project folder. Milestone 2 must be released first.

Each file is put in place once. Only the six files in step 1.3 are opened a second time for Milestone 4. A
few files of Milestone 3 already hold small parts that Milestone 4 uses, such as its database tables.

No library is added.

# Part 1: Milestone 3

## 1.1 Create the branch

```bash
git switch dev
git switch -c feat/m3-calendar-files-api
```

## 1.2 Put the files in place

A name with ¹ means two files, `Name.tsx` and `Name.module.scss`, in a folder with this name.

**Replace** these files with their new content:

| Folder | Files |
|---|---|
| `docs` | `development.md`, `gap-log.md`, `shared-terms.md` |
| `server/app/api` | `requests.py`, `v1/records.py` |
| `server/app/core` | `database.py`, `records.py`, `redaction.py`, `settings.py` |
| `server/app/models` | `tables.py` |
| `server/app/repositories` | `records.py` |
| `server/app/schemas` | `records.py` |
| `server/app/services` | `sample_data.py` |
| `server/tests` | `conftest.py`, `test_api.py`, `test_database.py`, `test_keeping.py`, `test_sample_data.py`, `test_search.py`, `test_sessions.py` |
| `client/src/api` | `lumiApi.ts`, `request.ts` |
| `client/src/components/molecules` | `Banner/Banner.module.scss`, `Dialog/Dialog.module.scss`, `SegmentedControl/SegmentedControl.module.scss` |
| `client/src/components/organisms` | `CommandPalette/CommandPalette.tsx`, `ConflictDialog/ConflictDialog.tsx`, NavRail¹, `NoteEditor/NoteEditor.module.scss`, `SettingsTable/SettingsTable.module.scss`, `StatusMenu/StatusMenu.module.scss`, `TaskTable/TaskTable.module.scss`, `Toaster/Toaster.module.scss` |
| `client/src/hooks` | `useBrowser.ts` |
| `client/src/pages` | `AppFrame/Shortcuts.tsx`, `NotesPage/NotesPage.module.scss`, `SettingsPage/SettingsPage.module.scss`, `TrashPage/TrashPage.tsx` |
| `client/src/styles` | `global.scss` |
| `client/src/types` | `api.ts`, `failure.ts` |
| `client/src/utils` | `dates.ts`, `formatTime.ts`, `saveWithRetry.ts`, `settings.ts` |
| `client/tests` | `connect.test.tsx`, `notes.test.tsx`, `request.test.ts`, `setup.ts`, `tasks.test.tsx` |
| `client` | `eslint.config.js`, `src/components/templates/AppShell/AppShell.module.scss`, `vite.config.ts` |
| project folder | `README.md` |

**Add** these new files:

| Folder | Files |
|---|---|
| `docs/m3` | `design.md`, `plan.md` |
| `server/app/api` | `protection.py`, `v1/calendar.py`, `v1/files.py`, `v1/hooks.py` |
| `server/app/core` | `boundary.py`, `phrases.py`, `repeats.py` |
| `server/app/migrations` | `step_0004_events.py`, `step_0005_folders.py`, `step_0006_hooks.py`, `step_0007_jobs.py` |
| `server/app/repositories` | `folders.py`, `hooks.py` |
| `server/app/schemas` | `calendar.py`, `files.py`, `hooks.py` |
| `server/app/services` | `calendar.py`, `calendar_files.py`, `files.py`, `hooks.py` |
| `server/tests` | `samples/records_format_2_events.json`, `samples/records_format_m4.json`, `test_calendar.py`, `test_calendar_files.py`, `test_files.py`, `test_hooks.py`, `test_phrases.py`, `test_protection.py`, `test_repeats.py` |
| `client/src/components/organisms` | AllowedFolders¹, CalendarGrid¹, EventDetails¹, EventForm¹, `EventForm/ScopeDialog.tsx`, FileBrowser¹, `FileBrowser/FileDialog.tsx` |
| `client/src/hooks` | `useEvents.ts` |
| `client/src/pages` | CalendarPage¹, FilesPage¹ |
| `client/src/styles` | `_screens.scss` |
| `client/src/utils` | `calendar.ts`, `events.ts`, `files.ts` |
| `client/tests` | `calendar.test.tsx`, `files.test.tsx` |

`ill-no-folder.svg` in `client/src/assets/illustrations` is part of the asset pack. Keep the original.

The files in `migrations` must be exact, because they change the database. Several files have the same name
in different folders, such as `calendar.py` and `hooks.py`, so check the folder each time.

## 1.3 Six files without their last lines

Put these files in place too, but leave out the changes that are listed in step 2.3. There, a line with `+`
is not in the file yet, and a line with `-` still is.

- `server/app/main.py`
- `server/app/cli.py`
- `server/app/api/dependencies.py`
- `server/app/api/errors.py`
- `client/src/app/App.tsx`
- `client/src/pages/AppFrame/AppFrame.tsx`

## 1.4 Check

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

## 1.5 Commit

```bash
# 1
git add README.md docs
git commit -m "docs: add M3 plan, design note and guide"

# 2
git add server/app/{core,migrations,models,repositories}
git commit -m "feat(server): add repeating events and the tables for the next features"

# 3
git add server
git commit -m "feat(server): add calendar, allowed folders, scripts and API limits"

# 4
git add client/src/{api,components,hooks,types,utils} client/{eslint.config.js,vite.config.ts}
git commit -m "feat(client): add calendar grid, event editor and file browser"

# 5
git add client
git commit -m "feat(client): add calendar and files screens"
```

Then run `git status`. It should say "nothing to commit, working tree clean".

## 1.6 Release

```bash
git switch dev
git merge --no-ff feat/m3-calendar-files-api -m "merge: M3 calendar, files and local API"
git switch main
git merge --no-ff dev -m "release: M3 calendar, files and local API"
git tag m3
git switch dev
```

# Part 2: Milestone 4

## 2.1 Create the branch

```bash
git switch -c feat/m4-chat-jobs-uploads
```

## 2.2 Put the files in place

**Replace** these files with their new content:

| Folder | Files |
|---|---|
| `server/tests` | `test_cli.py` |
| `client/tests` | `server.ts`, `shortcuts.test.tsx` |

**Add** these new files:

| Folder | Files |
|---|---|
| `docs/m4` | `commit-steps.md`, `design.md`, `plan.md` |
| `server/app/api` | `v1/chat.py`, `v1/work.py` |
| `server/app/repositories` | `work.py` |
| `server/app/schemas` | `work.py` |
| `server/app/services` | `chat.py`, `jobs.py`, `schedules.py`, `uploads.py` |
| `server/tests` | `measure_import.py`, `test_chat.py`, `test_schedules.py`, `test_work.py` |
| `client/src/api` | `workApi.ts` |
| `client/src/components/organisms` | ChatThread¹, DueReminders¹, ReminderForm¹, UploadPanel¹ |
| `client/src/hooks` | `useLiveFeed.ts`, `useReply.ts`, `useUploads.ts` |
| `client/src/pages` | ChatPage¹, JobsPage¹, RemindersPage¹ |
| `client/src/types` | `work.ts` |
| `client/src/utils` | `work.ts` |
| `client/tests` | `chat.test.tsx`, `work.test.tsx` |

## 2.3 Add the last lines to the six files

In each block, `+` is a line to add, `-` is a line to remove, and the other lines only show the place.
`@@` means that some lines are skipped.

**`server/app/main.py`**

```diff
@@
 from contextlib import asynccontextmanager
+from datetime import UTC, datetime
 
@@
 from app.api.requests import RUN_ID_HEADER, RequestMiddleware
-from app.api.v1 import calendar, files, hooks, session, system
+from app.api.v1 import calendar, chat, files, hooks, session, system, work
 from app.api.v1 import records as record_routes
@@
 from app.repositories.records import RecordStore
+from app.repositories.work import Job, WorkStore
+from app.services.chat import ChatService, LocalHelper
 from app.services.files import FileService
 from app.services.hooks import HookRunner
+from app.services.jobs import JobRunner, LiveFeed, Report, Worker
 from app.services.keeping import keep_tidy
+from app.services.schedules import write_briefing
 from app.services.settings import follow_settings_file
+from app.services.uploads import UploadService
 
@@
     hook_store = HookStore(database)
+    work_store, feed = WorkStore(database), LiveFeed()
+    uploads = UploadService(store.current.data_folder, work_store, records, feed)
+    replies = ChatService(records, LocalHelper(records))
+
+    async def ring(job: Job, _: Report) -> str:
+        return ""  # The finished job is the reminder. Each window shows it until it was seen.
+
+    async def brief(job: Job, _: Report) -> str:
+        return await write_briefing(records, datetime.now(UTC), job.content["zone"])
+
+    workers = {
+        "reminder": Worker(ring, is_quick=True),
+        "briefing": Worker(brief, is_quick=True),
+        "import": Worker(uploads.import_documents),
+    }
+    jobs = JobRunner(work_store, store, feed, workers, uploads.tidy)
 
@@
             asyncio.create_task(HookRunner(hook_store, store).run()),
+            asyncio.create_task(jobs.run()),
         ]
@@
             task.cancel()
-        await asyncio.gather(*tasks, return_exceptions=True)
+        await asyncio.gather(*tasks, *replies.end_all(), return_exceptions=True)
+        uploads.close()
         await database.close()
@@
     app.state.hooks = hook_store
+    app.state.work = work_store
+    app.state.uploads = uploads
+    app.state.jobs = jobs
+    app.state.chat = replies
+
+    def end_streams() -> None:
+        feed.close()
+        replies.end_all()
+
+    app.state.end_streams = end_streams
     signer = SessionSigner(api_token)
@@
     v1.include_router(session.sign_in_router)
-    routers = (session, system, record_routes, calendar, files, hooks)
+    routers = (session, system, record_routes, calendar, files, hooks, chat, work)
     for router in (module.router for module in routers):
```

**`server/app/cli.py`**

```diff
@@
 from pathlib import Path
+from types import FrameType
 from urllib.parse import urlencode, urlsplit
@@
         logger.warning(
-            "The LLM key is missing, so chats will not work. Add %s to %s and restart Lumi.",
+            "The LLM key is missing, so a chat only searches your notes and tasks. "
+            "Add %s to %s and restart Lumi.",
             " or ".join(LLM_KEY_VARIABLES),
@@
     # Requests are recorded by Lumi itself, so the web server does not log them.
-    uvicorn.run(
-        create_app(store, api_token, llm_key_present),
+    app = create_app(store, api_token, llm_key_present)
+    config = uvicorn.Config(
+        app,
         host=HOST,
@@
         access_log=False,
+        timeout_graceful_shutdown=2,
     )
+    LumiServer(config).run()
+
+
+class LumiServer(uvicorn.Server):
+    """Ends the live feed and the open replies first, so that stopping Lumi is quick."""
+
+    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
+        self.config.app.state.end_streams()  # type: ignore[union-attr]
+        super().handle_exit(sig, frame)
```

**`server/app/api/dependencies.py`**

```diff
@@
-"""What the routes share: the access check, the settings, the records, files and hooks."""
+"""What the routes share: the access check, the settings, and the parts of Lumi that do the work."""
 
@@
 from app.repositories.records import RecordStore
+from app.repositories.work import WorkStore
+from app.services.chat import ChatService
 from app.services.files import FileService
+from app.services.jobs import JobRunner
+from app.services.uploads import UploadService
 
@@
 Hooks = Annotated[HookStore, Depends(get_hooks)]
+
+
+def get_work(request: Request) -> WorkStore:
+    work: WorkStore = request.app.state.work
+    return work
+
+
+Work = Annotated[WorkStore, Depends(get_work)]
+
+
+def get_jobs(request: Request) -> JobRunner:
+    jobs: JobRunner = request.app.state.jobs
+    return jobs
+
+
+Jobs = Annotated[JobRunner, Depends(get_jobs)]
+
+
+def get_uploads(request: Request) -> UploadService:
+    uploads: UploadService = request.app.state.uploads
+    return uploads
+
+
+Uploads = Annotated[UploadService, Depends(get_uploads)]
+
+
+def get_chat(request: Request) -> ChatService:
+    chat: ChatService = request.app.state.chat
+    return chat
+
+
+Chat = Annotated[ChatService, Depends(get_chat)]
```

**`server/app/api/errors.py`**

```diff
@@
 from app.services.files import FileChangedError
+from app.services.uploads import PieceError
 
@@
 
+    @app.exception_handler(PieceError)
+    async def wrong_piece(_: Request, error: PieceError) -> JSONResponse:
+        return error_response(409, ErrorCode.CHANGED_ELSEWHERE, str(error))
+
     @app.exception_handler(OutsideError)
```

**`client/src/app/App.tsx`**

```diff
@@
 const FilesPage = lazy(() => import('@/pages/FilesPage/FilesPage'));
+const ChatPage = lazy(() => import('@/pages/ChatPage/ChatPage'));
+const JobsPage = lazy(() => import('@/pages/JobsPage/JobsPage'));
+const RemindersPage = lazy(() => import('@/pages/RemindersPage/RemindersPage'));
 const TrashPage = lazy(() => import('@/pages/TrashPage/TrashPage'));
@@
         <Route path="/files" element={<FilesPage />} />
+        <Route path="/chat" element={<ChatPage />} />
+        <Route path="/reminders" element={<RemindersPage />} />
+        <Route path="/jobs" element={<JobsPage />} />
         <Route path="/trash" element={<TrashPage />} />
```

**`client/src/pages/AppFrame/AppFrame.tsx`**

```diff
@@
 import { Outlet, useLocation } from 'react-router';
+import { useMarkSeenMutation } from '@/api/workApi';
 import type { Tone } from '@/components/atoms/Pill/Pill';
@@
 import { AppShell } from '@/components/templates/AppShell/AppShell';
+import { DueReminders } from '@/components/organisms/DueReminders/DueReminders';
 import { useBackendMonitor } from '@/hooks/useBackendMonitor';
+import { useLiveFeed } from '@/hooks/useLiveFeed';
 import type { ConnectionStatus } from '@/store/connectionSlice';
@@
 import { formatTime } from '@/utils/formatTime';
+import { saveWithRetry } from '@/utils/saveWithRetry';
 import { describeSetting } from '@/utils/settings';
@@
     { path: '/', label: 'Home', icon: 'sparkles' },
+    { path: '/chat', label: 'Chat', icon: 'message-square' },
     { path: '/tasks', label: 'Tasks', icon: 'list-checks' },
@@
   ],
+  [
+    { path: '/reminders', label: 'Reminders', icon: 'bell-ring' },
+    { path: '/jobs', label: 'Jobs', icon: 'timer' },
+  ],
   [
@@
   const [open, setOpen] = useState<OpenWindow>(null);
+  const { active, unseen } = useLiveFeed();
+  const [markSeen] = useMarkSeenMutation();
+  const navigation = NAVIGATION.map((group) =>
+    group.map((item) => (item.path === '/jobs' ? { ...item, badge: active } : item)),
+  );
   const page = NAVIGATION.flat().find(({ path }) => path === pathname);
@@
       message:
-        'Add your key to the backend’s .env file and restart it. Chats will not work until then.',
+        'Add your key to the backend’s .env file and restart it. Until then, a chat only searches your notes and tasks.',
       steps: [
@@
       title={page?.label ?? 'Lumi'}
-      navigation={NAVIGATION}
+      navigation={navigation}
       isReady={isReady}
@@
       <Toaster>
+        <DueReminders
+          reminders={unseen}
+          onSeen={({ id }) => void saveWithRetry(() => markSeen(id))}
+        />
         <Suspense>
```

## 2.4 Check

Run the same commands as in step 1.4.

Expected: **567 passed** for the server and **184 passed** for the client.

## 2.5 Commit

```bash
# 1
git add docs/m4/plan.md
git commit -m "docs: add M4 plan"

# 2
git add server/app/repositories server/app/services/{jobs,schedules,uploads}.py server/tests/{test_schedules,measure_import}.py
git commit -m "feat(server): add job queue, reminders and uploads"

# 3
git add server
git commit -m "feat(server): stream chat replies and live news"

# 4
git add client
git commit -m "feat(client): add chat, jobs and reminders screens"

# 5
git add docs
git commit -m "docs: add M4 design note"
```

Then run `git status`. It should say "nothing to commit, working tree clean".

## 2.6 Try it

Follow the demonstrations in the design notes of [M3](../m3/design.md#demonstration) and
[M4](design.md#demonstration). When Lumi starts for the first time, it makes a backup of the database and
then upgrades it. Your tasks and notes stay as they are.

## 2.7 Release

```bash
git switch dev
git merge --no-ff feat/m4-chat-jobs-uploads -m "merge: M4 chat, jobs and uploads"
git switch main
git merge --no-ff dev -m "release: M4 chat, jobs and uploads"
git tag m4
git switch dev
```

## 3. Publish

```bash
git push origin main dev feat/m3-calendar-files-api feat/m4-chat-jobs-uploads m3 m4
```

The two branches stay on GitHub, so that each milestone can be seen on its own.
