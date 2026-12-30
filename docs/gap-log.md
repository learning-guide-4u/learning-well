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
| 63 | What happens to a memory when its source is deleted | The memory stays and shows that its source is gone | Forgetting a fact should be the user's choice. The Memory screen says why Lumi knows it | Decided |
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
| 77 | Workflows and memory must be stored now, but are defined in M7 and M9 | Store a name and steps for a workflow, and a text and source for a memory. Extend them later. M7 did this for the memory, see 275 to 281 | Meets the brief without guessing the details | Decided |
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
| 92 | The `incognito` and `learning_paused` marks of the sample chats | An incognito chat is not loaded. The learning mark is saved with the chat, and Lumi does not learn from it | Incognito means that it should not be kept | Decided |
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

## M3

| # | Gap | Answer | Why | Status |
|---|---|---|---|---|
| 110 | What a repeating event does when a country changes its clocks | It keeps the clock time of its own zone, such as 9:00 in Zurich. A single event keeps its exact moment (see 33) | People agree on "Monday at 9", but a flight leaves at one moment | Decided |
| 111 | A repeat falls on a clock time that is skipped, or that happens twice | A skipped time moves forward by the length of the gap, such as 2:30 to 3:30. Of two, the first is used | The usual calendar rule, and no meeting disappears | Decided |
| 112 | A monthly event on the 31st, in a month with 30 days | That month is left out, and the user is told when saving | The calendar standard does the same. Moving it to another day would be a guess | Decided |
| 113 | Which kinds of repeats to support | Every n days, weeks (on chosen days), months (on a date, or on a weekday such as the second Tuesday) and years, ending never, on a day or after n times. An imported rule that does not fit is named in the report | Covers normal calendars. A rule that is silently simplified would be wrong | Decided |
| 114 | What happens to exceptions when the whole series changes | They are kept, as the design says. If the series no longer has that day, the exception is dropped, and the user sees which one before saving | An exception without its day has no meaning | Decided |
| 115 | What counts as a clash | Two events whose exact moments overlap. One that starts when the other ends does not clash, and whole-day events never do | A birthday does not block a meeting | Decided |
| 116 | What an outsider learns about a file outside the allowed folders | Nothing. The answer is the same whether it exists or not | Even a name such as `accountant` can be private | Decided |
| 117 | Whether a program with a session may allow new folders or start scripts | Folders yes, because the design has a screen for it. Scripts no, only on the command line | A stolen session must not be able to run programs | Decided |
| 118 | Which folders can never be allowed | Lumi's own settings and data folders, even inside an allowed one | They hold the keys and the history of all records | Decided |
| 119 | What a script receives | The kind of change, the id and the new content, as JSON on its input. Each message has its own id | The script needs no session, and can recognise a repeat | Decided |
| 120 | What happens above the request limits | 429 with the seconds to wait, or 413 for a request that is too large. Nothing is saved | A script can wait and go on | Decided |
| 121 | How old API versions end | Only a change that breaks a tool gets a new version. The old one works for at least six months, and its answers name the end date in a header | The owner of a small script has time to adapt | Decided |
| 122 | The first day of the week | The one that is usual in the user's region, and it can be changed in the calendar | The brief asks for different first days | Decided |
| 123 | How long a repeating event is on a day when the clocks change | As long as always. A flight of 11 hours stays 11 hours, so it lands an hour later on the clock. A night shift also ends an hour earlier or later | The calendar standard does the same, and other calendars show the same end | Decided |
| 124 | Limits of a repeating event | It starts in a year up to 2199, lasts at most 31 days and has at most 9,999 times or no end. The first time must follow the rule | An impossible rule is refused when saving, not found out later | Decided |
| 125 | What moves when "all" is chosen after one meeting was dragged to another day | The whole series, by as many days: its rule, its end day and its exceptions. A meeting on Monday and Friday, moved by a day, is then on Tuesday and Saturday | One simple rule, and the user sees the result before saving | Decided |
| 126 | A new rule for "all", chosen while looking at one meeting | It describes that meeting. The series starts on its first day that fits the rule. With "does not repeat", only that meeting stays | The user means what is on the screen | Decided |
| 127 | What deleting means for a repeating event | "This" skips one time, "this and following" ends the series before it, and "all" moves the event to the trash | Follows the three choices for a change. The trash of M2 works for events too | Decided |
| 128 | Two people change different weeks of the same series | Both changes are kept. For the same week, or if the week is no longer in the series, the user decides as in M2 | An exception for one week has nothing to do with another week | Decided |
| 129 | How far ahead Lumi looks for clashes while saving | Three months, and it names the first five. An event without a length never clashes | Enough for a hint, and it stays quick. The calendar itself marks every clash that it shows | Decided |
| 130 | Whether events can belong to a project (84 said only tasks) | Yes, but it is the same for the whole series | The calendar design has a colour for each project | Decided |
| 131 | What "next Friday" means on a Monday | The Friday of next week, and "the Friday after next" is a week later. "Friday" alone is the coming one. The other meaning is offered next to it | People do not agree on this, so the user sees the date and can choose | Decided |
| 132 | "At 9" without morning or evening | 7 to 11 is read as the morning, 12 as noon and 1 to 6 as the afternoon. The user is told, and offered the other half of the day | Fits most meetings, and nothing is hidden | Decided |
| 133 | "Morning", "evening" and other words without a clock time | Morning 9:00, afternoon 14:00, evening 18:00, night 21:00, end of the day 17:00. "End of the month" is a whole day | A start that the user can change before saving | Decided |
| 134 | A phrase with words that Lumi does not know, or without a time, such as "later" | It is refused, and the reason names the words | "Next Fridey 5pm" would otherwise be today at 5pm | Decided |
| 135 | How "3/4" is read | As 3 April, with 4 March offered | The day comes first in India and Europe | Decided |
| 136 | What of an `.ics` file Lumi reads | Events with their repeat, skipped, moved and cancelled times, place, notes and people. Alarms and links are named as left out. A repeat that does not fit is refused by name | A repeat that is simplified in silence would put meetings on wrong days | Decided |
| 137 | Events that were loaded before Lumi could store repeats | Loading the sample data again completes them once. What the user changed stays | Nobody has to delete anything | Decided |
| 138 | Which file operations Lumi offers | List a folder, and read, change or make a text file of up to 1 MB. No deleting or renaming | The brief names no list. The user's files have no trash and no history in Lumi, so a mistake could not be undone | Decided |
| 139 | Folders that are too large to allow | A whole drive, and any folder that holds the whole user folder | They contain saved passwords and keys of other programs. A smaller folder is always possible | Decided |
| 140 | Folders on the network | Refused, before anything is opened | Lumi works on this computer only, and opening such a path already contacts the other one | Decided |
| 141 | An allowed folder inside another one | The inner one decides, so a read-only folder can be inside one that Lumi may change | The more exact choice of the user counts | Decided |
| 142 | A link inside an allowed folder | It works if it leads to an allowed place. Otherwise it is shown as blocked, and cannot be opened | The user sees why it does not open | Decided |
| 143 | A file that another program changed while it was open in Lumi | Nothing is saved, and the user is told, as in M2 | Nobody loses work. The version is a fingerprint of the content | Decided |
| 144 | Hard links, which are a second name for the same file | Not noticed. Only a program that already has access to both places can make one | Windows does not tell which name is the real one | Known limit |
| 145 | How often a script hears about one change | Once. Only if Lumi crashes while the script runs, it can hear it again, with the same id | Nobody can know if a script that was cut off had finished. Hearing it twice is better than never | Decided |
| 146 | What happens if a script fails or hangs | It is stopped after 30 seconds, with everything it started. It gets three tries, after 10 seconds and a minute. Then the message is marked as failed, and the user can see why | A short problem heals itself, and a broken script does not run for ever | Decided |
| 147 | Whether finishing a task is also a "changed" | No, it is only "completed". `--on task` covers both | A script would otherwise hear about one click twice | Decided |
| 148 | A script in a folder that Lumi may change | The folder of the script becomes read-only for Lumi | Somebody could otherwise use Lumi to rewrite a script that Lumi then starts | Decided |
| 149 | What a script may know about Lumi | Only its message. The token, the keys and all `LUMI_` variables are kept from it | A small script does not need them | Decided |
| 150 | Whether loading the sample data tells the scripts | No | Hundreds of messages about old entries help nobody | Decided |
| 151 | How long the messages are kept | As long as the activity records. They also go when their task or event is removed for good | They hold a copy of what the user wrote | Decided |
| 152 | How many requests are too many | 200 at once, then 20 per second, for each sign-in. Without a session, 60 at once and then 1 per second, for all together | Far more than the app or a normal script needs. A busy script does not slow down the browser, and tokens cannot be guessed quickly | Decided |
| 153 | What happens over the limit | `429` with `Retry-After`. The request is not carried out. The app tries a save again by itself | Sending it again with the same save id is always safe | Decided |
| 154 | How large a request may be | 5 MB. One that does not say its length is refused | Text files are limited to 1 MB, so they fit. A note has no other limit, and 5 MB is about 2,000 pages | Decided |
| 155 | A website that sends requests to Lumi, or points its own name at this computer | Refused by the `Origin` and `Host` headers, before anything else runs | Being on this computer is not enough, because the browser is on it too | Decided |
| 156 | Whether refused requests are in the activity record | No | Thousands of them could fill the disk | Decided |
| 157 | When the API needs a new version, and how long the old one works | Only for a change that breaks a program. The old one works for at least six months and says when it ends | Scripts of other people keep working, and they get a warning | Decided |
| 158 | Which day a week starts on | The one of the user's region. The user can choose another on the calendar, and this browser remembers it | It differs between countries, and also between people | Decided |
| 159 | How an event shows its own time zone | With the time and the city, such as "10:30 Zurich". Only if the clocks there show something else than the user's | Browsers write short names such as "CET" only for some languages | Decided |
| 160 | Which colours projects have | Teal, violet, blue and green in the order in which they were made, and amber without a project. A clash turns red but keeps an edge in the project's colour | The design names colours for two projects only. The words and signs say the same as the colours | Decided |
| 161 | A day with many events in the month view | Three lines are shown. If there are more events, the last line says how many and opens the day. On a narrow screen, each day shows only a number | Names would not be readable there | Decided |
| 162 | How the keyboard reaches the events | The arrow keys choose a day, and Tab goes through the events of this day only | A full month would otherwise need a hundred presses | Decided |
| 163 | A day on which the clocks change | It is drawn with 24 hours like the others, and the change is written beside the date | All days stay in line, and the times are still right | Decided |
| 164 | An event of 24 hours or more that has exact times | It is in the strip above the hours, like a whole day | It would fill the columns and hide the others | Decided |
| 165 | When a time in words is used | Only after the user chooses "Looks right". Until then, the event cannot be saved | A time that was understood wrongly must not slip in | Decided |
| 166 | What an edit of a repeating event changes if the user says nothing | Only this one. If the repeat, the people or the project changed, it is this and the following ones, because all of them share these | The smallest change is the safest | Decided |
| 167 | Whether moving a series to another day changes its rule | Yes, the rule moves along. To set it by hand, the user chooses "Change the repeat" | "Every Wednesday" moved to a Thursday can only mean every Thursday | Decided |
| 168 | Taking back a change to the calendar | Each message has "Undo", which restores the version from before. After a split, it also moves the new series to the trash | Dragging makes mistakes easy | Decided |
| 169 | Two changes to the same event | The user keeps their own fields or takes the other version. They are not combined line by line, as for notes | Times cannot be mixed | Decided |
| 170 | Dragging without a mouse | The form does the same with the keyboard and on touch screens, where dragging scrolls the page. A drag stops at every 15 minutes, and Esc cancels it | Not everybody can drag | Decided |
| 171 | How the user names a folder | They paste its path. The window explains "Copy as path", and the quotes that Windows adds are fine | A web page cannot see the folders of the computer, and a folder picker of the browser hides the path | Decided |
| 172 | What Lumi may do in a new folder | Only read, until the user chooses more. The pencil changes it later | The careful choice is the default | Decided |
| 173 | Whether removing a folder asks first | No. It has "Undo", and the files are not touched | Nothing is lost | Decided |
| 174 | How far the user can go up | To the allowed folder. The folder above it is not a link | There is nothing to see there | Decided |
| 175 | What the screen shows for a folder outside | That it was blocked, its path as the user typed it, and "Add this folder". It does not say whether it exists, and nothing of the last folder stays on the screen | A name can be private too | Decided |
| 176 | What happens when a file is chosen | Text opens in a window, and can be changed if its folder allows it. For any other kind, Lumi says why it cannot | The design shows only the list. Without this, "Read and write" would have no meaning yet | Decided |
| 177 | A file that another program changed while it was open here | The user takes the other version or saves their own instead. The two are not compared | Files have no history in Lumi, and most have an editor of their own | Decided |
| 178 | Where the open folder is kept | In the address of the page, as on the other screens | Back, reload and bookmarks work | Decided |
| 179 | How far `undo-upgrade` goes back when a release changed the database in several steps | To the last step of the previous release, all at once | The older release cannot read a structure in between | Decided |

