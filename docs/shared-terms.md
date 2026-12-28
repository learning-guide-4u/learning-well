# Shared terms

What the main words in Lumi mean. The code is in `server/app/core/records.py`.

| Term | Meaning | Its own fields |
|---|---|---|
| Task | Something to do | title, status, priority, due, project (its id), notes |
| Event | Something in the calendar | title, start, end |
| Note | Text to keep | title, text, tags, pinned |
| Conversation | A chat | title, whether learning is paused |
| Message | One thing said in a conversation | conversation, role (user or assistant), text |
| Project | A name that groups tasks | title |
| Workflow | A routine that the user defines | title, steps |
| Memory | A fact that Lumi remembers about the user | text, the record it came from |

Every record also has an `id`, a `version`, and the times it was created and updated, in UTC.

## Links

| Link | When the other one is in the trash | When it is removed for good |
|---|---|---|
| Task to project | The task stays and shows no project | The task stays without a project |
| Message to conversation | The message is hidden too | The message is removed too |
| Memory to its source | The memory stays | The memory stays and its source is gone |

## Times

- **An exact time** is saved with its zone: `{ "at": "2026-03-07T06:10:00+01:00", "zone": "Europe/Zurich" }`.
  A time without a zone is refused, because nobody can tell which moment it means.
- **A whole day** is saved as a date only: `"2026-03-12"`. It is the same day in every zone.
- An event has a separate zone for its start and its end, so a flight can start in one zone and land
  in another. If it uses whole days, the last day is included.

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
