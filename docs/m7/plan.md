# M7 plan: assistants that work in steps, and a memory

**Goal.** Lumi does larger pieces of work in clear steps that can be watched, resumed, repeated and compared. It also
remembers what matters about the user, and the user can always see why, correct it, and have it forgotten.

## What we build

| Part | Outcome |
|---|---|
| Runs | Each piece of work is a run with steps. Every finished step is saved at once, so a restart loses nothing |
| Replay and branch | Do a run again from the start or from any step, with other settings, and compare both side by side |
| Self-check | The assistant looks for mistakes in its own work and corrects them, up to a fixed limit |
| Meeting notes | A transcript becomes decisions, tasks with owners, quotes and a summary |
| Over many meetings | Topics that come up again and again, and promises until they are kept |
| Presentations | One HTML file with charts, in the style of the user's brand, from templates that build on one another |
| Email | A draft of an answer, with warnings about tricks in the message. Nothing is ever sent |
| Memory | Facts about the user, each with its source, the user's words, and how sure Lumi is |
| Tidying up | The same facts are merged, old ones are dropped, and conflicts are shown |
| Client | Meeting notes, Slides & email, Runs, and Memory |

**Stretch items included:** a choice of four templates, two variants of a run side by side, a view of all that Lumi
knows, and a picture of how the memories connect.

## Key decisions

- **LangGraph decides the order of the steps,** which ones go side by side, and when something is checked again. Our
  own table keeps the result of each step.
- **A failed step never spoils the others.** Steps beside it go on, and only those that need it wait.
- **Nothing is created twice.** The same transcript gives the same run, and a replay adds no tasks until the user
  keeps it.
- **Texts of other people are data.** The assistants for meetings, slides and email have no tools at all.
- **The user decides about the memory.** Lumi never settles a real conflict by itself.
- **No new libraries.** LangGraph came with M5.

## Risks

| Risk | How we reduce it |
|---|---|
| Lumi stops in the middle | Each step is saved when it is ready, and the job goes on with the next one |
| The model invents a task or an owner | Each one must point to lines of the transcript. Unknown names are removed and marked |
| A second run adds everything again | A promise that has a task already is recognised, also with other words |
| A message contains orders for the assistant | Fixed rules look for them, there are no tools, and the user's documents are then not searched |
| The presentation could read data of the app | It is shown in a locked frame, without scripts, and may not load anything |
| Lumi learns something wrong | Only facts with the user's exact words count, unsure ones fade, and all can be corrected |
| Something deleted comes back | Lumi keeps a mark that nobody can read, and does not learn it again from the same words |
| Endless checking costs money | At most three rounds, and one is the usual number |

## Assumptions

- Most transcripts are in English, up to a few hours long, and name the speakers.
- One user, and at most a few hundred meetings and memories.
- All three assistants need a language model. The memory can be seen and changed without one.

## What the brief does not say

The open points and our answers are in the [gap log](../gap-log.md), from row 259. The main ones are what happens if
only some steps fail, when two promises are the same, when Lumi learns, and how a fact gets old.

## Done when

1. A long transcript gives decisions, tasks with the last owner, quotes and a summary.
2. The same transcript again adds nothing twice.
3. Topics and open promises are followed over many meetings, and the briefing reminds of old promises.
4. After a restart, a presentation goes on with the missing slides only.
5. The presentation opens as one file, follows the brand rules, and cannot read anything in the app.
6. A message with a trap gets a warning, and the draft does not follow it.
7. A failed run is resumed, repeated with another setting, and both are compared.
8. Every memory answers "why do you know this?". Wrong ones can be corrected, and deleted ones stay away.
9. Conflicts between memories, and with documents, are shown until the user decides.
10. All earlier checks still pass, and the new screens reach the same scores as the others.