## M4

| # | Gap | Answer | Why | Status |
|---|---|---|---|---|
| 180 | What closing the window means for a reply that is being written | It ends after 10 seconds without a reader, and is marked as incomplete | The backend cannot tell a closed window from a short loss of the connection, so it waits a moment | Decided |
| 181 | What a reply looks like after its connection broke off | Lumi reconnects by itself, twice. Then it says that the reply is incomplete, and offers "Retry" and "Continue from here" | Half an answer must never look like a whole one | Decided |
| 182 | Who answers in a chat before a language model is connected | A small helper that searches the notes and tasks, and says that this is all it can do | Chat can be used and tested now. M5 replaces only this part | Decided |
| 183 | How many replies one chat can write at a time | One. The user can type the next message meanwhile, but not send it | The answer to the second question may depend on the first | Decided |
| 184 | How long a message may be | 100,000 characters. Long ones are folded | That is about 40 pages | Decided |
| 185 | How often a job is tried | Five times, after waits of 10, 20, 40 and 80 seconds. A problem that cannot heal, such as a damaged file, is not tried again | A short problem goes away in this time | Decided |
| 186 | What happens to a job that gave up | It stays on the "Dead list" with the reason until the user tries it again, or until it is as old as the activity records | Nothing fails silently | Decided |
| 187 | Whether a job of low priority can wait for ever | No. A step in priority is worth 10 minutes of waiting, so an old job overtakes newer ones | A steady flow of important jobs would block it otherwise | Decided |
| 188 | Which jobs count for `max_parallel_jobs` | Only imports. Reminders and the briefing take a moment, so they never wait for a place | A reminder that waits for an import would come too late | Decided |
| 189 | What "Pause new jobs" stops | Imports and the briefing. What runs goes on, and reminders still ring. The pause survives a restart | A forgotten pause must not cost the user an appointment | Decided |
| 190 | What happens to a reminder that was missed because Lumi was off | The user chooses for each one: late, merged into one, or dropped. The start value is late. At most the last 10 times ring late | Taking a pill twice is wrong, but calling somebody late is fine | Decided |
| 191 | Which clock a reminder follows | That of the zone in which it was made. It stays at 9:00 there, also when the clocks change | It works like a repeating event | Decided |
| 192 | Which clock the briefing follows | That of the place where the user is. The browser tells its zone | 07:30 means the user's own morning | Decided |
| 193 | How late a briefing may come | Until 12:00 of the same day. After that, it is dropped | An old briefing is of no use | Decided |
| 194 | Who sees a reminder that rang | Every window shows it on every screen until the user chooses "Got it" once. If the user allows it, the computer shows it too while Lumi is hidden | It cannot be overlooked, and nobody is asked for permission without a reason | Decided |
| 195 | Whether Lumi can remind while it is off | No. It says what was missed when it starts | It does not install a service on the computer | Decided |
| 196 | Which files can be imported | Text, Markdown, CSV, Word, PDF, calendar files, and archives of these. PDF came with M6 | Reading PDF needed a library, which M6 brought | Decided |
| 197 | How large an upload may be | 500 MB. An archive may hold 10,000 documents of 10 MB each, and 2 GB in all | Larger than any normal set of notes, and a small file cannot unpack to a huge one | Decided |
| 198 | How a file is checked | By its content, not by its name. Programs, damaged files, protected archives and Word files with macros are refused with the reason | A name can be wrong on purpose | Decided |
| 199 | How an upload goes on after the browser was closed | The user adds the same file again, and only the missing part is sent. It is kept for 7 days | A web page may not open a file again by itself | Decided |
| 200 | What stays after an import was cancelled | What was added until then, and the job says so. Starting it again goes on with the rest | Taking it back could delete a note that the user has changed already | Decided |
| 201 | Importing the same file twice | Nothing is added twice. A note counts as the same if its file name and its text are the same, so a renamed copy becomes a new note | People do not remember what they imported. The file name becomes the title, and two notes can have the same text on purpose | Decided |
| 202 | Large documents | From 500 KB they are read in a separate process. Smaller ones are not, because starting the process costs more than it saves | Measured, see the design note | Decided |
| 203 | How many connections stay open | One for each window that can be seen, and one for all hidden windows together | A browser allows only six to one address | Decided |
| 204 | How often the page shows new progress | At most about three times a second. Only the latest state is sent | A fast import would otherwise keep the page busy | Decided |
| 205 | What `undo-upgrade` loses | The reminders, jobs and unfinished uploads. Chats, notes and events stay | The older release does not know them | Decided |
| 206 | What the screens look like on tablets and phones. The design starts at 1024 px | They work from 320 px. Below 640 px, the menu is at the bottom and each table row becomes a card. Below 900 px, the chats are in one line above the messages, and a note replaces the list | Lumi must stay usable in a narrow window and at 400% zoom | Decided |
| 207 | How many scroll bars a screen has | The window itself never scrolls. Either the page does, or its parts do, such as the hours of the calendar. Only if a window is very low, both can | Two bars side by side are confusing | Decided |

