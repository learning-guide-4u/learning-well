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
