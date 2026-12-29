# M4 design note

What we built, why, and where it differs from the brief. The plan is in [plan.md](plan.md) and every
open point is in the [gap log](../gap-log.md), from row 180.

## How it fits together

```text
Browser                                  This computer only (server)
Chat       <- reply, line by line -      chat         writes each reply in a task of its own
Reminders  - files in pieces ->          uploads      checks the content, then makes a job
Jobs       <- live feed -                jobs         the queue: order, tries, places, dead list
                                           schedules  the next time of each reminder
                                           workers    ring, write the briefing, import
```

## Main decisions

| Decision | Reason | What we gave up |
|---|---|---|
| A reply is written by its own task, and a request only reads along | A lost connection loses no text, and the reader can go on from any place | The backend notices a closed window only after 10 seconds |
| A new reply is saved as incomplete, and becomes complete at its very end | After a crash, half a reply cannot look finished | None so far |
| The queue is in the database, together with everything else | Jobs survive a crash, and no other program has to be installed | One computer only, which is all Lumi needs |
| A try is counted before the job starts | A job that crashes Lumi gives up after five times | A power cut also costs one try |
| A job can run twice, but what it saves has a fixed id | "Exactly once" is not possible after a crash. This has the same result | Each kind of job must follow this rule |
| Only long jobs need a place | Reminders ring on time during a large import | Quick jobs must stay quick |
| A step in priority is worth 10 minutes of waiting | Every job gets its turn | Strict priority |
| One live feed carries all news, and only the latest state | The page stays quick, and one connection is enough | Not every single step is shown |
| The calendar is worked out again only after something was saved | SQLite counts the changes itself, so nothing can be forgotten | Any change makes the saved results useless |
| Lines of JSON instead of server-sent events or a socket | The session goes in a header as for every other request, never in the address | A few lines of our own to read them |
| The queue, the retries and the readers of documents are our own code | No new library is needed | PDF files have to wait for M6 |

## What we measured

On the laptop used for building, with 2 imports allowed at the same time:

| What | Result |
|---|---|
| Answers of the API while 1,500 notes and 9,000 events were imported | Usually 32 ms, at most 110 ms |
| A reminder during this import | 1 second late |
| The import after Lumi was ended suddenly in the middle | Went on by itself, and each entry was there exactly once |
| Typing while a reply, an import and a reminder were busy | At most 112 ms for one key, and the page was never blocked for 50 ms |
| Opening a full calendar | 551 ms the first time, about 200 ms after that |
| Stopping Lumi with open connections | 0.2 seconds |

**Is a separate process worth it?** Python runs only one piece of code at a time in one process, so heavy
reading slows down all other answers. `python -m tests.measure_import` compares both ways with a large
calendar file:

| Where it is read | Usual pause of other work | Longest pause | Total time |
|---|---|---|---|
| In a thread | 31 ms | about 85 ms | 1.4 s |
| In a separate process | 16 ms | 54 ms | 1.6 s |

The process keeps Lumi quicker, but starting it takes half a second. So it is used only for documents from
500 KB.

An import saves each note safely before it goes on, about 25 in a second. 4,000 notes therefore take
around three minutes, in the background.

## Where we differ from the design

- Chat has a list of the earlier chats beside the messages.
- Without a language model, a chat only searches the notes and tasks, and says so.
- The design starts at 1024 px. All screens also work on tablets and phones, from 320 px.
- The jobs table has a tab for all jobs, and one for finished ones.
- Reminders can also use the messages of the computer itself, if the user allows it.

## Known limits

- Lumi reminds only while it is running.
- PDF files are refused for now.
- A cancelled import keeps what it has added.
- Going back to the previous release loses the reminders and jobs. The command says so first and makes a
  backup.

## Demonstration

Set up and start Lumi as the README describes, and load the sample data. Then:

1. **A reply:** in **Chat**, send `budget`. Choose **Stop** while it is written, then **Continue**.
2. **A lost connection:** send another message, and in the developer tools of the browser choose "Offline"
   for two seconds. The reply goes on after the last word.
3. **A closed window:** send a message and close the tab at once. After 15 seconds, open the chat again.
   The reply is marked as incomplete.
4. **A reminder:** in **Reminders**, press `N` and make one for the next minute. Go to another screen. It
   appears there, and stays until you choose **Got it**.
5. **A missed one:** make a reminder for in two minutes, stop Lumi, wait three minutes and start it again. The
   reminder rings late and says why.
6. **An import:** put many text files into a `.zip` and drop it on the **Reminders** screen. Work in another
   screen meanwhile. **Jobs** shows how long it still takes.
7. **A crash:** end Lumi in the Task Manager during the import and start it again. The import goes on, and
   nothing is there twice.
8. **A false name:** rename a program to `notes.docx` and add it. It is refused with the reason.
9. **The briefing:** set its time to the next minute. It lists your day.
10. **Pause:** in **Jobs**, choose **Pause new jobs** and add a file. The job waits and says why.