## M5

| # | Gap | Answer | Why | Status |
|---|---|---|---|---|
| 208 | Which providers Lumi supports | Nine by name: Anthropic, OpenAI, Google, Mistral, xAI, DeepSeek, Groq, Together AI and OpenRouter. Also Ollama on this computer, and any other one that understands the language of OpenAI, by its address | Nearly all companies offer one of two languages, so this covers almost every model | Decided |
| 209 | How Lumi knows whose key it is | One line, `LLM_API_KEY`, takes a key of any provider. Lumi knows seven of them by the form of the key. If several companies use the same form, it asks for the name in `LLM_PROVIDER`, and sends the key nowhere until then. A key that belongs to an address, such as that of a company, gets two more lines, `LLM_BASE_URL` and `LLM_MODEL`, and goes only there | The user should not have to think about names, but a wrong guess would send a key to the wrong company | Decided |
| 210 | Whether a new key needs a restart | No. Lumi reads `.env` again when it has changed | The user expects that it simply works | Decided |
| 211 | Whether keys can be typed into the app | No, only into `.env` | The brief allows keys only in the environment. The app shows which name is missing | Decided |
| 212 | Which model is used before the user chooses one | The first one of the provider whose key is in `LLM_API_KEY`, or else of the first provider with a key. If the user puts in the key of another provider, its models are used, whatever was chosen before. For Anthropic, this is Claude Opus 5.6 | One key is enough to start | Decided |
| 213 | What "notably" stronger or more expensive means | At least twice the price, or a higher level among the models of the same provider. Then the user must confirm | A number is clear. Models of different companies cannot be ranked fairly | Decided |
| 214 | What is checked before a model is used | That it is in the list, switched on and has a key, and that it answers a short question within 15 seconds. The question is paid for and recorded | Only a real answer proves that it works | Decided |
| 215 | How often and how long Lumi tries | Two tries per model with a wait of 1 second, which doubles. A model may be silent for 60 seconds. If a provider asks for more than 30 seconds of patience, the next model is asked. All but the last are settings | Most problems are short, and nobody wants to wait for minutes | Decided |
| 216 | Which failures lead to another model | All of them at first. The setting `fallback_on` can leave some out | The user wants an answer more than a certain model | Decided |
| 217 | Which model comes next without a choice of the user | One of another provider first, then the others | If one company has a problem, all of its models often have it | Decided |
| 218 | Whether a model that failed is asked again with the next message | For one minute, it is asked last | Not every message should wait for it | Decided |
| 219 | What happens to half an answer when its model fails | It is replaced. The next model starts again, and a line says so | Halves by two models do not fit together | Decided |
| 220 | A model that declines to answer | Counts as a failure, so another one is asked. If all decline, the user is told | The brief does not mention it, and an empty answer would look like a fault | Decided |
| 221 | What a failed try costs | What the provider counted. If it did not count, Lumi estimates it from the text that arrived, and marks it | The provider charges for text that it has sent | Decided |
| 222 | How exact amounts are | Exact, without any rounding. Small amounts have more decimal places. Only the server adds up | Rounded amounts would not add up to the total | Decided |
| 223 | Where prices come from | From the price pages of Anthropic, OpenAI and Google, and from a public list for the others, on the date that the Models screen shows. The user can correct them | Most providers do not offer prices by program | Decided |
| 224 | Whether a new price changes old costs | No. The cost is saved with each call | The invoice does not change either | Decided |
| 225 | What each assistant may do | General only reads. Calendar changes events, Tasks changes tasks, and Personal does both and adds notes. None empties the trash or uses files | Fewer tools mean fewer mistakes | Decided |
| 226 | Whether an assistant asks before a change | Only if several things fit. Otherwise it goes ahead and shows a card. The version from before is kept, and what was deleted is in the trash. Since M8, the rules decide when it asks | Asking each time would be tiring | Decided |
| 227 | What Lumi remembers across chats | What the user asks it to, and how they like things. It is a record with history. In a chat with paused learning, nothing is added | Learning by itself came in M7, see 275 | Decided |
| 228 | What a model gets of a long chat | The latest messages, and a short version of the older ones from about 20,000 tokens on. Wishes to remember are always included | Everything would cost more with every message | Decided |
| 229 | How long the text of a call is kept | As long as the activity records, 90 days. If its chat is removed for good, it goes at once. The costs stay | The brief asks for a record, but the text is private | Decided |
| 230 | Whether the monthly budget stops anything | No, it only informs. Since M8, an alert says so, and a rule can limit each assistant | Work should not stop in the middle because of an estimate | Decided |
| 231 | What an answer may show | Simple Markdown without HTML and images. A link shows where it leads, and only web addresses work | A model can repeat harmful text from a note, and an image could send data out unseen | Decided |
| 232 | How to see whether new instructions are better | Each call has a code for its instructions, so costs and answers can be told apart. Judging them comes in M10 | The brief asks for it, but measuring quality is a milestone of its own | Decided |
| 233 | What the cost shows while a reply is written | Nothing until it is finished | The providers count at the end | Decided |
| 234 | What `undo-upgrade` loses | The recorded costs, and the models and prices of the user. Chats and memories stay, without cards and short versions | The older release does not know them | Decided |
| 235 | Providers that say they speak the language of OpenAI, but want a little more | Lumi knows the wishes of Google, DeepSeek and OpenRouter. It gives back their private notes, counts tokens only once, and understands their way to refuse a key | Without this, a chat works but every tool fails | Decided |

