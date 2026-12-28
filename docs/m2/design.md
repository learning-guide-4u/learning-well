# M2 design note

What we built, why, and where it differs from the brief. The plan is in [plan.md](plan.md) and every
open point is in the [gap log](../gap-log.md).

## How it fits together

```text
Browser (client)                         This computer only (server)
pages > organisms > molecules > atoms    api > services > repositories > models
  autosave, retry, drafts      - HTTP ->   one save = record + history + search
  windowed list, quick menu                lumi.db (one SQLite file), backups/
```

## Main decisions

| Decision | Reason | What we gave up |
|---|---|---|
| One table for all kinds of records, with the content checked by the classes of M1 | A new kind or field needs no change to the database | The database itself cannot check a single field |
| Record, history and search change in one transaction | A power cut leaves the old state or the new one, never half of each | None so far |
| History keeps a full copy of each version | Restoring cannot fail halfway | More disk space. Quick saves are thinned out after a day |
| Changes to different fields are combined. Changes to the same field are decided by the user | "The last save wins" would lose work silently | The user sometimes has to choose |
| Each save has its own id | A retry after a lost answer is never carried out twice | None so far |
| Deleting only marks an item. The keeping rules remove it later | Mistakes can be undone | Deleted text stays on the disk for the time in the settings |
| A backup is made before each change to the structure | An upgrade can never cost a year of data | Disk space for 30 days |
| Search is SQLite's own FTS5 | No other program, and it changes together with the records | It finds words and their beginnings, not typing mistakes |
| Notes save themselves, tasks have a Save button | A note is written over minutes. A task is a short form that must be checked first | Two ways of saving to learn |
| Long lists draw only the rows in view | 10,000 notes scroll at 60 frames per second | Every row has the same height |

## Where we differ from the design

- The trash is a screen of its own, not a tab in Notes, because it also holds tasks and projects.
- Notes can be sorted. The brief asks for it, but the design does not show it.
- The history has a tick box to show every save.
- The quick menu searches, but does not answer questions until the chat exists.
- Pictures and formatted text in notes are not shown. A note is plain text.

## Known limits

- Events, conversations, workflows and memories are stored and can be restored, but have no screen yet.
- Names of projects are not part of the search.
- Going back to an earlier database structure loses what only the newer one can hold. The command says
  this first, and makes a backup.
- One Lumi server uses the database at a time.

## Demonstration

Set up and start Lumi as the README describes, and load the sample data. Then:

1. **Search:** press `Ctrl+K` and type a word from a note. In Notes, tick **Also search older versions**
   to find a word that is only in an earlier text.
2. **Autosave:** open a note, type and pause. The label changes from "Not saved yet" to "Saved".
3. **Weak connection:** stop the server and type in the note. The label shows "Retrying 2 of 3", then
   "Not saved". Start the server again, and the text is saved by itself, once.
4. **Changed elsewhere:** open one note in two tabs and change the same line in both, quickly one after
   the other. Both texts appear side by side, with the lines that differ marked.
5. **History:** open **History**, tick **Show every save**, compare two versions and restore the older
   one. It becomes a new version.
6. **Deleted project:** delete a project that has tasks. The question says how many. They stay, and
   restoring the project in **Trash** brings the link back.
7. **What disappears, and when:** **Trash** shows the date for each item, and what goes there soon.
   The times are in **Settings**.
8. **Power cut:** run `python -m pytest -k killed`. The test stops Lumi in the middle of saving, and
   finds every confirmed save again.
9. **10,000 notes:** run `npx.cmd vitest run -t "10,000 rows"` in the client folder.
10. **What happened:** run `python -m app activity`. Every request and clean-up is listed.
