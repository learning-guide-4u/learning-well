# Shared terms

What the main words in Lumi mean. The code is in `server/app/core/records.py`.

| Term | Meaning | Its own fields |
|---|---|---|
| Task | Something to do | title, status, priority, due, project (its id), notes |
| Event | Something in the calendar | title, start, end, location, attendees, project (its id), notes, repeat, exceptions |
| Note | Text to keep | title, text, tags, pinned |
| Conversation | A chat | title, whether learning is paused, a short version of its older messages |
| Message | One thing said in a conversation | conversation, role (user or assistant), text, state (complete, stopped or incomplete), which assistant wrote it, what it did, and what went wrong |
| Reminder | Something to say at the right time | title, what (reminder or briefing), start, repeat, missed (late, merge or drop), whether it is on |
| Project | A name that groups tasks and events | title |
| Workflow | A routine that the user defines | title, steps |
| Memory | A fact that Lumi remembers about the user | text, the record it came from, the user's own words, how sure Lumi is, until when it holds, its state, what it was merged into or is in conflict with, the one assistant it is for |

Every record also has an `id`, a `version`, and the times it was created and updated, in UTC.

## Links

| Link | When the other one is in the trash | When it is removed for good |
|---|---|---|
| Task or event to project | It stays and shows no project | It stays without a project |
| Message to conversation | The message is hidden too | The message is removed too |
| Memory to its source | The memory stays | The memory stays and its source is gone |

## Times

- **An exact time** is saved with its zone: `{ "at": "2026-03-07T06:10:00+01:00", "zone": "Europe/Zurich" }`.
  A time without a zone is refused, because nobody can tell which moment it means.
- **A whole day** is saved as a date only: `"2026-03-12"`. It is the same day in every zone.
- An event has a separate zone for its start and its end, so a flight can start in one zone and land
  in another. If it uses whole days, the last day is included.

## Repeating events

The code that works out the times is in `server/app/core/repeats.py`.

- **One record holds the whole series**: the first time, the rule (`repeat`) and the `exceptions`.
- **The rule** says how often: every n days, weeks, months or years. A weekly event can have several
  weekdays. A monthly one is on the same date, or on a weekday such as the second Tuesday
  (`week_of_month` is 2) or the last Friday (-1). It ends after `until`, after `count` times, or never.
- **An exception** changes or skips one time. It is found by the day on which that time would usually
  start, in the zone of the start, so it is still found after the event was moved.
- **The start keeps its clock time** in its own zone, and the event keeps its length.
  A clock time that is skipped moves forward. Of a clock time that happens twice, the first is used.

## Jobs, reminders and uploads

These words have one meaning in the code, on the screens and in the API.

- **A reminder** is a record. It says what to do and when. **A job** is one piece of work that Lumi does in
  the background, such as one ringing of that reminder, or one import.
- **A schedule** holds the next time of each reminder. The next time and the job are saved together, so a
  time is neither lost nor used twice.
- **The state of a job:** `waiting`, `running`, `retrying` (failed, gets another try), `done`, `failed` (gave
  up, on the dead list), `cancelled`, or `dropped` (missed, and the rule says to leave it).
- **An upload** is a file on its way into Lumi: `uploading`, `sent` or `blocked`. After it is sent, a job
  imports it.

## Language models

- **A provider** is a company, or a program on this computer, that offers models. **A model** is named with its
  provider, such as `anthropic/claude-opus-5-6`.
- **A token** is about three quarters of a word. Providers charge for the tokens that they read and write.
- **The gateway** is the one place that asks models. **An assistant** is a set of instructions and tools. It works
  with every model.
- **A try** is one question to one model. It has a result and a cost, also if it failed. **A fallback** is a
  model that is asked when the one before it has failed.

## Documents

- **An indexed folder** is an allowed folder, or a part of one, that the user has asked Lumi to read.
- **The index** is what Lumi has read from it. It is never the original, and can be built again.
- **A passage** is a short piece of a document that knows its place, such as "page 3" or "rows 3–8".
- **A source** is a passage that an answer uses. Its number is only valid within that answer.
- **Searching by meaning** compares lists of 384 numbers that a small model makes from each text. Similar texts get
  similar numbers.
- **A contradiction** has two to four sides. Each side is a quote from another document. It is `open`, `settled` (the
  user chose a side) or `ignored`.
- **The question set** holds questions of the user with the file that has the answer. **A run** asks them all once
  and gives a score from 0 to 1.

## Runs