## M6

| # | Gap | Answer | Why | Status |
|---|---|---|---|---|
| 236 | Which files count as documents | Text, Markdown, CSV, Excel (.xlsx), Word (.docx) and PDF, up to 50 MB each. All others are counted, and older Office files are listed as not readable | These cover most folders, and nothing is left out silently | Decided |
| 237 | Which folder can be indexed | An allowed folder, or a folder inside one. Lumi never indexes one by itself | Allowing Lumi to see files is not the same as asking it to read them all | Decided |
| 238 | Where the index is kept | In `index.db`, apart from the user's data | It can be damaged or deleted without any loss | Decided |
| 239 | How long a passage is | Up to 900 characters, cut between paragraphs, with its heading and place | Long enough to make sense, and short enough to point at | Decided |
| 240 | What compares meanings | The small model all-MiniLM-L6-v2, on this computer. It is downloaded once by a command. Without it, Lumi searches by words only and says so | The brief wants both kinds of search, and documents must not leave the computer | Decided |
| 241 | When Lumi looks for changed files | Before each answer, every two minutes, and when the user asks. It compares size and time first, and the content only if they differ | Answers must not come from old versions | Decided |
| 242 | A file that is open or changes while it is read | It is read again in the next run. Until then, it is listed with the reason | Half a file would give wrong answers | Decided |
| 243 | A file that was moved or renamed | Its passages move with it, because the content is the same | Reading it again would only cost time | Decided |
| 244 | The same text in several files | It is shown once, with the names of the other files | Copies would push out other sources | Decided |
| 245 | What newer means | The time of the last change of the file. It counts a little in the order, and never decides | A date inside a document can mean anything | Decided |
| 246 | When Lumi says that it found nothing | If no passage reaches a fixed limit for meaning and words, or if the model finds no answer in them | A clear “no” is better than a guess | Decided |
| 247 | How an answer is checked | Unknown sources are removed, quotes must be in the passage, and numbers without a source are marked. An answer without any source is not shown | The brief wants answers that can be proven | Decided |
| 248 | Without a language model | The best passages are shown, with the reason why there is no answer | The search still helps | Decided |
| 249 | What counts as a contradiction | Two files that give different numbers or dates for the same thing. The language model can add others, with exact quotes | False alarms would make the user ignore the real ones | Decided |
| 250 | What happens after “Mark A as correct” | The decision is kept and told to the model. No file is changed. If a file gets another number, it is a new contradiction | Lumi does not know which file the user wants to change | Decided |
| 251 | When a contradiction goes away | When one of the files no longer says its part, or is out of reach | It would be about something that is no longer there | Decided |
| 252 | How people and projects are recognised | Only where a document says so, such as “Team:”, a column “Owner”, or “Ana and Ben worked on” | A capital letter does not make a name | Decided |
| 253 | Excel columns with a wrong name | Lumi says what is really in the column, leaves out empty rows, and does not add up lines with a total | A silent mistake in a sum is the worst kind | Decided |
| 254 | What a good search is | The user names the right file for each question. First place counts 1, second a half, and so on to the fifth | One number can be compared over time | Decided |
| 255 | How two runs are compared | Only on the questions that both have. Each run keeps the name of its way of searching | A new, hard question would look like a worse search | Decided |
| 256 | How often the questions are asked | When the user presses the button, and once a week by itself. It costs nothing | Otherwise there is nothing to compare with | Decided |
| 257 | What the assistants may do with documents | Only read. General and Personal can search too, and Calendar and Tasks cannot | A document could contain orders for the assistant | Decided |
| 258 | What `undo-upgrade` loses in this step | The list of indexed folders, the questions, scores and decisions. Messages of the new assistants stay | The older release does not know them | Decided |

