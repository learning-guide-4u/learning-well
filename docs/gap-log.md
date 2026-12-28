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

## M2

| # | Gap | Answer | Why | Status |
|---|---|---|---|---|
| 59 | How to combine two changes to one record | Compare both with the version they started from. Combine changes to different fields. For the same field, save nothing and let the user decide | No work is lost silently, and the user is asked only when it is needed | Decided |
| 60 | What a combined text should look like | Combine line by line and mark the lines that both changed. Always show the result before saving it | Two correct lines can still make a wrong text together | Decided |
| 61 | What a deleted project takes with it | Nothing. Its tasks stay. They lose the project only when it is removed for good | Marcus should not be surprised by what disappears | Decided |
| 62 | What a deleted conversation takes with it | Its messages, and they come back with it | A message has no meaning without its conversation | Decided |
| 63 | What happens to a memory when its source is deleted | The memory stays and shows that its source is gone | Forgetting a fact should be the user's choice. M7 adds the screen | Decided |
| 64 | A project is only a name in M1 | Make it a record of its own. A structure change converts the saved names | It can then be renamed, deleted and restored in one place | Decided |
| 65 | How long the trash is kept | 30 days, and the user can change it | The design says 30 days, set by the backend | Decided |
| 66 | Which old data is removed | Finished tasks and conversations that were not touched for a year go to the trash. Open tasks, notes, events, projects, workflows and memory stay until the user deletes them | Clears forgotten data, but never removes what the user wrote to keep | Decided |
| 67 | How long old versions are kept | One year after they were replaced. The current version is always kept | Three months ago must work, and the database must not grow forever | Decided |
| 68 | How long activity is kept (see 29) | 90 days | Enough to find out what happened | Decided |
| 69 | When the rules run | At the start and once a day, as a recorded run | Works for a computer that is on all day or only for an hour | Decided |
| 70 | Whether removed data is really gone | Yes. It is also removed from history and search, and the space is overwritten. Backups from upgrades are kept for 30 days | "Deleted" should mean deleted | Decided |
| 71 | How much history autosave should make | Every save is a version. Saves by the same author in the same five minutes of the clock are shown as one, and after a day only the last of them is kept | The history stays readable, and nothing recent is lost | Decided |
| 72 | "Before he rewrote it" may be text that is only in an old version | Search the current text first, with an option to search older versions too | Otherwise the user must open each history to look | Decided |
| 73 | When going back to an earlier structure is reasonable | Only with the `undo-upgrade` command, which explains what is lost, asks for a confirmation and makes a backup | An automatic step back could remove data without anyone noticing | Decided |
| 74 | An older Lumi opens a newer database | Refuse to start and ask to update Lumi | It could damage data it does not know | Decided |
| 75 | The client's M2 needs an API that the server gets in M3 (see 16) | Build only the addresses for tasks, notes, projects, history and trash | Same reason as 16 | Decided |
| 76 | How a retried save is recognised | The client makes an id for each save. The server stores it with the version and answers a repeat with the same result | Works even if the first answer was lost on the way | Decided |
| 77 | Workflows and memory must be stored now, but are defined in M7 and M9 | Store a name and steps for a workflow, and a text and source for a memory. Extend them later with a structure change | Meets the brief without guessing the details | Decided |
| 78 | Where the user manages projects. The design has only a project list to choose from | Add a small window to rename and delete projects | A project that cannot be deleted does not match the scenario | Decided |
| 79 | What "Due today" means | Today in the time zone of the browser | The user reads the screen, not the server | Decided |
| 80 | What to do with near copies in the sample data | Load both. Loading the same file again changes nothing | Lumi cannot know which copy the user wants | Decided |
| 81 | What happens to typed text when the backend is offline | It stays on the screen and is sent when the backend is back. A full queue for many offline changes is not built | Covers the train scenario. The full queue is an optional extra for the end | Decided |
| 82 | Which optional extras to build now | Shortcuts with help, the command palette and the 10,000 row test. High contrast, a second language and a desktop window wait | The first three reuse parts of M2. The others touch every screen, so they cost less when the screens are finished | Decided |
| 83 | One table for each kind of record, or one for all | One. Its content is JSON, checked by the classes of M1 | Each shape is described in one place, and later milestones can add kinds without changing the database. SQLite cannot check the fields itself, so all saving goes through one place | Decided |
| 84 | Which records can belong to a project. The design shows it only for tasks | Only tasks. Notes have tags | Follows the design, and keeps the note screen simple | Decided |
| 85 | An old item that the user takes out of the trash is still old, so the rule would delete it again | Taking it out counts as using it | The user has just shown that it matters | Decided |
| 86 | How the search is kept in step with the records | The database does it itself with two triggers | No code can forget it, and both change in one transaction | Decided |
| 87 | What a search means when several words are typed | All words must be there, in any order, and each may be unfinished. A match in the title counts five times as much. Signs such as quotes and `NOT` are ordinary text | Results appear while the user types, and nothing that is typed can cause an error | Decided |
| 88 | Languages that are written without spaces, such as Japanese | A word is found only from the start of a piece of text without spaces | Finding it anywhere needs a second, much larger index. The project's languages use spaces | Decided |
| 89 | One set of API addresses for each kind of record, or one for all | One, `/records`, for tasks, notes and projects | Saving, history and deleting work the same way, so the rules exist once | Decided |
| 90 | Fields in the sample data that Lumi cannot store yet, such as the repeat rule of an event | The tags and the repeat rule of a task are added to its notes. The rest is named in the report. M3 adds repeating events | Nothing is lost without the user knowing | Decided |
| 91 | Dates in the old task list such as `fri`, `15-Mar` and `Jul 2026` | No due date. The text is kept in the notes | A guessed date looks right and could make the user miss something | Decided |
| 92 | The `incognito` and `learning_paused` marks of the sample chats | An incognito chat is not loaded. The learning mark is saved with the chat, and M7 follows it | Incognito means that it should not be kept | Decided |
| 93 | What the combined suggestion does with two changes to a field that is not a text, such as a due date | It uses the user's own value, and the answer names the field | There is no middle between two dates, and nothing is saved before the user agrees | Decided |
| 94 | Which page to measure with Lighthouse | The finished build, started with `npm start`. The development page sends about 60 times more code, so that errors are readable | Only the finished build is what a user gets | Decided |
| 95 | Whether search engines matter for a private app | Only the basics: a description and a valid `robots.txt`. Nobody outside this computer can open the page | Costs nothing, and the checks stay green | Decided |
| 96 | How the list notices a change made elsewhere | It looks at the latest change once a minute, and when the user comes back to the window. The design suggests every 15 seconds | Each look is a recorded request, and more would hide the useful entries | Decided |
| 97 | What happens to typed text when the form is closed, reloaded or signed out | It is kept in the browser tab and comes back. Only Cancel discards it | Nobody should lose work by pressing Esc | Decided |
| 98 | A page waits for the first status before it appears | Yes, for at most 0.3 seconds | A warning strip that arrives later pushes the page down while the user reads | Decided |
| 99 | When autosave saves a note | One second after the last key, and at once when the user leaves the note. Saves of one note never overlap | A save for every letter would fill the history, and a long wait could lose text | Decided |
| 100 | How to reach a text that a quick save replaced | The history has a tick box, "Show every save". Without it, saves of the same five minutes are one version (row 71) | A text deleted by mistake after two minutes must be findable | Decided |
| 101 | Sorting the note list. The specification asks for it, but the design does not show it | Last changed, oldest change or title, and best match while searching | The specification is stricter than the picture | Decided |
| 102 | How a screen reader learns the length of a list that draws only the rows in view | Each row says its place and the total (`aria-posinset`, `aria-setsize`). Tab reaches one row, and the arrow keys, Page Up, Page Down, Home and End move | Otherwise 10,000 notes would sound like 20 | Decided |
| 103 | How the user sees what differs in the "changed elsewhere" window | The lines that differ are marked on both sides, and each text opens at the first of them | In a long note, the difference could be below the visible part | Decided |
| 104 | When a new note exists | As soon as "New note" is pressed. An empty note can be deleted | Autosave needs a saved note to add to | Decided |
| 105 | Where the trash is. The design shows a tab in Notes | A screen of its own, for every kind of item | Deleted tasks and projects must be findable too, and one list is easier to learn than three | Decided |
| 106 | Whether the user can empty the trash by hand | No. Items leave after the days in the settings | The specification asks only for bringing items back, and a wrong click could not be undone | Decided |
| 107 | Single-key shortcuts (`/`, `N`, `?`) can fire by accident with voice control | They can be turned off in the shortcut window, and never work while typing. Ctrl+K always works | Required by the accessibility rules (WCAG 2.1.4) | Decided |
| 108 | What the quick menu (Ctrl+K) searches | Screens, actions, and the five best tasks and notes. Asking a question there comes with the chat | Reuses the search that exists | Decided |
| 109 | A shortcut while a window waits for an answer | It does nothing | A second window on top would hide the question | Decided |
