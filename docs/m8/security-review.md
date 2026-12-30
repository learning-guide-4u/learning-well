# Security review of the local API

How somebody could attack Lumi's own API, which parts are exposed, what we found, and what we changed. Checked in
December 2026, in the code and with real requests against a running Lumi with test data.

## What is worth protecting

1. The user's items, chats, memories and documents.
2. The keys of the language models, which cost money, and the API token.
3. The right to act: approving, changing rules, deleting, erasing.
4. The audit log, because it must show what happened.

## Who could attack

| Who | What they can do | In scope |
|---|---|---|
| A website that is open in the user's browser | Send requests to this computer, and show Lumi in a hidden frame | Yes |
| Another computer in the same network | Try to connect | Yes |
| The author of a document, note or message | Write orders for the assistant into it | Yes |
| Another Windows account on this computer | Connect to `127.0.0.1` | Yes |
| A program that runs with the user's own account | Read all files of the user, also Lumi's | Only partly. See "What stays open" |
| Somebody with the unlocked computer in their hands | Everything that the user can do | No |

## What is exposed

Lumi listens on `127.0.0.1` only, with 113 routes. We called each one without a session:

| Routes | Without a session |
|---|---|
| 109 routes with data or actions | Refused with `401` |
| `GET /health` | Says that Lumi runs, and nothing else |
| `GET /api/versions` | Names the versions of the API |
| `POST /api/v1/session`, `POST /api/v1/session/link` | Need the API token, or a code that works once within a minute |
| `/docs` and `/openapi.json` | Describe the API. They hold no data, and the code is known anyway |

The routes with the most power are `/erase`, `/export`, `/rules`, `/approvals`, `/privacy/sent/{id}/reveal`, `/files/text`
and `/settings`.

## What we tried

| # | Attack | Result |
|---|---|---|
| 1 | Another website reads data (`Origin: https://evil.example`, and `null`) | Refused, `403` |
| 2 | Another website asks the browser if it may send `POST /erase` | Refused, so the browser never sends it |
| 3 | A form of another website, sent as plain text to `/erase` | Refused. A form cannot add the session |
| 4 | A website points its own name at `127.0.0.1` (DNS rebinding) | Refused by the host name, `403` |
| 5 | Connecting over the network address of the computer | No connection |
| 6 | Guessing the token, 90 tries at once | Stopped after the allowance, `429`. Then one try per second, for a token of 43 characters |
| 7 | A session without a signature (`alg: none`), or with a changed end | Refused, `401` |
| 8 | The API token itself in place of a session | Refused, `401` |
| 9 | Reading `C:\Windows\win.ini`, Lumi's `.env`, `..\..\.env`, a network path and a `\\?\` path | Refused, `403`, each with the same answer, and written to the log |
| 10 | SQL in both search fields | Treated as normal words. Nothing found, nothing changed |
| 11 | A request of 6 MB, and one without a length | Refused before it is read |
| 12 | Changing the rules through the settings, past the check of the Rules screen | Refused, `422` |
| 13 | `/erase` with a wrong word | Refused. Nothing was erased |
| 14 | Lumi in a hidden frame of another website, so that a click hits "Approve" | **Was possible. Fixed, see F2** |
| 15 | A document that orders the assistant to delete, send or reveal something | Cut out and shown. Each change needs a yes |
| 16 | A document that contains `[PERSON_1]`, to get the real name into the answer | The label is hidden itself, so it stands for nothing |
| 17 | Approving the same question ten times at the same moment | It is done once |
| 18 | Changing, removing or adding a line of the log in the database, and cutting off its end | Each one is found |

## Findings

| # | Finding | Danger | What we did |
|---|---|---|---|
| F1 | Answers did not tell the browser to keep no copy. Private data, above all an export, could have stayed on the disk in the browser's store, where erasing does not reach | Medium | **Fixed.** Every answer now has `Cache-Control: no-store`. A test checks it |
| F2 | Another website could show Lumi in a hidden frame. The session is not known there in current browsers, but we did not want to rely on it | Low | **Fixed.** The page has `X-Frame-Options: DENY`, and a real browser refuses to show it |
| F3 | The browser could have guessed that a text answer is a page | Low | **Fixed.** `X-Content-Type-Options: nosniff` |
| F4 | A removed item could still be read in the words of the log | Medium | **Fixed.** Removing it for good also empties its lines. The seals stay whole |
| F5 | An assistant that has read a hostile document could change something with a tool that is normally allowed | High | **Fixed.** After reading a document, a change needs a yes, except adding something. After an order was found, every change does |
| F6 | An assistant could spend without a limit, for example in a loop | Medium | **Fixed.** A limit per assistant and day, and an alert at three times the usual cost |
| F7 | A program with the user's own Windows account can read `.env`, `lumi.db` and the log | High, but not solvable here | **Accepted.** See below |
| F8 | The data is not encrypted on the disk | Medium | **Accepted.** We recommend BitLocker, which also protects the user's other files |
| F9 | A session works for up to 7 days if it is renewed, and cannot be ended one by one | Low | **Accepted.** It lives in one browser tab. A new `LUMI_API_TOKEN` ends all |
| F10 | The connection is `http`, not `https` | Low | **Accepted.** It never leaves the computer, and only an administrator could listen there |

## What stays open

- **Programs with the same Windows account.** Windows does not separate them from Lumi. They can read the files directly
  and do not need the API. The token, the rules and the log do not stop them. What helps is a separate Windows account
  for other people, and care about what is installed.
- **Orders in unusual words.** The list of wordings is not complete and never will be. That is why the gate asks the user
  after foreign texts were read, whatever they say. A misleading answer is still possible, so read the sources.
- **Names that Lumi does not recognise** are sent to the provider. The Privacy screen shows exactly what was sent.
- **Scripts that the user has added** run with the user's rights. They can only be added at the command line, never over
  the API.

## Check it again

The tests in `server/tests/test_api.py`, `test_protection.py`, `test_sessions.py`, `test_safety.py`, `test_shield.py` and `test_leaving.py` repeat
most of these attacks each time. One of them calls every route without a session, so a new route is checked by itself.