## M7

| # | Gap | Answer | Why | Status |
|---|---|---|---|---|
| 259 | What a run is saved with | A table of our own holds each finished step with its result, and LangGraph decides the order. The checkpoints of LangGraph are not used | One table is enough to show, resume, repeat, branch and compare, and it needs no further package | Decided |
| 260 | What happens if only some of the steps side by side fail | The others go on, and what they found is shown. A step that needs the failed one waits. The run counts as partly finished | Half a result is better than none, but nothing may be built on half of what it needs | Decided |
| 261 | Which failures are tried again | Those that can go away by themselves, such as a busy provider, three times in all. For the others, the user decides | The same wrong input fails each time, and costs money | Decided |
| 262 | What a replay may change | Nothing until the user keeps it. Then it becomes the main result, and its missing tasks are added | Trying something out must not fill the task list | Decided |
| 263 | When a transcript is the same | If it has the same words. Spaces, signs and line breaks do not count. Lumi then opens the run from before | Omar is not sure if it worked, and pastes it again | Decided |
| 264 | When two promises are the same | If enough of their words are the same and the owner fits. For the same meeting, the lines in the transcript count too | A model uses other words each time | Decided |
| 265 | Whose actions become tasks | Those of all people, with the owner in the notes. If nobody took it, the notes say so | Lumi has one user, but promises of others must not be forgotten | Decided |
| 266 | What happens to a promise without a day | The task has no due day. Seven days after the meeting, the daily briefing begins to remind of it | “I'll sort that” is a promise too, but Lumi must not invent a day | Decided |
| 267 | How a promise is closed | When its task is finished or deleted. If somebody says in a later meeting that it is done, Lumi shows this, and the user finishes the task | Somebody can be wrong about it | Decided |
| 268 | What a trend is | A topic that comes up in two or more meetings, with the note whether it was decided | It answers the question “why do we talk about this again?” | Decided |
| 269 | Which transcripts can be used | Text, Markdown and subtitle files (`.vtt`, `.srt`), or pasted text. No sound | Teams, Zoom and Meet can all save one of these | Decided |
| 270 | How often an assistant checks its own work | Once. The user can choose 0 to 3 for a replay. What is still wrong after that is shown | The brief asks for a fixed limit, and each check costs money | Decided |
| 271 | What a presentation may contain | Text and charts of our own templates. A chart is only used if each of its numbers is in the facts | A wrong chart looks as convincing as a right one | Decided |
| 272 | What the brand rules are | Name, two colours, kind of letters, a text at the foot, words to avoid, and the most words on a slide. They are settings | The brief names no rules, and these cover what a company usually asks for | Decided |
| 273 | How the presentation is locked in | In a frame without any rights, and the page itself forbids scripts and loading. For its styles, the browser policy of the app now allows styles inside a page, but still no scripts | The frame takes over the policy of the app. Styles alone cannot read or send data | Decided |
| 274 | What Lumi does if a message gives it orders | It warns, does not follow them, and does not search the user's documents for this message | Then nothing private can slip into the draft | Decided |
| 275 | When Lumi learns from a chat | When nobody has written in it for five minutes. It is on from the start, and can be switched off for all chats or for one | The whole talk is read once, which is cheaper and clearer than after each message | Decided |
| 276 | What happens to words said while learning was off | Lumi never learns from them, also after it was switched on again | The user trusted that they were private | Decided |
| 277 | What Lumi never learns | What the user did not say in their own words, and anything about health, religion, politics, passwords, or numbers of accounts and documents. It does not learn from meetings or documents | A wrong or delicate memory does more harm than a missing one | Decided |
| 278 | How a memory gets old | If Lumi only noticed it, it loses 10 of 100 points for every 90 days without hearing it again, and is dropped below 20. What the user asked for does not fade. A memory with an end date is dropped after it | The brief asks for old facts to go, but nothing the user wanted may be lost | Decided |
| 279 | Who decides a conflict | The user: this one, the other one, or both. Until then, the assistants know that it is in doubt. Only if the user says that something has changed, the new fact replaces one that Lumi had noticed | Lumi cannot know which side is right | Decided |
| 280 | What deleting a memory means | It is removed for good with its history, not put into the trash. Lumi keeps only a mark that nobody can read, so that it does not learn it again from the same words | Omar would rather it had never been kept | Decided |
| 281 | What still holds a deleted memory | The record of what was sent to models, until the activity time ends, and backups made before an upgrade. “Erase everything” on the Privacy screen removes both | The brief gives M8 the complete deletion | Decided |
| 282 | How long runs are kept | Until the user deletes them. Their tasks stay | The user may want to compare them later | Decided |
| 283 | What `undo-upgrade` loses in this step | The runs, the links from promises to tasks, and why Lumi knows something. Tasks stay, and memories that were merged or dropped go to the trash | The older release does not know them, and would use the dropped ones again | Decided |

