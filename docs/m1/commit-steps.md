# M1 commit steps

How to add Milestone 1 as ten small commits, each with one purpose, and release it. Run every command in
Git Bash from the project folder.

## 1. Create the branch

```bash
git switch dev
git switch -c feat/m1-foundation
```

## 2. Put the files in place

1. Add every file of the milestone, except these two:
   - `client/src/assets`: use the original `icons`, `brand`, `illustrations` and `tokens` folders from the
     asset pack.
   - `client/package-lock.json`: `npm install` updates it in the next step.
2. Delete these old files:
   - `server/tests/test_health.py`
   - `client/src/pages/HomePage.tsx` (the new one is in the `HomePage` folder)
   - `client/tests/App.test.tsx`
3. Delete the `.gitkeep` file from every folder that now has other files or folders with files:
   - `server/app/core`, `server/app/api/v1`, `server/app/schemas`, `server/app/services`
   - `client/src/api`, `assets`, `hooks`, `store`, `types`, `utils`
   - `client/src/components/atoms`, `molecules`, `organisms`, `templates`

   Keep it in `server/app/models` and `server/app/repositories`, which are still empty.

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

Expected: **178 passed** for the server and **55 passed** for the client. Do not commit until both are
right.

If the client tests stop with "failed to find the runner", the folder was opened with a small `c:`. Run
`cd` with the full path and a capital `C:`, then try again.

## 4. Commit in this order

```bash
# 1
git add docs/m1/plan.md docs/gap-log.md docs/development.md
git commit -m "docs: add M1 plan and gap log"

# 2
git add server/requirements.txt server/app/core/{errors,settings,data_folder}.py server/tests/{conftest,test_settings}.py
git commit -m "feat(server): add layered settings and data folder"

# 3
git add server/app/core/{redaction,observability,logs}.py server/tests/test_{redaction,observability,logs}.py
git commit -m "feat(server): add safe logging and activity record"

# 4
git add server/app/core/records.py server/tests/test_records.py server/tests/samples docs/shared-terms.md
git commit -m "feat(server): add shared record types"

# 5
git add -A server
git commit -m "feat(server): add local API, sign-in and commands"

# 6
git add client/package.json client/package-lock.json client/.prettierignore client/eslint.config.js client/vite.config.ts client/index.html client/src/assets
git commit -m "chore(client): add assets and libraries"

# 7
git add client/src/{api,store,types,utils} client/tests/{setup,server,connection.test,request.test}.ts
git commit -m "feat(client): add API layer and store"

# 8
git add client/src/components client/src/styles
git commit -m "feat(client): add shared components"

# 9
git add -A client
git commit -m "feat(client): add connect, home and settings screens"

# 10
git add README.md docs/m1
git commit -m "docs: add setup guide and M1 design note"
```

Then run `git status`. It should say "nothing to commit, working tree clean".

## 5. Try it

Follow the demonstration in the [design note](design.md#demonstration).

## 6. Release the milestone

```bash
git switch dev
git merge --no-ff feat/m1-foundation -m "merge: M1 foundation and connection"
git branch -d feat/m1-foundation
git switch main
git merge --no-ff dev -m "release: M1 foundation and connection"
git tag m1
git switch dev
```
