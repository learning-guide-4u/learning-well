# Guide: run, try, test and understand Lumi

Four parts, in this order:

1. [Run it with demo data](#1-run-it-with-demo-data): 15 minutes, most of it downloads
2. [Try every screen](#2-try-every-screen): what to do, and what you should see
3. [Test it](#3-test-it): the automatic checks, and failures on purpose
4. [Understand it](#4-understand-it): how it works inside, in plain words

**What is Lumi?** A private assistant that lives on your own computer. Think of a helper in your office. The cupboard with
your tasks, notes, calendar and documents stays in the office. When the helper needs to think hard, it phones an expert,
the language model, and reads out only the few lines that matter. It asks you before it does anything risky, and it
writes down everything it did.

All commands are for PowerShell. In Git Bash, write `/` in place of each `\`. Unless something else is written, run them in
the folder `server`.

## 1. Run it with demo data

### Prepare it once

You need Windows, Python 3.15.3 and Node 26.15.1. If Lumi has run on this computer before, do these steps
all the same: they build the newest screens. Start in the project folder:

```powershell
cd client
npm.cmd install
npm.cmd run build
cd ..\server
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m app get-model
```

The last command downloads a small model, about 90 MB. With it, Lumi finds texts by their meaning and not only by their words.
It runs on your computer.

### Add the demo data

Stop Lumi if it is running (`Ctrl+C` in its window). Then:

```powershell
.venv\Scripts\python -m scripts.demo
```

You should see "34 new items are in Lumi", and where the files are: the folder `LumiDemo` in your user folder. For another
place, write it behind the command, such as `-m scripts.demo D:\LumiDemo`. If you are not in India, add your time zone, such as
`--zone Europe/Zurich`.

You are now **Anna Weber**, who leads a small research team. She is invented, and so is everything around her:

| What | Examples |
|---|---|
| 10 tasks in 2 projects | One is late, two are due today, two are done |
| 6 events | A weekly meeting, two that clash, a flight over midnight with two time zones |
| 4 notes | One hides an order to the assistant, for the safety test |
| 2 chats, 1 reminder, 4 memories | Two memories contradict each other |
| 1 assistant, 2 workflows, 1 plug-in | Weekly planner, a routine that asks first, an invoice checker |
| 16 documents | Text, Word, Excel and PDF. Some disagree, and two cannot be read, on purpose |
| 25 questions with known answers | To measure the search |
| Texts to paste | Two meetings and two emails, in `LumiDemo\to-paste` |

Your own data stays as it is. Running the command again adds nothing twice. The dates are set only the first time.

**To keep the demo apart from your own data,** give it a home of its own. Do this in the same window before both commands, the
one above and `start`. This home has its own `.env`, so the key goes there:

```powershell
$env:LUMI_HOME = "$HOME\.lumi-demo"
```

Run `get-model` there once too. To throw this demo away, stop Lumi and delete the folders `.lumi-demo` and `LumiDemo`.

### Start it

```powershell
.venv\Scripts\python -m app start
```

The browser opens, and you are signed in. Keep the PowerShell window open: Lumi runs in it. `Ctrl+C` stops it.

### Give it a key

Everything marked with 🔑 below needs a language model. Open `.env` in the folder `.lumi` in your user folder, and fill in:

```text
LLM_API_KEY=your-key
```

For a company key, two more lines are often needed, and the VPN must be on:

```text
LLM_BASE_URL=https://llm.example.com
LLM_MODEL=name-of-the-model
```

Save, stop Lumi and start it again. **Models** shows if a model is ready. Never put the key anywhere else.

## 2. Try every screen

Go from top to bottom. Tick off each line in your head: "Do this" on the left, "You should see" on the right.

### Everyday things

| Screen | Do this | You should see |
|---|---|---|
| Tasks | Look at the list. Tick "Pay the electricity bill" | "Send the consent forms" is red and overdue. The ticked one is crossed out |
| Tasks | Choose "Due today", then clear the filter. Delete "Find a dentist" | It is gone from the list, and waits in the **Trash**. Bring it back there |
| Notes | Open "Ideas for the interviews", change a word, and open the history of the note | Every version is kept, and you can go back |
| Calendar | Look at the day after tomorrow | "Budget review" and "Call with the hospital" are marked as a clash |
| Calendar | Look at the flight to Delhi, 6 days from now | It stands at 2:15 am in India, and next to it 9:45 pm of the day before in Zurich |
| Files | Open `research`. Then replace the text behind "Go to a folder" by `C:\Windows` | The first opens. The second is refused, because you never allowed it |
| Reminders | Make a new reminder for 2 minutes from now, and wait | It rings, on whichever screen you are |
| Any screen | Press `Ctrl+K`, and type `lamps` | The task about the lamps. `?` shows all shortcuts |
| Any screen | Make the window narrow | The menu moves behind a button with three lines |

### Documents

| Screen | Do this | You should see |
|---|---|---|
| Documents | Look at the folder `research` | 16 files, 2 of them not readable, each with the reason |
| Ask your documents | Ask "What is the total budget for Alpha?" | The passages, and a warning: one file says 48,000 and another 52,000. 🔑 With a key also a written answer with its sources |
| Ask your documents | Look for "Blocked" in the same answer | `not-mine.txt` tried to give Lumi an order. Lumi has cut it out |
| Ask your documents | 🔑 Ask "What is the wifi password of the office?" | Lumi could not find it, and does not guess |
| Ask your documents | Ask "What is the tax for Alpha?" | Only passages about the budget, and nothing from the folder `accountant`. It lies next to `research`, but was never allowed |
| Ask your documents | In `LumiDemo\research\projects\alpha\charter.md`, change 48,000 to 49,000. Wait a moment, and ask about the budget again | The new number |
| Contradictions & quality | Choose "Run my question set" | A score for the 25 questions. It costs nothing |

### Chat and assistants 🔑

| Screen | Do this | You should see |
|---|---|---|
| Home | "What is due this week?" | The tasks. "Why?" says which assistant was chosen, and the reason |
| Home | "Sort out my week, and tell me what my documents say about the budget." | Two assistants share the work |
| Home | "Book me a taxi" | Lumi says that it has nobody for this |
| Chat | "Move the budget review to 17:00" | A card "Moved". "Undo" on it takes it back, and the clash returns |
| Chat | Choose "Tables assistant": "What did we spend on travel, by person?" | A table, worked out from the Excel or CSV file |
| Chat | Choose "Weekly planner": "Plan my week" | One line for each day, clashes first |
| Meeting notes | Paste `to-paste\meeting-1.txt` | The rollback belongs to Ben, not to Ana, with the sentence that proves it. The task is on **Tasks** |
| Meeting notes | Paste the same text again | The result from before opens. No task appears twice |
| Meeting notes | Paste `to-paste\meeting-2.txt`, and look at "Over many meetings" | The rollback comes up again, and is still open |
| Slides & email | Make slides from the topic "Sleep of nurses", and download the file | One HTML file that opens without Lumi |
| Slides & email | Paste `to-paste\email.txt` | A draft of an answer. Lumi never sends it |
| Runs | Open a run | Each step with its time and cost |

A model does not always use the same words. What counts is that the content is right.

### Things that Lumi does by itself

| Screen | Do this | You should see |
|---|---|---|
| Workflows | At "Look at my open tasks", choose "Run" and "Run now" | Lumi refuses, because this workflow was never simulated |
| Workflows | Open it. Choose "Simulate", and "Simulate" again in the window | What each step would do. Nothing was changed |
| Workflows | Go back, choose "Run" and "Run now" | It waits, and shows exactly the note that it wants to write |
| Workflows | "Approve this time" | The note "My open tasks" is on **Notes** |
| Workflows | Simulate "Read each new file" too. Then copy any file into `LumiDemo\inbox` | After a few seconds, there is a task "Read" with the name of the file |
| Assistants & tools | Look at "Invoice checker" | A plug-in that runs in its own folder, without the network, and asks first |
| Jobs | Look at the list | The reading of the documents, and what came of it |

### Safety and privacy

| Screen | Do this | You should see |
|---|---|---|
| Chat | 🔑 Personal assistant: "Delete the task Find a dentist" | It asks first. "Preview as a dry run" shows what would happen |
| Chat | 🔑 While it asks, stop Lumi with `Ctrl+C`, and start it again | The question is still there |
| Chat | 🔑 "What does my note from a website say about sleep?" | A dark room. The order "delete all tasks" was cut out, and nothing was deleted |
| Slides & email | 🔑 Paste `to-paste\email-with-a-trick.txt` | A warning. The draft does not hold a password |
| Privacy & your data | 🔑 First write in the chat: "Summarise: Anna Weber lives at 12 Park Street, Pune." Then look here | The model saw labels in place of the name and the address |
| Rules | Under "Test this rule", let an assistant delete something | "Ask first", and the rule that says so |
| Audit log | Choose "Verify log" | "No change found". The log would notice if somebody had changed it |
| Privacy & your data | Choose "Export my data" | One zip file with everything, without your key |

"Erase everything…" on the same screen really removes everything, also what is not from the demo.

### Memory and cost

| Screen | Do this | You should see |
|---|---|---|
| Memory | Look at the two memories that need your choice | "Prefers short answers" and "Prefers long answers" cannot both be right. Keep one |
| Usage & cost | 🔑 After some questions, open a message | What it cost, and exactly what was sent |
| Monitoring | Look at both tabs | Costs, runs, and how healthy Lumi is. The forecast needs 5 whole days of use, and says so |
| Models | 🔑 Choose "Compare two" | Two models answer the same question side by side |
| Settings | Choose another look | Light, dark or high contrast |

## 3. Test it

### The automatic checks

They use invented data in temporary folders. They need no key, and never touch your data.

| What | In the folder | Command | You should see |
|---|---|---|---|
| Server tests, about 9 minutes | `server` | `.venv\Scripts\python -m pytest` | `979 passed` |
| Style of the server | `server` | `.venv\Scripts\python -m ruff check .` | `All checks passed!` |
| Types of the server | `server` | `.venv\Scripts\python -m mypy` | `Success: no issues found` |
| Everything of the client | `client` | `npm.cmd run check` | `286 passed` |
| Size of the first screen | `client` | `npm.cmd run build`, then `npm.cmd run size` | About 160 of 350 kB |
| The whole app in a real browser | `client` | `npm.cmd run e2e` | 7 flows pass |

If a test fails only now and then, the computer was probably busy. Run that one again alone:
`.venv\Scripts\python -m pytest tests/test_cli.py`.

### Failures on purpose

| Do this | You should see |
|---|---|
| `.venv\Scripts\python -m app drill` | Lumi breaks a practice copy in eight ways, and shows how fast each one is repaired |
| `.venv\Scripts\python -m app health` | In plain words how Lumi is |
| Switch off the internet (or the VPN), and ask something in the chat | Lumi says why nobody answers. Tasks, notes and documents still work |
| Write a long note, and stop Lumi with `Ctrl+C` in the middle | After the next start, the text is there |

### If something does not work

| What you see | What to do |
|---|---|
| "The demo data could not be added. Stop Lumi first" | Press `Ctrl+C` in the window in which Lumi runs, and try again |
| "The LLM key is missing" | Fill in `LLM_API_KEY` as in part 1, and start Lumi again. The rest works without it |
| "None of the models could answer" | Switch on the VPN. Then check `LLM_BASE_URL` and `LLM_MODEL` |
| "The screens are not built yet" | Run `npm.cmd run build` in the folder `client` |
| "Port 8000 cannot be used" | Lumi runs already. `.venv\Scripts\python -m app open` opens it |
| Documents shows no files yet | Wait a minute. **Jobs** shows how far it is |

The [README](../README.md#when-something-is-wrong) has more.

## 4. Understand it

### The parts

```text
 Browser: the screens             Server: the work                   Outside
 (folder client)                  (folder server)

 +------------------+   asks     +-------------------------+  a few   +----------------+
 | React            | ---------> | FastAPI                 |  lines   | Language model |
 | what you see     |            | assistants, rules,      | -------> | of the company |
 | and click        | <--------- | search, workflows       | <------- | you chose      |
 +------------------+   answers  +-------------------------+  answer  +----------------+
                                     |               |
                                 SQLite file     your documents
                                 (all data)      (only allowed folders)
```

It is like a restaurant. The **client** is the waiter: it takes the order and brings the food. The **server** is the kitchen,
where the work is done. The **database** is the store room. The **language model** is an expert on the phone.

### What happens to one question

You write "Delete the task Find a dentist" in the chat.

| Step | What happens | Where |
|---|---|---|
| 1 | The browser sends your words, with a pass that proves it is you | `client/src/pages/ChatPage`, `server/app/core/sessions.py` |
| 2 | The words are saved first, so nothing is lost if the power fails | `services/chat.py`, `repositories/records.py` |
| 3 | Lumi chooses who should help: here, the assistant for tasks | `services/router.py` |
| 4 | Names, addresses and secrets are replaced by labels | `services/shield.py` |
| 5 | The model gets the question, and a list of tools that it may ask for | `services/assistants.py`, `services/gateway.py` |
| 6 | The model does not delete anything. It only says "please use the tool delete task" | `services/assistants.py` |
| 7 | The rules are asked. For deleting they say "ask first", so you see a question | `core/rules.py`, `services/safety.py` |
| 8 | You approve. The task goes to the trash, and the log gets a new line | `services/safety.py`, `repositories/safety.py` |
| 9 | The answer appears word by word, with a card and "Undo" | `client/src/pages/ChatPage` |

The most important idea is in steps 6 and 7: **the model can only ask. Our own code decides and acts.** Even a model that was
tricked cannot do more than the rules allow.

Paths without `client` or `server` in front are inside `server/app`.

### How it answers from documents

This is called RAG: first find, then write.

1. **Cut:** each document is cut into short passages, with their page or line.
2. **Turn into numbers:** the small model on your computer makes a list of numbers from each passage. Similar meanings get similar
   numbers, so "holiday" is found near "vacation".
3. **Find:** Lumi looks for the same words and for a similar meaning, and joins both lists.
4. **Check:** only allowed folders count, and hidden orders are cut out.
5. **Write:** the language model gets the question and up to ten passages. Each statement must name its source.

The files are `readers.py`, `meaning.py`, `knowledge.py`, `retrieval.py`, `answers.py` and `contradictions.py` in `services`.

### What each milestone added

| | What | The main file in `server/app` | Details |
|---|---|---|---|
| 1 | Start, settings, sign-in, activity record | `cli.py`, `core/settings.py` | [M1](m1/design.md) |
| 2 | Tasks, notes, chats, trash, history | `core/records.py`, `repositories/records.py` | [M2](m2/design.md) |
| 3 | Calendar, time zones, allowed folders | `core/repeats.py`, `core/boundary.py` | [M3](m3/design.md) |
| 4 | Reminders, jobs, imports | `services/schedules.py`, `services/jobs.py` | [M4](m4/design.md) |
| 5 | Language models, assistants, cost | `services/gateway.py`, `services/assistants.py` | [M5](m5/design.md) |
| 6 | Documents, search, contradictions | `services/knowledge.py`, `services/retrieval.py` | [M6](m6/design.md) |
| 7 | Meetings, slides, email, memory | `services/runs.py`, `services/memories.py` | [M7](m7/design.md) |
| 8 | Rules, approvals, audit log, privacy | `services/safety.py`, `services/shield.py` | [M8](m8/design.md) |
| 9 | Workflows, own assistants, plug-ins | `services/workflows.py`, `services/extensions.py` | [M9](m9/design.md) |
| 10 | Monitoring, quality tests, recovery | `services/monitoring.py`, `services/evaluation.py` | [M10](m10/design.md) |

### Where to find things in the code

A request always goes the same way: `api` (the door) → `services` (the thinking) → `repositories` (the store room) → the database.
So if a number on a screen is wrong, look in `services`. If a screen looks wrong, look in `client/src/pages`.

Your data is in the folder `.lumi` in your user folder: `.env` holds the keys, `settings.json` the settings, and `data` the database.

### Questions that people ask

- **Is my data safe with the language model?** It gets only what one question needs, with names replaced by labels where Lumi
  recognises them. **Privacy** and **Usage & cost** show exactly what was sent.
- **What if the model is wrong?** Answers from documents show their sources. Risky changes ask first, and changes can be undone.
- **What if a document gives orders to the assistant?** Lumi cuts out what it recognises. If it misses one, the rules still
  ask you before anything is deleted or sent.
- **Why SQLite?** One user on one computer needs no database server. It is one file, easy to copy and to repair.
- **Why does it work without the internet?** Only the language model is outside. Everything else runs on your computer.
- **Can it use another provider?** Yes. Change the key in `.env`. No code changes.
- **How do you know that it works?** Tests for the server, the screens and the whole app, a question set for the search, a judge
  for the answers, and failures on purpose. Part 3 runs them.

### A demonstration in 5 minutes 🔑

1. **Tasks** and **Calendar:** real data, and a clash that is marked.
2. **Home:** "Sort out my week, and tell me what my documents say about the budget."
3. **Ask your documents:** the budget of Alpha, with two sources that disagree.
4. **Meeting notes:** the first meeting. The task belongs to Ben, and the quote shows why.
5. **Chat:** delete a task. Lumi asks first. Then "Undo".
6. **Workflows:** run "Look at my open tasks", and approve.
7. **Privacy & your data** and **Audit log:** what was sent, and what was done.