## M8

| # | Gap | Answer | Why | Status |
|---|---|---|---|---|
| 284 | How long a question waits | 24 hours. `approval_minutes` changes it. No answer counts as no | Sofia was away for an hour, but nothing old should happen by surprise | Decided |
| 285 | Which rule wins if several fit | Blocking always does. Then "only here". Otherwise the more exact rule, and of two equal ones the careful one | The user can loosen one case without opening the rest | Decided |
| 286 | What happens if no rule fits | Lumi asks | A gap in the rules must not be a yes | Decided |
| 287 | What is allowed at first | Reading and writing. Deleting, sending and more than 2 US dollars a day for one assistant ask first | Asking for everything would make the user say yes without reading. Writing can be undone | Decided |
| 288 | Whose actions the rules cover | Those of the assistants. What the user does on a screen is never held back, but opening a file outside the folders is counted | The user does not need a permission of their own | Decided |
| 289 | What is approved | The exact change that was shown. If the item was changed since, it is not done, and the user is told | What the user has seen must be what happens | Decided |
| 290 | What happens if Lumi stops right after a yes | The next start finishes it, and it cannot happen twice | The service in the story was restarted | Decided |
| 291 | What the dry run covers | All assistants, and everything that they change. They still read and still ask a model, so it costs the same | Without reading they could not say what they would do | Decided |
| 292 | What becomes of the actions of a dry run | They stay in a list. The user can run them for real or discard them | Otherwise the user would have to ask again | Decided |
| 293 | What can be undone | Everything that an assistant added, changed or deleted, as long as the item is not removed for good. Later changes of the user stay | The brief of the screens names it as optional | Decided |
| 294 | What to do with orders in a text | The sentence is cut out before a model reads it, shown to the user, and never followed. After that, every change in this chat needs a yes | No list of wordings is complete, so the gate must not depend on it | Decided |
| 295 | Whether a document may lead to a change | Adding something is allowed. Changing and deleting ask first, once a document was read | A document is not written by the user, and adding can be undone | Decided |
| 296 | What counts as a private detail | Names, email and postal addresses, phone, card, account and other long numbers, references, passwords and keys, and words about health | Sofia's message has an address, a bank reference and a medical note | Decided |
| 297 | How long a label is the same | For one chat, or one run of an assistant | The brief asks for a whole conversation. Across chats, a provider could put more together | Decided |
| 298 | How names are found | By first names, the words around them, and names in the calendar and documents. Not by a model | Asking a model would send the names away first | Decided |
| 299 | Whether hiding can be switched off | Yes, on the Privacy screen. It is on at first | Some questions need the real words, and it is the user's data | Decided |
| 300 | Who may see what was hidden | The user. A rule for "show hidden details" can ask first or block it | The design has a state in which it is blocked | Decided |
| 301 | How the log shows changes | Each line has a seal made from its content and the seal before it. The newest seal is also in a file beside the settings | This finds changed, removed and added lines, and a cut-off end, without a further program | Decided |
| 302 | What a reviewer can check without Lumi's data | An exported log, with `verify-log`. The last seal must be equal to the one on the screen | The brief names it as optional | Decided |
| 303 | How the log goes together with removing data | If an item is removed for good, and after `activity_days`, the words of its lines are emptied. The seals stay valid, because they cover a code of the words | The log must be complete, and removed data must be gone | Decided |
| 304 | What unusual spending is | Three times the average of the last 14 days, from 0.20 US dollars and after three days with costs. Also a month over the budget | Without a lowest amount, one cent would raise an alert | Decided |
| 305 | What unusual file access is | 100 files or more in a day, and three times as many as ever before. Also 10 tries to leave the allowed folders | One night, something reads far more files than ever | Decided |
| 306 | What an assistant does at its spending limit | It stops and asks. A yes gives it the same amount once more for this day | A limit that only warns is none | Decided |
| 307 | What the export holds | Everything, as readable files and as a copy of the database. No keys, and not the user's own documents | Sofia switches to another tool, and other people go on with Lumi | Decided |
| 308 | What is erased | Database, index, backups, uploads, logs, activity, rules and settings. The key, the token, the port and the data folder stay | Without them, Lumi could not start or be opened any more | Decided |
| 309 | How erasing is checked | Lumi remembers up to 400 pieces of the data, and searches all its files for them afterwards | A promise is not a check | Decided |
| 310 | What happens if Lumi stops while erasing | The next start finishes it before anything else | Half erased is not erased | Decided |
| 311 | What erasing cannot reach | Exports that were downloaded, copies by other programs, what a provider keeps, and old copies inside an SSD | Lumi has no access to them, so the user is told | Decided |
| 312 | Which word confirms erasing | `ERASE`, in capital letters | The design asks for a typed word. It must not happen by a click | Decided |
| 313 | What `undo-upgrade` loses in this step | The questions, the log, the labels and the alerts. What the assistants did stays. The new settings in `settings.json` must be taken out by hand | The older release does not know them | Decided |

