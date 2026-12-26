# M1 design note

What we built, why, and where it differs from the brief. The plan is in [plan.md](plan.md) and every
open point is in the [gap log](../gap-log.md).

## How it fits together

```text
Browser (client)                          This computer only (server)
pages > organisms > molecules > atoms     api > services > core
        api/request.ts  - HTTP + session ->  session check, time limit, record
                                             settings, logs, activity, records
```

## Main decisions

| Decision | Reason | What we gave up |
|---|---|---|
| One settings store with a clear order of sources | A user can always see which value wins and why | A setting fixed by the environment cannot be changed on the screen |
| Only settings that nothing long-lived depends on change at once | A half-applied change is worse than a restart | Changing the port or data folder needs a restart |
| The settings file is checked every second | Works with any editor or tool, without another package | A change can take a second |
| Activity is one file per run, one line per entry | Easy to read, and a crash can only damage the last line | Searching across many runs is slow. M10 needs summaries |
| Hiding secrets is the second safety net. The first is never logging user text | A pattern cannot recognise a name | Logs show the size of a text, not the text |
| Records carry a format number | A note from the first day still opens after the shape changes | Each change needs an upgrade step and a sample |
| The API token only opens a session, which is a signed token (JWT) | The browser never keeps the secret that has no end, and nothing about sessions has to be stored | One session cannot be ended early on the server. Changing the API token ends all of them |
| The session stays in the session storage of one tab | A closed tab leaves nothing behind | The user signs in again in a new tab. The `open` command does this without typing |
| The `open` command signs in with a link that works once and for a minute | Nobody has to copy the API token, and an old link is useless | Used codes are kept in memory, so a restart within that minute forgets them |
| Only one client function sends requests | One place for the token, time limits, cancelling and messages | None so far |

## Where we differ from the design

- The left rail shows only areas that work. Search, today's cost and the profile arrive with their
  features.
- A slow reply has its own message instead of "not reachable".
- The settings table shows `allowed_origins`, and not yet the briefing time and parallel jobs.
- The app uses the system font, because the asset pack has no font file.

## Known limits

- Anyone who uses the same system account can open the files. The README says so.
- Names inside a text cannot be hidden by a pattern.
- Activity is kept without a limit until M2 adds a rule.
- There is no limit on request rate or size until M3. Until then, only the length of the API token
  protects against guessing.

## Demonstration

Set up and start Lumi as the README describes. Then:

1. **Typo:** run `python -m app run --set log_levl=debug`. It stops and suggests `log_level`.
2. **Wrong port and token:** on the connect screen, try port 8001, then a token with a space at the end,
   then a wrong token. Each has its own message.
3. **Sign-in link:** run `python -m app open`. The browser opens signed in, and the address bar
   shows no code. A test proves that a link does not work twice.
4. **Session:** run the sign-in steps in the README's API section. The API token opens only the sign-in.
   Change one letter of the `access_token`, and it is refused.
5. **Live change:** set `{ "request_timeout_seconds": 60 }` in `settings.json`. The settings screen shows
   the new value when you return to it, without a restart.
6. **Bad edit:** set it to `"abc"`. The last good value stays, and a banner explains the mistake.
7. **Stopped server:** stop the server. The banner appears within about 20 seconds. Start it again and
   the app reconnects by itself.
8. **What happened:** run `python -m app activity`, then add the id of one run to see its steps.
9. **Nothing leaves the computer:** open the browser's network tools. Every request goes to `127.0.0.1`.
   The server tests also fail if the server contacts another computer.
