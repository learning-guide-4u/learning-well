# Lumi

A private desktop assistant that runs on your own machine.

- `server/`: Python and FastAPI backend
- `client/`: React and TypeScript frontend
- `docs/`: project documentation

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

Then prepare Lumi. This creates your API token and data folder.

```powershell
cd server
.venv\Scripts\python -m app setup
```

To keep your data somewhere else, add `--data-folder D:\LumiData`.

## Run

Use two terminals.

```powershell
cd server
.venv\Scripts\python -m app run
```

```powershell
cd client
npm.cmd run dev
```

Then open Lumi from a third terminal. The browser opens already signed in.

```powershell
cd server
.venv\Scripts\python -m app open
```

- App: http://127.0.0.1:5173. To sign in without the command, enter the address `127.0.0.1:8000` and
  your access token, which is `LUMI_API_TOKEN` in `.env`. Copy only the part after `=`.
- API documentation: http://127.0.0.1:8000/docs

## Settings

Lumi keeps its settings in the `.lumi` folder in your home folder. Set `LUMI_HOME` to use another
folder.

| File | Contents |
|---|---|
| `.env` | Secrets, such as the API token. Never share it. |
| `settings.json` | Your settings, such as `{ "log_level": "debug" }` |
| `data/` | Your data, unless you chose another folder |

| Setting | Default | Allowed | A change applies |
|---|---|---|---|
| `request_timeout_seconds` | 30 | 1 to 300 | At once |
| `log_level` | `info` | `debug`, `info`, `warning`, `error` | At once |
| `api_port` | 8000 | 1024 to 65535 | After a restart |
| `data_folder` | `data` in `.lumi` | Any full path | After a restart |
| `allowed_origins` | `http://127.0.0.1:5173`, `http://localhost:5173` | Addresses on this computer | After a restart |

`allowed_origins` lists the web addresses that the client may run on. Change it only if you run the
client on another port. In the environment, separate the addresses with commas.

If a setting has several values, the first of these wins:

1. Command line: `python -m app run --set log_level=debug`
2. Environment or `.env`: `LUMI_LOG_LEVEL=debug`
3. `settings.json`
4. Default

You can also change settings through the API or by editing the file. Lumi checks the file every second.
If an edit is wrong, Lumi keeps the last good values and explains the problem.

A restart is needed only for settings that the app is built around when it starts. To see every value
and its source, run `python -m app settings`.

**LLM key:** add the key of your provider to `.env` as `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY` or
`OPENAI_API_KEY`, then restart Lumi. Lumi starts without a key, but reports that it is missing.

**To move your data:** stop Lumi, move the folder, run
`python -m app setup --data-folder <new folder>` and start Lumi again.

**On a shared computer:** Lumi never shows or logs your secrets, but anyone using your system account
can open your files. Give other people their own account.

## API

| Request | Purpose | Session |
|---|---|---|
| `GET /health` | Check that Lumi is running | No |
| `POST /api/v1/session` | Sign in: `{ "api_token": "..." }` | No |
| `POST /api/v1/session/link` | Sign in with the code from the `open` command: `{ "code": "..." }` | No |
| `POST /api/v1/session/renew` | Exchange the session for a newer one | Yes |
| `GET /api/v1/status` | Check the session, the LLM key and the settings file | Yes |
| `GET /api/v1/settings` | See each setting and its source | Yes |
| `PATCH /api/v1/settings` | Change settings: `{ "changes": { "log_level": "debug" } }` | Yes |

**Signing in:** send `LUMI_API_TOKEN` from `.env` once to `POST /api/v1/session`. The answer has an
`access_token`, which is a signed session token (JWT). Send it with every other request, as
`Authorization: Bearer <access_token>`. The API token itself does not open them.

A session lasts 24 hours. Renewing extends it, up to 7 days after signing in. To end all sessions at
once, change `LUMI_API_TOKEN` and restart Lumi.

The `open` command makes a link with a code in it. The code works once and only for a minute, and the app
exchanges it for a session. The API token is never in the link.

To try the API, open http://127.0.0.1:8000/docs. Run `POST /api/v1/session`, copy the `access_token`,
choose **Authorize** and paste it. The page loads nothing from the internet.

Every error has the same shape: a fixed `code`, a `message`, any wrong `fields`, and a `run_id`. Use the
`run_id` with the `activity` command to see what happened. It is also in the `X-Run-Id` header of every
API answer.

## Privacy in the browser

- The API token is used once to sign in and is not kept. The session stays in the session storage of one
  browser tab and is cleared when the tab closes. Neither is ever put in the address bar, the logs or
  the app's shared state. A sign-in link holds only a code, which the app removes from the address bar
  at once.
- The app talks only to Lumi on this computer. The page tells the browser to block everything else,
  and the tests fail if the app calls any other address.

## Logs

Lumi writes what it does to `logs/lumi.log` in your data folder, one entry per line. It keeps the
last four files of about 5 MB each. For more detail, set `log_level` to `debug`.

Keys, tokens, card and phone numbers, email addresses and similar details are replaced with
`[hidden]`. Names cannot be recognised reliably, so code must never log what the user wrote.

## Activity

Lumi records every run, such as a start-up, in `activity/` in your data folder. There is one folder
per day (UTC) and one file per run, named after the run's id. Each line is one entry with the time,
status, duration, any cost and other measures. The log entries of a run carry the same id.

```powershell
.venv\Scripts\python -m app activity
.venv\Scripts\python -m app activity <run id>
```

The first command lists the latest runs and shows the folder. The second shows the steps of one run.
A step marked `unfinished` is still running or was stopped suddenly.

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

No test needs the internet or an LLM. The first screen loads about 165 KB of compressed code. The limit
is 350 KB. It appears in under 1 second on a normal laptop. The limit is 2.5 seconds.

For a guided demonstration, follow the steps in the [M1 design note](docs/m1/design.md#demonstration).

See [docs/development.md](docs/development.md) for the folder structure and Git workflow.
See [docs/shared-terms.md](docs/shared-terms.md) for what a task, event, note, conversation and message are.