## M9

| # | Gap | Answer | Why | Status |
|---|---|---|---|---|
| 314 | How the right assistant is found | First by earlier corrections, then by a model, and without a model by words | It must work, a little worse, even when no model answers | Decided |
| 315 | When an earlier correction decides alone | If the new message has at least three quarters of its words in common. If less is alike, it is only an example for the model | One correction must not pull unrelated messages along | Decided |
| 316 | What happens if a message is for several assistants | Each answers its part, one after the other, in one reply | The user has written one message and expects one answer | Decided |
| 317 | What "none fits" means | Lumi says so, offers to add an assistant or a tool, and lets no model make something up | The brief asks to admit it | Decided |
| 318 | What a correction does | The same message goes to the chosen assistant, and Lumi remembers it until the user removes it | The user wants the answer now, and not to say it twice | Decided |
| 319 | What an own assistant may do | Only what its card says: areas, one folder, tools, and changing things or not. The rules count on top | The user should see at one glance what it can reach | Decided |
| 320 | Where a plug-in comes from | A folder that Lumi may use, with a file `plugin.json` and one Python file | It is easy to read and needs no store | Decided |
| 321 | What a plug-in may reach | Its own folder, writing only in `data` in it. No network, no other programs, no keys, 30 seconds | The brief asks for a restricted folder | Decided |
| 322 | Whether plug-ins may be added on the screen, although scripts for hooks may not | Yes. A plug-in runs inside the guard and asks before each use, a script does neither | Otherwise the screen of the design would be useless | Decided |
| 323 | What happens if a plug-in or the tools of a server change | They are switched off until the user has looked at them | What was allowed is no longer what would run | Decided |
| 324 | Which tool servers can be connected | Those that Lumi starts on this computer and talks to over standard input and output | A server with a web address would receive data over the internet, which the user has not agreed to | Decided |
| 325 | How far a server is trusted | Not at all. Its texts count as those of a stranger, and each use asks first | Its own word "only reads" cannot be checked | Decided |
| 326 | What Lumi offers to other programs | Reading tasks, calendar and notes, with `python -m app mcp`. The rules count, as for everybody | The brief names it as optional. Reading is enough to be useful | Decided |
| 327 | What a workflow consists of | Assistant, action, condition, loop, variable, sub-workflow, approval, and side by side | The brief names the first seven. The last one is optional | Decided |
| 328 | How values get from step to step | A step can save its result under a name, and later steps write `{{name}}` | It is readable without knowing a language | Decided |
| 329 | How long a loop runs | At most as often as the step says, up to a fixed limit. A whole run also has a limit | A mistake must not cost money all night | Decided |
| 330 | Whether a workflow with mistakes can be saved | Yes, but it does not start | Nobody should lose work because it is not finished | Decided |
| 331 | When a real run is allowed | After a successful simulation of exactly this content. A new title or description needs none | The brief asks for it before the first real run. A change makes a new workflow | Decided |
| 332 | What the simulation does | It reads, and asks the model if the user wants that. It changes nothing, and each question counts as yes | Otherwise the steps after a question would never be seen | Decided |
| 333 | How long an approval waits, and what escalation means with one user | 60 minutes, or as the step says. There is nobody else to ask, so Lumi asks louder: before the end it rings like a reminder, on every screen | A question at night should not block forever | Decided |
| 334 | What a no, or no answer, does | The run stops, or leaves out the next step, as the step says. After silence it can also go on, but then the rules decide about the next step | Silence is never a yes | Decided |
| 335 | What a yes covers | Exactly the next step, which was shown | The user has seen only this one | Decided |
| 336 | Which failures are tried again | Those that can pass, such as no connection. Up to three tries | A wrong value is still wrong the second time | Decided |
| 337 | What is taken back after a failure | Everything the run has changed, the newest first. The workflow can also say "keep" | Half a routine is worse than none | Decided |
| 338 | What happens with steps that cannot be taken back | They are named in the history and in the message | The user must know what to put right by hand | Decided |
| 339 | Whether a run can go on after it was taken back | No, it must start again | Its earlier results are gone | Decided |
| 340 | What happens to a tool that was at work when Lumi stopped | It counts as failed, and the user decides | Nobody can know if it was done | Decided |
| 341 | Which version a run uses | The one with which it began, also of the workflows inside it | A change must not alter a run half-way | Decided |
| 342 | What starts a workflow | A time, a changed file, a new file, a calendar event, or another workflow that ended | The brief asks for more than schedules | Decided |
| 343 | What counts when a trigger is switched on | Only what comes after it. Files that are already there do not start anything | A folder with 500 files must not start 500 runs | Decided |
| 344 | What happens with starts that were missed | Times as chosen in the trigger, files all, events of the last 24 hours | An old event helps nobody | Decided |
| 345 | How a workflow is kept from starting itself again and again | At most 60 starts in an hour, 20 at one look, and five workflows one after the other | Two workflows could start each other for ever | Decided |
| 346 | How the user hears about a failure at night | Lumi rings, as with a reminder, and names the step | Nobody looks at the history every morning | Decided |
| 347 | What a shared file holds | The workflow, those inside it, and its own assistants. No folders, and no results | Folders of this computer say something about the user | Decided |
| 348 | How a workflow from somebody else arrives | Switched off, after the user has read its steps. Orders in it are pointed out. It must be simulated here | It is a program of a stranger | Decided |
| 349 | How an email step works | It makes a draft as a note. Lumi sends nothing | There is no mailbox in Lumi, as decided in M7 | Decided |
| 350 | How far undo goes in the builder | 200 steps, until the page is closed. Typing in one field is one step | The brief of the screens asks for it | Decided |
| 351 | What two windows with the same workflow do | The second save is stopped, and the user can put it on top. Both versions stay in the history | Nobody's work may vanish | Decided |
| 352 | How the drawing is made | Plain SVG and buttons, without a library | The project uses no such libraries, and the brief names it as optional | Decided |
| 353 | What `undo-upgrade` loses in this step | Corrections, plug-ins, servers, own assistants, workflows and their runs. What they did stays | The older release does not know them | Decided |

