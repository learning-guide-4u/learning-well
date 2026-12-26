# M1 plan: foundation and connection

What was built, and how to see it working, is in the [design note](design.md).

**Goal.** Give every later milestone a solid base: settings, shared terms, logging, observability
and tests on the server, and a client that connects safely and explains what is wrong.

## What we build

| Part | Outcome |
|---|---|
| Settings | Four sources with one clear order, checked on load, changeable while running |
| Data folder | Chosen by the user, and movable |
| Shared terms | Task, event, note, conversation and message, in a form that old data can still load into |
| Logging | Readable in the terminal, structured on disk, secrets hidden |
| Observability | One recorder, one file per run, a unique id for every run |
| Local API | Health, signing in, status and settings only. The rest of the API is M3 |
| Client | Connect screen, app shell with banners, settings screen, one API layer |

## Key decisions

- **Which value wins:** command line, then environment (including `.env`), then settings file, then
  built-in default. The most specific and most temporary source wins.
- **Changing while running:** a setting applies at once only if nothing long-lived was built from it.
  Time-outs and log level apply at once. The port and data folder need a restart.
- **Secrets** come only from the environment. They are never saved, logged or returned by the API.
- **Access:** the one API token is used to sign in. Every other request needs the signed session (JWT)
  that signing in gives, and which ends by itself.
- **Network:** the server listens on `127.0.0.1` only.

## Risks

| Risk | How we reduce it |
|---|---|
| A secret reaches a log or a recorded run | One redaction step that all output passes through, tested with secret-looking samples |
| A bad edit to the settings file breaks a running app | Check the whole file first, keep the last good values, report the problem |
| Data seems lost after the folder moves | Store no absolute paths, and stop with a clear error if the chosen folder is missing |
| Times are wrong across zones or midnight | Reject times without a zone, and keep a separate zone for start and end |
| Old records stop loading | Store a version with each record and test against saved samples |
| Recording slows down or breaks real work | Small appends, and a recording failure never stops the action |

## Assumptions

- One person uses one running server on one computer.
- The operating system account protects the user's files from other accounts.
- Notes, tasks and events are not saved permanently until M2. M1 defines their shape.

## What the brief does not say

The open points and our answers are in the [gap log](../gap-log.md). The main ones are what counts as
a run, what happens when the data folder is missing, and how a setting fixed by the environment
behaves on the settings screen.

## Done when

1. A new user can install and start the app using only the README.
2. A misspelt setting name or a wrong value stops the start, and the message names the setting, its
   source and the fix.
3. An edit to the settings file takes effect without a restart. A bad edit changes nothing.
4. The data folder can be moved and the app continues with it.
5. The secret-looking samples never appear in logs, recorded runs or API responses.
6. Everything done in one run can be found from its id, with time, duration, status and any cost.
7. An event that lands after midnight in another zone, and text with unusual characters, survive
   saving and loading unchanged.
8. A wrong token, an ended session, a stopped server, a slow reply and a missing LLM key each look different and say
   what to do.
9. A client test fails if the app calls any address other than its own server.
10. All tests and code checks pass without a network or an LLM.
