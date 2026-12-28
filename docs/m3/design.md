# M3 design note

What we built, why, and where it differs from the brief. The plan is in [plan.md](plan.md) and every
open point is in the [gap log](../gap-log.md).

## How it fits together

```text
Browser or your own script               This computer only (server)
                                         protection   right address, size, pace, API version
calendar and files screens   - HTTP ->   api          routes without rules of their own
  one door for every change              services     calendar, files, hooks
                                           repeats    works out the times of a series
                                           boundary   the one gate for every file
your script  <- message on its input -   hooks        sent after the change is saved
```

## Main decisions

| Decision | Reason | What we gave up |
|---|---|---|
| A repeating event follows the clock of its own zone | "Every Monday 9:00 in Zurich" must stay at 9:00 there | It moves for people in other zones. The app says when |
| One record holds the whole series, and the times are worked out when they are read | One change is one save, so history, conflicts and undo work as for a note | Reading does more work. At most 62 days are read at once |
| "This and following" ends the series and starts a new one, in one transaction | Each series keeps one simple rule | Afterwards, they are two events |
| A clash compares exact moments, and never stops a save | Only the user knows if it matters | None so far |
| A time in words is shown before it is used | A wrong guess must not slip in | One more click |
| A path is followed to its real place first, and only then checked | `..`, links and other spellings cannot get around it | Hard links are not noticed |
| Everything outside gets the same answer | Even the name of a file can be private | The answer does not help with a typing mistake |
| A message to a script is saved together with the change | A crash cannot lose it | After a crash, a script can hear the same message twice, with the same id |
| Scripts can be added only on the command line | The API must not be able to start programs | There is no screen for it |
| The limits are high, and a refused request changes nothing | A normal script never meets them, and it can always repeat | None so far |
| A version of the API works for at least six months after the next one | Scripts of other people keep working | Two versions to look after for that time |
| The rules for repeats, words and `.ics` files are our own code | No new library is needed | English only, and rare calendar rules are refused with a reason |

## Is anybody else able to reach Lumi?

No. Lumi listens on `127.0.0.1` only, so other computers on the same wifi get no answer. A website that
is open in the browser is refused by its `Origin` and `Host` headers. A program on this computer needs
the token.

## Where we differ from the design

- The user pastes the path of a folder, because a web page cannot see the folders of the computer.
- The files screen has a box to go to a folder, and a window to read and change a text file.
- The user can choose on which day the week starts.
- A clash turns an event red but keeps an edge in the project's colour.

## Known limits

- Times in words are understood in English only.
- Files that are not text are listed but not opened. Reading documents comes with a later milestone.
- What each script was told is shown by the `hooks told` command and the API, not on a screen.
- Going back to the previous release keeps each series as a single event, and forgets the allowed folders
  and the scripts. The command says so first and makes a backup.

## Demonstration

Set up and start Lumi as the README describes, and load the sample data. Then:

1. **Time in words:** in **Calendar**, press `N` and type `every wednesday 10am` in the "When" box. Lumi
   shows how it understood you. Choose **Looks right** and save.
2. **One moves, the others stay:** drag one of these events to Thursday and choose **Only this event**.
   Its details list the exception. Then change the title and choose **All events**. The exception stays.
3. **Clocks change:** make an event on 23 March 2026 at 9:00 in the zone Europe/Zurich, repeating every
   week. In India it is at 13:30, and from 30 March at 12:30, because Zurich changed its clocks. The
   details say so.
4. **After midnight:** make a flight on Friday from 23:30 in Asia/Kolkata to 06:10 on Saturday in
   Europe/Zurich, every week. It is shown on both days, with the time at each place.
5. **Clash:** make two events that overlap. The form warns, and both turn red.
6. **Two tabs:** open one event in two tabs and change its title in both. The second save shows both
   versions, and the user chooses.
7. **Outside:** in **Files**, allow one folder. Then go to `C:\Windows`. It is blocked, and the answer is
   the same for a folder that does not exist.
8. **A script:** add one as the README shows, and finish a task. `python -m app hooks told` shows what it
   was told.
9. **Too much:** run `python -m pytest -k protection`. It sends too many and too large requests, ends an
   old version of the API, and pretends to be another website.
10. **Going back:** run `python -m app undo-upgrade`. It explains what would be lost and changes nothing.