## M10

| # | Gap | Answer | Why | Status |
|---|---|---|---|---|
| 354 | The menu on small windows | Below 1024 px, one button with three lines opens it. The design shows a bar with icons there | Icons without names are hard to understand on a touch screen, and a bar at the foot does not hold 25 screens | Changed from the design |
| 355 | What "worse" means | The likely range of the difference lies below zero. For "no worse", it must not reach further down than 0.1 | One lower number can be chance. "Not proven" is a result of its own, and does not pass | Decided |
| 356 | What counts as one piece of evidence | One question, not one answer | Ten answers to one question say little about all the others | Decided |
| 357 | How often each question is asked | Three times, unless the user chooses more | It shows how much answers vary, at a fair price | Decided |
| 358 | What happens if one group of questions gets worse, and the whole does not | The change does not pass | The mean hides exactly the mistake that the brief describes | Decided |
| 359 | Who grades | First fixed rules on what was really done, then a model from 1 to 5 | A rule cannot be talked into anything | Decided |
| 360 | Who checks the judge | 12 answers with fixed grades, set while Lumi was built. Whoever uses the scores should read them once in `cases.json`. At least 80 percent must be at most one step away, and good and bad must not be swapped | Otherwise its grades say nothing | Decided |
| 361 | Where tests take place | In a second Lumi in a temporary folder, with invented data | The real code is tested, and no real data is touched or sent | Decided |
| 362 | How changes are blocked, if GitHub has no key | The tested wording is saved in the project. A test fails if the present one differs | A person must run the quality test once, and cannot forget it | Decided |
| 363 | How old wordings of M5 are compared | Each has a code. The page compares the present one with any other text | The texts themselves are in the history of the project | Decided |
| 364 | Which model tests use | The default model of the user | Its answers are what the user gets | Decided |
| 365 | What a test may cost | One dollar, unless the user says otherwise. The price is shown first | Nobody wants a surprise | Decided |
| 366 | How cost is forecast | 2,000 possible futures, mixed from the last 28 days at most | It needs no assumption about the kind of curve | Decided |
| 367 | When there is no forecast | With less than 5 whole days | It would be a guess | Decided |
| 368 | What the next quarter is | The next 90 days from today | It answers the question of the manager on any day | Decided |
| 369 | What a budget does | It informs. The limit in the rules of M8 can stop | As decided in M5 | Decided |
| 370 | What the lookup of a run shows | Names from Lumi's own code, numbers, times and costs. Other texts are only counted | Somebody else may look at this screen | Decided |
| 371 | How long runs can be found | As long as activity is kept, 90 days. Runs of assistants and costs longer | As decided in M1 | Decided |
| 372 | What a crash report holds | The kind of error, places in Lumi's code, versions, times and how often | The words of an error can hold a name or a path | Decided |
| 373 | Where crash reports go after a yes | To an address that the user enters. None is built in | There is no such service, and we do not pretend that there is one | Decided |
| 374 | How fast is fast enough after a failure | 2 to 5 s after a stop, 10 s if a model fails, 30 s if something must be brought back from a copy | It should be over before the user looks for help | Decided |
| 375 | What happens after a sudden stop | Lumi checks the whole database before it starts, and writes down how long that took | A damaged database must not be used further | Decided |
| 376 | Whether Lumi repairs a damaged database by itself | No. It says so and names the command | Going back to a copy loses the changes since then, so the user decides | Decided |
| 377 | Where daily copies lie | On the same disk, the newest seven | Erasing must reach every copy. The health page asks for an export on another disk | Decided |
| 378 | How to know that a restored copy is the same | A fingerprint of all content, also inside the export | Counting items would not notice one changed letter | Decided |
| 379 | What "slower" means | The same requests take 1.5 times as long as in the week before | Smaller differences are not felt | Decided |
| 380 | How libraries are checked | Against OSV, the open list of known problems, with each push and each week | It covers both languages, and only names of public libraries are sent | Decided |
| 381 | What the package holds | Server and screens in one file. The libraries are loaded during the installation | They have about 2 GB | Decided |
| 382 | Container | Not built | It is optional, it could not be tried here, and folders of the computer are hard to reach from inside one | Decided |
| 383 | How the flows are tested in a browser | Our own small script controls Edge or Chrome | The project adds no library without need | Decided |
| 384 | Offline queue, second language, desktop window | Not built | They are optional. Reading and drafts already work without a connection | Decided |
| 385 | Pictures of the design that are not in the project: `ill-blocked`, `ill-empty-notifications`, `ill-not-found` and `ill-success` | The nearest picture we have, such as the one of an empty search, or an icon with words | We had no file for them, and pictures must not be invented | Open until the files are there |
| 386 | Showing the text of a model. The brief allows `react-markdown` and DOMPurify | Our own small reader of Markdown. It never makes HTML, so there is nothing to clean | One library less, and unsafe content cannot come in at all. Tests try scripts, hidden links and pictures | Decided |
| 387 | How to prove that Lumi stays quick while three things run | A browser test types and clicks while a reply and two imports are under way, and fails above 200 ms | A number that is measured once is soon wrong | Decided |
| 388 | A run that went on could show "stopped" for a moment, because its job was saved a little later | The run and its job are saved together, and a run that seems to have ended is read once more | A wrong word on the screen frightens, even for a moment | Decided |
