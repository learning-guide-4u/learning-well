# Security report

All findings about the security of Lumi in one place, with their state. It builds on the
[review of M8](../m8/security-review.md), which describes who could attack and what we tried then. Checked in December 2026.

## In short

- 17 findings: 11 fixed, 6 open and accepted, with the reason.
- No known security problem in 106 Python and 324 JavaScript libraries.
- No key, token or private data in the project or its history.
- While we used Lumi in a browser, the server connected only to this computer.

This was a review by the makers of Lumi, not by somebody from outside.

## Findings

| # | Finding | Danger | State |
|---|---|---|---|
| F1 | The browser could keep private answers on the disk | Medium | Fixed in M8: `no-store` for all data |
| F2 | Another website could show Lumi in a hidden frame | Low | Fixed in M8 |
| F3 | The browser could take a text for a page | Low | Fixed in M8 |
| F4 | A removed item could be read in the log | Medium | Fixed in M8 |
| F5 | A hostile document could make an assistant change something | High | Fixed in M8: such a change needs a yes |
| F6 | An assistant could spend without a limit | Medium | Fixed in M8: a limit per assistant and day |
| F7 | A program with the user's own Windows account can read Lumi's files | High | **Open.** Windows does not separate them |
| F8 | The data is not encrypted on the disk | Medium | **Open.** We recommend BitLocker |
| F9 | A session works for up to 7 days, and cannot be ended alone | Low | **Open.** A new `LUMI_API_TOKEN` ends all |
| F10 | The connection is `http` | Low | **Open.** It never leaves the computer |
| F11 | Since M10, Lumi serves its screens itself. An address such as `///other-computer/folder/x` made Windows call that computer. Any website could have caused this without signing in, and Windows may show its user name and a form of the password in such a call | High | **Fixed** before the release. The address is refused before Windows sees it. Before, a call took 21 s, and now it is refused at once. Four tests check it |
| F12 | The new daily copies and crash reports would have stayed after "Erase everything" | Medium | **Fixed.** Erasing reaches both |
| F13 | An export could be changed by somebody before it is brought back | Low | **Fixed** against accidents: a fingerprint is inside. Who changes the file on purpose can also change the fingerprint, so keep exports in a safe place |
| F14 | A crash report could hold private words from the message of an error | Medium | **Fixed.** The message is never kept. Reports are sent only after a yes, and only to an `https` address that the user enters |
| F15 | A quality test could send real data to a provider, or change it | Medium | **Fixed.** It runs in a second Lumi with invented data. For an own assistant, its name, purpose and instructions are sent |
| F16 | A tool server (MCP) is a program of somebody else, with the rights of the user. The guard for plug-ins is no wall against a skilled attacker | High | **Open.** Both must be added by the user, and are switched off if they change. Add only what you trust |
| F17 | The checks on GitHub use helpers of GitHub by version number, and the package is not signed | Low | **Open.** The helpers are the official ones, and only one job may write. Compare the code of the package if you pass it on |

## Libraries

`python scripts/check_libraries.py` compares each installed library with [OSV](https://osv.dev), the open list of known problems.
Only names and versions of public libraries are sent. The last result is **0 known problems**. To see that the check works,
we gave it old versions of jinja2 and lodash, and it reported their problems. GitHub is set up to repeat it with each push and
each Monday.

## Keys and private data in the project

We searched all versions of all files in the history of Git for the forms of keys, and for `.env` and database files. The only
hit is an invented key for tests in `server/tests/fake_models.py`. `.env`, databases and builds are in `.gitignore`.

## What leaves the computer

We wrote down each connection of the server while the browser went through the main flows. It connected only to
`127.0.0.1`, where a small program stood in for the provider. In real use, these connections are possible:

| To whom | When |
|---|---|
| The provider of the language model | For an answer, and for a quality test that you start |
| The source of the small search model | Once, with the command `get-model` |
| The address for crash reports | Only after a yes, and only if you enter one |
| Whatever a tool server does | Only if you have added one |
| OSV | Only when a developer runs the check of the libraries |

## Access

One of the tests calls every route without a session. All that hold data or do something refuse it. Without a session, only
the sign-in, `/health`, the versions, the description of the API, and the files of the screens can be reached. These files
hold no data.

## Check it again

```powershell
cd server
.venv\Scripts\python -m pytest tests/test_api.py tests/test_protection.py tests/test_sessions.py tests/test_safety.py
.venv\Scripts\python -m pytest tests/test_shield.py tests/test_leaving.py tests/test_extensions.py tests/test_monitoring.py
.venv\Scripts\python scripts\check_libraries.py
.venv\Scripts\python -m app drill
```
