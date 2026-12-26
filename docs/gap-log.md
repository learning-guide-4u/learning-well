# Gap log

Points the brief leaves open or where its parts disagree, with our answer and the reason.

**Status:** *Decided* means we build it this way. *Open* means we still need an answer.

## M1

| # | Gap | Answer | Why | Status |
|---|---|---|---|---|
| 1 | The order of setting sources is left to us | Command line, environment, settings file, default | Matches the settings screen design, and temporary choices beat permanent ones | Decided |
| 2 | The design marks an environment value as "applies now", but a saved change could never win over the environment | Show such a setting as locked, and name the source that fixes it | Saving a value that has no effect would mislead the user | Decided |
| 3 | The settings file can choose the data folder, so it cannot live inside it | Keep it in `.lumi` in the user's home folder, with `.env` and the default data folder beside it | It is still found after the data moves, and secrets stay outside the project folder | Decided |
| 4 | What to do when the chosen data folder is missing, such as an unplugged drive | Stop with a clear error. Only the setup command creates a folder | Creating an empty one would look like lost data | Decided |
| 5 | What to do with a misspelt setting name | Refuse to start and suggest the closest name | An ignored typo is hard to find | Decided |
| 6 | What to do with a bad file edit while running | Keep all the last good values and report the problem | Applying half a file is unpredictable | Decided |
| 7 | "Run" is not defined | One piece of work with one trigger: a start-up, a request, an edit to the settings file or, later, a job | Gives one id that answers "what happened here?" | Decided |
| 8 | The layout of recorded runs is left to us | One folder per day, one file per run, one JSON entry per line | Easy to browse, and a crash can only damage the last line | Decided |
| 9 | What counts as sensitive | Keys, tokens, card and identity numbers, emails and phone numbers. User text is never recorded, only its size | It is safer to hide too much, such as an order number that looks like a card | Decided |
| 10 | Whether to start without an LLM key | Start, and show a clear message | Everything except the assistants still works | Decided |
| 11 | Whether to start without an API token | Refuse to start. The setup command creates a token | An open local API could be used by any program or web page | Decided |
| 12 | A colleague borrowing the computer should not find the keys | Never display or log keys, and keep them in one file outside the project folder | We cannot protect files from someone using the same system account, so the README will say so | Decided |
| 13 | Where the client keeps the token | It does not keep the API token. The session (see 55) is in session storage, with a "Forget this token" action | Matches the design, and closing the tab clears it | Decided |
| 14 | A pasted token may have a space at the end | Point it out before sending. Do not change it silently | The user learns exactly what to fix | Decided |
| 15 | Which server addresses the client accepts | Only addresses on this computer | Keeps the token and data local even after a typing mistake | Decided |
| 16 | The client's M1 needs an API that the server gets in M3 | Build only health, status and settings now | Enough for the M1 screens without rushing M3 | Decided |
| 17 | The settings design includes the briefing time and parallel jobs, which arrive in M4 | Add each setting when its feature exists | A setting that does nothing is misleading | Decided |
| 18 | The sample profiles include tone, persona and quiet hours, which nothing uses before M5 | Use them in M1 as test input for settings checks. Add the feature in M5 | Same reason as 17 | Decided |
| 19 | The design uses the Inter font, but the asset list has no font file and web fonts are not allowed | Use the system font until a local font file is available | Keeps the app free of outside requests | Decided |
| 20 | Whether to add an outside monitoring tool. The architecture diagram says a framework comes later | Build our own recorder with one entry point | M1 rules out external tools, and one entry point makes a later change easy | Decided |
| 21 | Whether an error message may repeat a wrong value | No. Name the setting and its source only | A key pasted into the wrong setting would otherwise be shown | Decided |
| 22 | Which folders may be chosen for data | An empty folder, or one that Lumi already uses | Keeps user files and Lumi's files apart, and catches a wrong folder | Decided |
| 23 | Which LLM provider supplies the key | M1 only checks that a key for Anthropic, Google or OpenAI is present. M5 chooses the supported providers | M1 does not use the key, so the choice can wait | Decided |
| 24 | Names and private sentences cannot be recognised by a pattern | Never log user text. Hiding patterns are a second safety net | A pattern would miss some names and give false confidence | Decided |
| 25 | Error messages from other libraries may repeat what the user typed | Log the error type and where it happened, but only show messages that we wrote | Enough to find the cause without exposing private text | Decided |
| 26 | How long logs are kept | Four files of about 5 MB, oldest removed first | Useful history without filling the disk. M2 sets the rules for other data | Decided |
| 27 | A run that ends suddenly would leave no trace if it were recorded only at the end | Write one entry when a step starts and one when it finishes | Shows what Lumi was doing when it stopped | Decided |
| 28 | What to do when recording itself fails, such as a full disk | Log a warning and continue the real work | The user's task matters more than its record | Decided |
| 29 | How long activity is kept | Keep everything for now. M2 adds a rule | M2 defines the rules for all stored data | Decided |
| 30 | Which fields each record has. The brief only names the records | Use the fields that the M2 and M3 screens show. Add repeats, attachments and reply status with their features | Same reason as 17, and a new format can add fields later | Decided |
| 31 | How to save a time | The exact moment and its zone, with separate zones for start and end. Whole days have no zone | One clock time can mean different moments, and a flight has two zones | Decided |
| 32 | What to do with a time that has no zone | Refuse it | A guess could be wrong by hours without anyone noticing | Decided |
| 33 | A country may change its clock rules after an event is saved | Keep the exact moment, so the clock time shown may move. M3 decides the rule for repeating events | Simple, and correct for flights and calls | Decided |
| 34 | What to do with characters that cannot be stored, such as half an emoji | Replace only that character and keep the rest | Refusing would lose a whole pasted message | Decided |
| 35 | Text limits. The design gives only one: 2000 characters for task notes | Titles have up to 200. Note and message text has no limit here. M3 limits the request size | Titles must fit in lists, and long pasted text must not be cut | Decided |
| 36 | What to do with a record from a newer release | Refuse it and ask the user to update Lumi | Loading it anyway could drop fields that this release does not know | Decided |
| 37 | The design tells the user to check the "CORS list", but the brief has no such setting | Add `allowed_origins`, limited to addresses on this computer | The advice on the screen must be possible to follow | Decided |
| 38 | FastAPI's documentation page loads files from the internet | Serve the same files from an installed package | The brief allows no outside requests, and M3 asks for this page | Decided |
| 39 | Whether a data folder chosen on the settings screen may be missing | No. It must already be a Lumi data folder | Lumi would not start again after the restart | Decided |
| 40 | What the time limit covers | The time until an answer starts | Long answers sent bit by bit in M4 must not be cut off | Decided |
| 41 | Whether to record health checks | No. Every request under `/api/` is recorded | They do no work, need no token and would fill the activity folder | Decided |
| 42 | What to record about a request's address | The name of the function that answered, not the address | An address can hold private text, such as a search | Decided |
| 43 | The design shows "not reachable" after a time-out, but the brief says a slow reply must look different | Show a separate amber message for a slow reply | The next step differs: wait or restart, not check the port | Decided |
| 44 | The design has no message for another program on the same port | Say that something answered, but it is not Lumi | "Token rejected" or "not reachable" would send the user the wrong way | Decided |
| 45 | How to connect React Hook Form and Zod. The usual helper package is not on the allowed list | Call the Zod checks from the form directly | Two short lines replace a package | Decided |
| 46 | How to prove that the app calls no other address | Check every request in the tests, scan the source files, and block other addresses with a browser policy | Each one catches something the others can miss | Decided |
| 47 | The design shows all 17 areas in the left rail, but most arrive in later milestones | Show only areas that work, and add the others with their milestone | A link that leads nowhere is misleading, and the brief asks for real data only | Decided |
| 48 | When a lost connection becomes a problem | After two failed checks in a row. The first shows only "Reconnecting" | A quick restart should not alarm the user | Decided |
| 49 | How often the client checks the backend | Every 15 seconds, every 5 when it is not reachable, and not while the window is hidden. It uses the health check, which is not recorded | Matches the design, and keeps the activity list useful | Decided |
| 50 | What happens to typed settings when the backend stops | They stay on the screen, and saving waits until it is back | The user should never lose work | Decided |
| 51 | Where the light or dark choice is kept | In the browser. The default follows the computer | It belongs to the screen, not to the server | Decided |
| 52 | The colour table gives buttons the light teal, but the light screens draw them in dark teal | Dark teal with white text in light mode, light teal with dark text in dark mode | Matches every drawn screen | Decided |
| 53 | The size list gives rail items 29 px, but the accessibility list asks for targets of at least 32 px | Use 32 px | The accessibility rule protects users, and 3 px is hardly visible | Decided |
| 54 | Side panels should become drawers in narrower windows | Move the cards of the settings screen below the table instead | They stay visible without another click. Drawers come with the first real side panel | Decided |
| 55 | The brief asks for one local API token and no accounts. It does not mention signed tokens (JWT) | The API token is used only to sign in. Lumi then gives a signed session token, which every other request needs | Keeps one token and no accounts, and the secret that never ends is sent once and not kept in the browser | Decided |
| 56 | How long a session lasts | 24 hours. The client renews it while it is open, up to 7 days after signing in | A closed laptop does not sign the user out during the day, and a stolen session ends by itself | Decided |
| 57 | How to end all sessions at once | Change `LUMI_API_TOKEN` and restart. The signing key is made from it | No list of sessions to store, and no second secret to manage | Decided |
| 58 | Copying the token from `.env` for each new tab is slow, but the design keeps the sign-in for one tab only | Add an `open` command. It opens the browser with a code that works once and for a minute. Typing the token still works | Easy to use without keeping a secret in the browser for longer | Decided |
