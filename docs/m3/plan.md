# M3 plan: calendar, files and local API

**Goal.** A calendar that is right about time, a file area that never leaves the folders the user allows,
and a local API that other tools can use safely.

## What we build

| Part | Outcome |
|---|---|
| Repeating events | Daily, weekly, monthly and yearly, with an end and with exceptions, correct across clock changes |
| Calendar rules | Read any range with repeats filled in, mark clashes, change "this one", "this and following" or "all" |
| Date phrases | "next Friday 5pm" becomes a time, and the user sees how it was understood before saving |
| Allowed folders | The user names the folders, each read only or read and write. Every file operation is confined to them |
| Script hooks | Local scripts are told when a task or an event changes, and the user can see what each was told |
| API protection | Limits on request rate and size, and a check that requests are meant for this computer |
| API versions | A written rule for new versions, and a way to mark an old one as ending |
| Sample data | Events with repeats, and calendars exported from other tools (`.ics`) |
| Client | Month, week and day views, an event editor, and a files screen |

**Stretch items included:** repeats shown when the calendar is read, clash hints, a list of what each script
was told, and dragging an event to move it.

## Key decisions

- **A repeating event follows the clock of its own zone.** "Every Monday 9:00 in Zurich" stays at 9:00 there,
  so it moves in India when Europe changes its clocks. A single event keeps its exact moment.
- **One record holds the whole series**, with its rule and its exceptions. A change is one save, so the
  history, the conflict check and the undo of M2 work for it too. Repeats are worked out when they are read.
- **"This and following"** ends the old series and starts a new one, in one transaction.
- **Clashes** compare exact moments, never clock times. They are a hint and never block a save.
- **Paths are followed to the real place first, and then checked.** This covers `..`, links and other
  spellings. Everything outside gets the same answer, whether it exists or not.
- **Lumi's own folder is always closed**, because it holds the keys and the data.
- **A hook is saved together with the change that caused it**, so a crash cannot lose it. Scripts can be
  added only on the command line, because the API must not be able to start new programs.
- **We write the rules for repeats, phrases and `.ics` files ourselves.** No new library is needed.

## Risks

| Risk | How we reduce it |
|---|---|
| An event is an hour off after a clock change | Tests with the days when clocks change, in several zones, and with times that are skipped or happen twice |
| A trick with a path leaves the allowed folders | One gate for every file operation, tested with links, `..`, short names, network and device paths |
| A phrase is understood wrongly | Nothing is saved before the user has seen the result. Unclear phrases are refused with a reason |
| A script hangs or fails | It gets a time limit and three tries, and never delays the user's own save |
| A rule without an end fills the memory | Only the range that is asked for is worked out, and its length is limited |
| An import with thousands of requests is cut off | A clear "try again in n seconds" answer, and the save ids of M2 make repeating safe |
| Another website or computer reaches the API | It listens on this computer only, checks the host name and needs a session |

## Assumptions

- Phrases are in English. Other languages can be added later.
- Lumi can show and change text files. Reading Word, Excel and PDF files comes with M4 and M6.
- The user types or pastes the path of a folder, because a web page cannot see folders on the computer.

## What the brief does not say

The open points and our answers are in the [gap log](../gap-log.md). The main ones are what a repeat does at a
time that does not exist, what a script receives, and what happens to exceptions when a series changes.

## Done when

1. A weekly meeting in Zurich is at the right time in India before and after Europe changes its clocks.
2. A flight that lands after midnight in another zone is shown correctly, also when it repeats.
3. One moved and one skipped meeting stay so after a change to the whole series.
4. Two events clash only if their moments overlap.
5. No path leaves the allowed folders, and the answer never tells whether something exists there.
6. A repeated import adds nothing twice, and too many or too large requests get a clear answer.
7. A script is told once that a task was completed, even after a restart, and the user can see it.
8. The calendar works with the keyboard and scores at least 95 for accessibility.
9. All M1 and M2 checks still pass.
