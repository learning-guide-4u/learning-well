# Lumi

A private desktop assistant that runs on your own machine.

- `server/`: Python and FastAPI backend
- `client/`: React and TypeScript frontend
- `docs/`: project documentation
- `scripts/`: helper scripts

## Requirements

Python 3.15.3, Node 26.15.1, npm 11.21.3 and Git.

## Set up

Run these in PowerShell from the project folder.

```powershell
cd server
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
cd ..\client
npm.cmd install
cd ..
```

## Run

Use two terminals.

```powershell
cd server
.venv\Scripts\python -m uvicorn app.main:app --reload
```

```powershell
cd client
npm.cmd run dev
```

- App: http://127.0.0.1:5173
- API documentation: http://127.0.0.1:8000/docs

## Check

```powershell
cd server
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m mypy
```

```powershell
cd client
npm.cmd run check
npm.cmd run build
```

To check the integrity of the project files, run `python scripts/verify.py` from the project folder.
It lists any file that is missing, different or unexpected.

See [docs/development.md](docs/development.md) for the folder structure and Git workflow.

mkdir lumi; cd lumi; git init -b main
git config user.name "Your Name"
git config user.email "your-email"
mkdir docs, scripts, server\tests, client\tests
"api\v1","core","models","repositories","schemas","services" | % { mkdir "server\app\$_" }
"api","app","assets","hooks","pages","store","styles","types","utils" | % { mkdir "client\src\$_" }
"atoms","molecules","organisms","templates" | % { mkdir "client\src\components\$_" }


git add -A
git commit -m "chore: initialise repository"
git switch -c dev
git switch -c chore/project-setup


Copy the rest, one commit per group

Copy these files	Then commit with
server/ (5): requirements.txt, requirements-dev.txt, pyproject.toml, app/main.py, tests/test_health.py	

chore(server): add FastAPI skeleton with health check

client/ (13): .prettierignore, .prettierrc.json, eslint.config.js, index.html, package.json, tsconfig.json, vite.config.ts, src/main.tsx, src/app/App.tsx, src/pages/HomePage.tsx, src/styles/global.scss, tests/App.test.tsx, tests/setup.ts	

chore(client): add React skeleton with atomic design folders

docs/ and scripts/ (3): docs/development.md, scripts/verify.py, scripts/files.txt	

docs: add development guide and integrity check



git add -A
git commit -m "message from the table"