- **A run** is one piece of work of an assistant that works in steps: the notes of a meeting, a presentation or a draft.
- **A step** is `waiting`, `running`, `done`, `failed`, or `paused` because it needs a step that failed.
- **The state of a run:** `waiting`, `running`, `done`, `partly` (something is missing), `failed`, or `stopped`.
- **To resume** is to go on with the same run. **A replay** is a new run with the same input. **A branch** is a replay
  that takes over the steps before the chosen one.
- **The main run** is the one that counts, and the only one whose tasks are added. To keep a replay makes it the main
  one.
- **A promise** links what somebody said in a meeting to a task. It is open as long as the task is.

## Memory

- **How sure Lumi is** goes from 0 to 100. It is 100 if the user asked for it. If Lumi only noticed it, it goes down
  with time.
- **The state of a memory:** `active`, `conflict` (it counts, but is in doubt), `merged` (another one says the same) or
  `dropped` (too old, or no longer true). The last two are kept only to be shown.
- **To forget** removes a memory for good. It does not go to the trash.

## Safety

- **A rule** says who may do what, where, and with which decision: `allow`, `ask`, `block` or `only` (only here).
- **An operation** is one change that an assistant wants to make. It is `waiting`, `approved`, `done`, `failed`, `denied`,
  `expired` (nobody answered), `would` (only a dry run) or `undone`.
- **A dry run** shows what would happen and changes nothing.
- **An order** is a sentence in a text that tells an assistant what to do, although the user did not write it.
- **A label** such as `[PERSON_1]` stands for a private detail while a model works. It is the same in the whole chat.
- **The audit log** has one line for everything that an assistant did or was refused. **A seal** is a code made from a line and
  the seal before it.
- **To remove for good** takes one item out of the trash and out of the log. **To erase** removes everything.

## Assistants, tools and workflows

- **A route** says which assistant got which part of a message, and why. **A correction** is a message that the user has
  sent to another assistant.
- **An own assistant** is one that the user has made. Its name in the data begins with `own:`.
- **A tool** is one thing that a program of somebody else can do. It comes from **a plug-in**, which is a folder with a
  Python program, or from **a tool server**, which speaks MCP.
- **A workflow** is a list of steps. **A trigger** starts it. **To simulate** is to go through it without changing anything.
- **A step** is of one of these kinds: `assistant`, `action`, `condition`, `loop`, `variable`, `workflow` (another one),
  `approval` or `parallel` (side by side).
- **A variable** is written as `{{name}}`. A step can save its result under such a name.
- **The state of a workflow run:** `waiting`, `running`, `asking` (it waits for the user), `done`, `failed`, `stopped` or
  `undone`.

## Monitoring

- **A quality test** asks assistants questions with known answers. Its kinds are `test`, `compare` (two wordings) and
  `judge` (the judge itself).
- **A case** is one test question, with what a good answer needs. **A score** is between 0 and 1.
- **The judge** is a language model that grades answers. **The wording** is the instructions of an assistant.
- **The verdict** of a comparison is `better`, `worse`, `same` (no worse) or `unsure` (not proven).
- **A forecast** is a range in which 8 of 10 possible results lie.
- **A fingerprint** is a short code for all data. Equal codes mean equal data.
- **A drill** causes a failure in a practice copy, to see if Lumi recovers.
- **A crash report** describes an error inside Lumi, without any words of the user.

## Allowed folders

Lumi can only use folders that the user has allowed. There is one gate for this, in
`server/app/core/boundary.py`, and everything that reads or writes files must use it.

- **A path is first followed to its real place** and then compared. So `..`, links and other spellings
  do not lead out.
- **Outside, the answer is always the same**, whether something exists there or not.
- **Lumi's own settings and data folders are always closed**, also inside an allowed folder.
- **A folder is allowed for reading, or for reading and writing.** Of two folders inside each other,
  the inner one decides.

## Text

Text is saved exactly as written, in any language, including spaces and emoji. The one exception is half
a character, such as an emoji that was cut in two. No file can store it, so it becomes `�`.

## Version and format

| Number | Changes when | Used for |
|---|---|---|
| `version` | The user or an assistant changes the record | Spotting changes made from an old copy |
| `format` | A new release changes the shape of a kind of record | Opening records saved by an older release |

To change the shape of a record:

1. Change the class in `records.py`.
2. Add one step to `UPGRADES` that turns the previous format into the new one.
3. Add a new sample file in `server/tests/samples`. Never change an old sample. A test loads them all.

A record from a newer release is refused with a request to update Lumi, so nothing in it is lost.
