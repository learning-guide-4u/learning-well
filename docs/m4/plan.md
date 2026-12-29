# M4 plan: streaming, jobs and uploads

**Goal.** Lumi stays quick while slow work goes on, does what it was asked to do at the right time, and always
says what it is doing.

## What we build

| Part | Outcome |
|---|---|
| Streaming chat | A reply appears bit by bit. It can be stopped, picked up after a lost connection, and continued later |
| Job queue | Kept in the database, with priorities, growing waits between tries, and a dead list |
| Work limiter | At most a chosen number of long jobs at once. Reminders and the user's own requests never wait for them |
| Reminders and briefing | Once or repeating, with a rule for what happens to a time that was missed |
| Uploads and imports | Sent in pieces, can pause and resume, checked by content, imported as a job that can be cancelled |
| Live feed | One connection that carries the news about all jobs, uploads and reminders |
| Reuse of results | The calendar is worked out again only after something was saved |
| Client | Chat, Jobs and Reminders screens |

**Stretch items included:** a measurement of the separate process, pausing the queue, the reason why a job was
late or dropped, and the time left for a job.

## Key decisions

- **A reply is written by a task of its own, not by the request.** The request only reads along. So a lost
  connection loses nothing, and a reader can come back and ask for the text from a given place.
- **A reply that nobody reads for 10 seconds is ended** and marked as incomplete. Closing the window therefore
  stops the work, and a short loss of the connection does not.
- **Until M5 brings a language model, a local helper writes the reply.** It says so, and lists what it finds in
  the user's own notes and tasks. M5 replaces this one part.
- **A job may run twice after a crash, but its result is saved once.** Every import gives each document a fixed
  id. For a note, it is made from its file name and its text.
- **A reminder is a record, like a task.** History, trash, undo and the conflict check of M2 work for it too.
- **A reminder follows the clock of its own zone. The briefing follows the user,** because it belongs to the
  morning, wherever that is.
- **A file is judged by its content, never by its name.** An archive is read in memory and never unpacked.
- **No new library is needed.**

## Risks

| Risk | How we reduce it |
|---|---|
| A burst of jobs blocks the user | The limiter, a separate process for large files, and a test that measures the answers meanwhile |
| Half a reply looks finished | It is saved as incomplete from the first moment, and marked complete only at the very end |
| A job that crashes Lumi runs forever | A try is counted before the job starts, so it reaches the dead list |
| A reminder rings twice or never after sleep, travel or a clock change | The jobs and the next time are saved together, and each time has a unique key |
| A small archive that unpacks to a huge one | Limits on the number and the real size of its documents, checked while reading |
| Many open connections block the browser | One feed for each window in sight, and one for all hidden windows together |

## Assumptions

- Lumi runs only while the laptop is on. There is no service that wakes it up.
- The documents are text, Markdown, Word, calendar files, or archives of these. PDF files need a library, so
  that is decided together with M6.

## What the brief does not say

The open points and our answers are in the [gap log](../gap-log.md), from row 180. The main ones are what
closing the window means for a reply, what each kind of job does after a missed time, and what stays after a
cancelled import.

## Done when

1. A reply can be stopped, and one that was cut off is never shown as finished.
2. After a lost connection the reply goes on, and no text is missing or repeated.
3. Jobs survive a sudden end of Lumi, and nothing is imported twice.
4. A job that keeps failing waits longer each time, and then rests on the dead list with a reason.
5. After a weekend off, each missed reminder follows its rule, and the screen says what happened.
6. The briefing comes at 07:30 local time after a trip and after a clock change, once a day.
7. A file with a false name is refused with a reason, and an upload goes on after an interruption.
8. The API answers quickly while an import runs, and the page takes typing while three things run.
9. All earlier checks still pass, and the new screens reach the same scores as the others.
