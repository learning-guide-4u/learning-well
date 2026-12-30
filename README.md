# Lumi

A private desktop assistant that runs on your own machine.

- `server/`: Python and FastAPI backend
- `client/`: React and TypeScript frontend
- `docs/`: project documentation

## Requirements

Python 3.15.3, Node 26.15.1, npm 11.21.3 and Git.

## Set up

Run these in PowerShell from the project folder.

```powershell
cd server
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
cd ..\client
npm.cmd install
cd ..
```

Then prepare Lumi. This creates your API token and data folder.

```powershell
cd server
.venv\Scripts\python -m app setup
```

To keep your data somewhere else, add `--data-folder D:\LumiData`.

## Run

Use two terminals.

```powershell
cd server
.venv\Scripts\python -m app run
```

```powershell
cd client
npm.cmd start
```

`npm.cmd start` builds the client and runs the finished, fast version. While you change its code, use
`npm.cmd run dev` instead. It shows each change at once, but loads much more slowly.

Then open Lumi from a third terminal. The browser opens already signed in.

```powershell
cd server
.venv\Scripts\python -m app open
```

- App: http://127.0.0.1:5173. To sign in without the command, enter the address `127.0.0.1:8000` and
  your access token, which is `LUMI_API_TOKEN` in `.env`. Copy only the part after `=`.
- API documentation: http://127.0.0.1:8000/docs

### Sample data

To try Lumi with the sample data, give the command the folder that contains `notes`, `tasks`,
`calendar` and `conversations`:

```powershell
.venv\Scripts\python -m app load-samples D:\seed-data
```

It lists what it added and what it could not store. Running it again adds nothing twice. To keep the
sample data apart from your own, set `LUMI_HOME` to another folder first and run `setup` there.

### Folders and files

Lumi cannot see any file on your computer until you allow a folder. On the **Files** screen, choose
**Add folder** and paste its path: in File Explorer, right-click the folder and choose "Copy as path".

- **Read only** is the start. With **Read and write**, Lumi can also change text files and add new ones.
- Everything inside the folder is allowed too. A link that leads out of it is shown as blocked.
- Text files up to 1 MB open in Lumi. It never deletes or renames your files.
- Taking a folder off the list closes it at once. Its files stay as they are.
- A whole drive, your whole user folder and Lumi's own folders cannot be allowed.

### Chat

Ask something on the **Chat** screen. The reply appears as it is written, and you can stop it and go on
later. Without the key of a [language model](#language-models-and-keys), Lumi only searches your own notes and
tasks.

Choose who answers above the message box:

| Assistant | What it does |
|---|---|
| Personal | Everything about your day: calendar, tasks and notes |
| General | Questions, ideas and texts. It can read your data, but not change it |
| Calendar | Finds, adds, moves and cancels events |
| Tasks | Finds, adds, changes and finishes tasks |
| Documents | Answers from your indexed files, with the sources |
| Research | Larger questions that need several files |
| Tables | Adds up, counts and compares your Excel and CSV files |

- For each change, a card shows what was done, with a link to it. Open it to change it again. What was deleted
  is in the trash.
- Write "Remember: ..." for a wish that should count in every chat.
- The cost is below each answer. Open it to see every model that was asked.
- Old chats can be read without the internet.

If the connection breaks off, Lumi reconnects and goes on after the last word. If you close the window,
the reply ends after 10 seconds and is marked as incomplete.

### Language models and keys

Put your key behind `LLM_API_KEY=` in the `.env` file in Lumi's folder. The key can be from Claude, ChatGPT,
Gemini or another provider: Lumi sees by its form whose it is. To change the provider, replace the key. Lumi
notices it without a restart.

```text
LLM_API_KEY=your-key
```

This works for Anthropic (Claude), OpenAI (the models of ChatGPT), Google Gemini, Groq, xAI (Grok), OpenRouter
and Together AI. For the last two, also add a model on the **Models** screen.

The keys of Mistral and DeepSeek look like those of other companies. Lumi never sends a key to a company that may
be the wrong one, so it asks for a second line, `LLM_PROVIDER=mistral` or `LLM_PROVIDER=deepseek`.

**A key with a base URL,** for example from your company: add the address and the model, exactly as they were given to you.
Lumi then sends the key only to this address.

```text
LLM_API_KEY=your-key
LLM_BASE_URL=https://llm.example.com/v1
LLM_MODEL=@anthropic/claude-opus-5-6
```

The address must be "OpenAI compatible". Several models can be separated with commas: the first is the default, and the
others stand in for it. If Lumi does not know the price of a model, it counts 0 until you enter it on the **Models**
screen.

**Other possibilities:**

| What you want | Lines in `.env` |
|---|---|
| Several keys at once, so that one provider stands in for another | One more line for each, with its own name: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY`, `MISTRAL_API_KEY`, `XAI_API_KEY`, `DEEPSEEK_API_KEY`, `GROQ_API_KEY`, `TOGETHER_API_KEY` or `OPENROUTER_API_KEY` |
| Ollama, on this computer | `OLLAMA_URL=http://127.0.0.1:11434/v1`. It needs no key |
| A provider with a base URL beside the key in `LLM_API_KEY` | `CUSTOM_LLM_URL`, `CUSTOM_LLM_API_KEY`, and `CUSTOM_LLM_NAME` for its name in Lumi |

An API key is not the same as a subscription to ChatGPT or Claude. You create it on the website of the provider,
and pay there for what you use.

- **Models** shows the providers, models and prices. Choose the default and the order of the others there, and
  add models that are not in the list. Lumi tries each new one first.
- **If a model fails,** Lumi tries again and then asks the next one. If all fail, it lists what it tried.
- **Usage & cost** shows what each answer cost, and exactly what was sent. The invoice of the provider is what
  counts, because prices can change.

### Documents

Lumi can read the documents in your folders and answer questions about them. Each answer shows its sources.

1. Download the small model that finds texts by their meaning, about 90 MB. This is needed only once. Without it,
   Lumi finds texts only by their words.

   ```powershell
   cd server
   .venv\Scripts\python -m app get-model
   ```

2. Allow the folder on the **Files** screen.
3. On the **Documents** screen, choose **Add folder to index**. Lumi reads text, Markdown, CSV, Excel, Word and PDF
   files. You can go on working meanwhile.
4. Ask on the **Ask your documents** screen, or in the chat with the assistant **Documents**, **Research** or
   **Tables**.

- **What leaves the computer:** nothing while indexing and searching. To write an answer, your language model gets
  your question and up to ten short passages.
- **Changes:** Lumi notices changed, moved and deleted files by itself. If it was interrupted, it goes on where it
  stopped.
- **Not found:** if your documents do not hold the answer, Lumi says so and does not guess.
- **Contradictions & quality** shows documents that disagree, and lets you measure the search with your own
  questions. It costs nothing.
- **Repair index** finds damage and reads only the damaged files again. Your files are never changed.

### Meeting notes, slides and email

These assistants work in several steps and need a [language model](#language-models-and-keys).

- **Meeting notes:** paste a transcript, or choose a text or subtitle file from Teams, Zoom or Meet. Lumi finds decisions,
  quotes and who does what, and adds the tasks. The same transcript is never worked on twice. After several meetings,
  Lumi shows which topics come up again and again, and which promises are still open. The daily briefing reminds of
  old ones without a date.
- **Slides:** give a topic or a text. The result is one HTML file that opens in any browser. "Back", "Next" and `Page Down`
  move through it, and printing makes a PDF. The name, colours and words of your company are in the settings that begin
  with `brand_`.
- **Email:** paste a message, and Lumi writes a draft and warns about tricks in it. It never sends anything.

**Runs** shows each step, how long it took and what it cost. If a step fails or Lumi stops, choose "Resume", and only what
is missing is done. You can also do a run again, or branch off at a step with another wish or model, and compare both.
A replay adds tasks only when you choose "Keep this one".

### Memory

Lumi remembers lasting facts about you, so that you do not have to repeat them. The **Memory** screen shows each one with
the reason, your own words, and how sure Lumi is.

- **Learning:** when a chat has been quiet for five minutes, Lumi looks for facts in what you wrote. You can switch
  this off on the **Memory** screen for all chats, or above the message box for one.
- **Your word counts:** correct a fact, or tell Lumi a new one. In a chat, write "Remember: ...".
- **Tidying up:** once a day, and when you press "Clean up", Lumi merges facts that say the same and drops old ones that
  it was not sure of. If two facts, or a fact and a document, do not fit together, you decide.
- **Forgetting:** a deleted memory is gone for good. Lumi does not learn it again from the same words.

### One box, your own assistants and tools

On the **Home** screen you can write anything. Lumi finds out which assistant should help, and says why. In the chat, the
choice "Lumi chooses" does the same.

- **Wrong choice?** Open "Why?" above the answer, and send the message to the right assistant. Lumi remembers that. On
  **Assistants & tools** you see what it has learned, and can remove it.
- **Your own assistant:** give it a name, a purpose, instructions, and what it may see and change. Your rules count on
  top of that.
- **A plug-in** is a small Python program in a folder that Lumi may use. It reads only its own folder, writes only in
  the folder `data` in it, and has no network. Two files are enough. `plugin.json`:

  ```json
  {
    "name": "invoice",
    "title": "Invoice checker",
    "description": "Checks the sum of an invoice",
    "script": "main.py",
    "tools": [
      {
        "name": "check",
        "description": "Adds up the lines of an invoice",
        "reads_only": true,
        "input": {
          "type": "object",
          "properties": { "lines": { "type": "string", "description": "One amount in each line" } },
          "required": ["lines"]
        }
      }
    ]
  }
  ```

  And `main.py`, with one function for each tool:

  ```python
  def check(lines):
      return f"The sum is {sum(float(line) for line in lines.split()):.2f}"
  ```

- **Outside tools** speak MCP, a common language for tools. Enter the command that starts the program. It is not kept inside a
  folder, so connect only one that you trust.
- **At first, each use of a tool asks you.** You can change that for each one. If a plug-in or the tools of a program
  change, Lumi switches them off until you have looked.
- **Lumi for other programs:** a program that speaks MCP can read your tasks, calendar and notes. Lumi must be running.
  Give the program this command, with the full path of your `server` folder as the place where it starts:

  ```powershell
  .venv\Scripts\python -m app mcp
  ```

  It appears in the rules as "Other programs (MCP)", so you can block it there.

### Workflows

A workflow is a routine that Lumi does step by step, by hand or by itself.

1. On the **Workflows** screen, say what Lumi should do, such as "Every Friday at 16:00, summarise my week and ask me before
   drafting an email about it". Or start with an empty one.
2. Look at the steps in the builder. Add, move or change them with the mouse or the keyboard. Lumi names each problem
   and the step.
3. **Simulate** it. You see what each step would do, and nothing is changed. After that, it can run.
4. **Save version.** Under "Versions and history", compare two versions, bring one back, and see every run.

- **What starts it:** a time, a changed file, a new file in a folder, a calendar event, or another workflow that ended.
- **Approval:** the workflow asks you and shows the next step exactly. It waits, also over a restart. No answer is
  never a yes.
- **If a step fails,** Lumi tries again if that can help. Then it takes back what the earlier steps did, and names what
  cannot be taken back. "Undo what it did" does the same later.
- **Sharing:** download a workflow as a file. Lumi leaves out your folders. If you import one, read its steps first.
  It arrives switched off, and you must simulate it.

### Rules, approvals and dry run

You decide what the assistants may do. At first, they may read and write, and ask before they delete something or spend
more than 2 US dollars in a day.

- **Approvals** shows what waits for you. "Preview as a dry run" shows what would change. The question stays there after a
  restart, and no answer within 24 hours means no.
- **Undo** takes back what an assistant did. It is on the card in the chat and on the **Approvals** screen.
- **Dry run:** switch it on there, and the assistants only show what they would do. Then run it for real, or discard it.
- **Rules** says who may do what, where, and for how much money. For example, let the Documents assistant read "only
  here", in the folder of your accountant. You can test a rule before you save it.
- **Orders in a text:** if a document, note or message tells the assistant what to do, Lumi cuts that out and shows it to you.
  After that, it asks before every change in this chat.
- **Audit log** lists what the assistants did and why it was allowed. "Verify log" finds out if anybody has changed it. A
  reviewer can check an exported log without your data:

  ```powershell
  .venv\Scripts\python -m app verify-log D:\audit-log.json
  ```

### Privacy, export and erasing

- **Private details:** before a model reads your text, Lumi replaces names, addresses, numbers, passwords and health words by
  labels such as `[PERSON_1]`. In the answer, you see the real words again. The **Privacy** screen shows what was sent.
  Lumi does not recognise every name, so look there now and then.
- **Alerts** tell you about unusual costs, and about far more files than usual.
- **Export my data** saves everything as one zip file that you can read without Lumi. It is not locked, so keep it in a safe
  place. To go on with it in another Lumi, stop that one and run:

  ```powershell
  .venv\Scripts\python -m app restore D:\lumi-export.zip
  ```

  It explains what would be replaced. Add `--confirm` to do it. What was there before goes into a backup.
- **Erase everything** removes all items, chats, memories, indexes, backups and logs, and then searches for anything left.
  Your own documents and your key stay. It cannot be undone.

### Reminders, imports and jobs

- **Reminders** ring once or again and again. For each one, you choose what happens if Lumi was off at that
  time: it rings late, several missed ones become one, or it is dropped.
- **The daily briefing** comes at your local time, wherever you are. It lists your calendar, what is due
  and what is late.
- **Imports:** on the **Reminders** screen, add or drop files. Text, Markdown, CSV, Word and PDF files
  become notes, and `.ics` files become events. A `.zip` can hold up to 10,000 of them. One upload can have up to
  500 MB. If it was interrupted, add the same file again, and only the rest is sent.
- **Jobs** shows what runs in the background, and why something waits or failed. A job that fails is tried
  five times and then rests on the "Dead list" until you decide.

Lumi must be running to remind you. When you start it again, it tells you what you missed.

### Your own scripts

Lumi can start a script of yours when a task or an event changes. The script gets one message as JSON
on its input:

```python
import json, sys

message = json.load(sys.stdin)
print(message["change"], message["record"]["title"])
```

```powershell
.venv\Scripts\python -m app hooks add "Done list" --on task.completed -- D:\Scripts\done.py
.venv\Scripts\python -m app hooks list
.venv\Scripts\python -m app hooks told
.venv\Scripts\python -m app hooks remove "Done list"
```

It can hear about `task` or `event`, which means every change, or only about one kind of change:
`created`, `changed`, `completed` (tasks only), `deleted` or `restored`, such as `event.changed`.

- The script has 30 seconds and three tries. An exit code other than 0 means that it did not work.
- If Lumi crashes while the script runs, it can get the same message again. `message["id"]` is then
  the same.
- Lumi never gives the script a key or a token, and never changes files in the script's folder.
- Scripts can only be added here, not over the API, so that nobody can use the API to start a program.

## Settings

Lumi keeps its settings in the `.lumi` folder in your home folder. Set `LUMI_HOME` to use another
folder.

| File | Contents |
|---|---|
| `.env` | Secrets, such as the API token. Never share it. |
| `settings.json` | Your settings, such as `{ "log_level": "debug" }` |
| `data/` | Your data, unless you chose another folder |

| Setting | Default | Allowed | A change applies |
|---|---|---|---|
| `request_timeout_seconds` | 30 | 1 to 300 | At once |
| `log_level` | `info` | `debug`, `info`, `warning`, `error` | At once |
| `trash_days` | 30 | 1 to 365 | At once |
| `old_item_days` | 365 | 30 to 3650 | At once |
| `activity_days` | 90 | 1 to 3650 | At once |
| `max_parallel_jobs` | 2 | 1 to 16 | At once |
| `fallback_on` | All failures | Kinds of failures, such as `timeout`, `rate_limit` | With the next question |
| `model_tries` | 2 | 1 to 5 | With the next question |
| `model_wait_seconds` | 1 | 0 to 60. Doubles with each try | With the next question |
| `model_timeout_seconds` | 60 | 5 to 600 | With the next question |
| `chat_memory_tokens` | 20000 | 2000 to 200000 | With the next question |
| `monthly_budget_usd` | 0, which means none | 0 to 100000. It only informs | At once |
| `learn_from_chats` | `true` | `true`, `false` | At once |
| `brand_name`, `brand_footer` | Empty | Up to 60 and 120 characters | With the next presentation |
| `brand_color`, `brand_accent` | `#0b6e69`, `#c2571a` | A colour such as `#0b6e69` | With the next presentation |
| `brand_font` | `sans` | `sans`, `serif`, `mono` | With the next presentation |
| `brand_avoid` | None | Words that must not be on a slide, separated by commas | With the next presentation |
| `brand_most_words` | 60 | 10 to 200 words on one slide | With the next presentation |
| `dry_run` | `false` | `true`, `false` | At once |
| `approval_minutes` | 1440, which is one day | 1 to 43200 | With the next question |
| `hide_personal` | `true` | `true`, `false` | With the next question |
| `api_port` | 8000 | 1024 to 65535 | After a restart |
| `data_folder` | `data` in `.lumi` | Any full path | After a restart |
| `allowed_origins` | `http://127.0.0.1:5173`, `http://localhost:5173` | Addresses on this computer | After a restart |

`allowed_origins` lists the web addresses that the client may run on. Change it only if you run the
client on another port. In the environment, separate the addresses with commas.

If a setting has several values, the first of these wins:

1. Command line: `python -m app run --set log_level=debug`
2. Environment or `.env`: `LUMI_LOG_LEVEL=debug`
3. `settings.json`
4. Default

`paused_jobs` is a setting too, but the button on the **Jobs** screen changes it. In the same way, the
**Models** screen changes `default_model` and `fallback_models`, after it has tried them, and the **Rules** screen changes
`rules`.

You can also change settings through the API or by editing the file. Lumi checks the file every second.
If an edit is wrong, Lumi keeps the last good values and explains the problem.

A restart is needed only for settings that the app is built around when it starts. To see every value
and its source, run `python -m app settings`.

**LLM key:** see [Language models and keys](#language-models-and-keys). Lumi starts without a key, but reports
that it is missing.

**To move your data:** stop Lumi, move the folder, run
`python -m app setup --data-folder <new folder>` and start Lumi again.

**Your data** is in one file, `lumi.db`, in the data folder. `index.db` next to it holds only what Lumi has read
from your documents, and can be built again. When a new release changes its structure,
Lumi first makes a copy in `backups/`. If the change fails, your data stays as it was. An older Lumi
refuses to open a database from a newer one.

To use an earlier release again, stop Lumi and run `python -m app undo-upgrade`. It explains what is
lost before it changes anything.

**On a shared computer:** Lumi never shows or logs your secrets, but anyone using your system account
can open your files. Give other people their own account.

## What Lumi keeps, and for how long

| What | How long |
|---|---|
| Notes, open tasks, events, reminders, projects and workflows | Until you delete them |
| Memories | Until you delete them, or until Lumi has not heard an unsure one again for a long time |
| Runs of the assistants, with the transcript, topic or message | Until you delete them. The tasks stay |
| Own assistants, plug-ins, tool servers and corrections | Until you remove them |
| Finished tasks and conversations that nobody touched | 1 year, then they go to the trash |
| Anything in the trash | 30 days, then it is removed for good |
| Earlier versions of an item | 1 year after they were replaced. The current version always stays |
| Several quick saves within five minutes | One day, then only the last of them stays |
| Backups made before an upgrade | 30 days |
| Activity records, finished jobs, and the text that was sent to and from models | 90 days |
| What waited for you, alerts, and the words in the audit log | 90 days. The lines themselves stay, so that the log can be checked |
| The words behind the labels | As long as the chat or the text that was sent |
| What each call to a model cost | Always |
| Uploads that were not finished | 7 days |

Lumi applies these rules when it starts and once a day. You can change the times in the settings:
`trash_days` (also used for backups), `old_item_days` (also used for earlier versions) and
`activity_days`.

- **Deleting a project** does not delete its tasks. They stay, without a project. If you restore the
  project, its tasks belong to it again.
- **Deleting a conversation** also deletes its messages. Restoring it brings them back. When it is
  removed for good, so is the text that was sent to models for it.
- **Deleting a memory** removes it for good at once. Only the record of what was sent to models can still hold its
  text, for the time in `activity_days`.
- **Removed for good** means that the item, its history and its text are erased from the database, also from the audit log.
  Only a backup made before an upgrade can still hold them, until it is removed too. On the **Trash** screen, you can do this
  at once.
- **Everything at once,** also the backups: choose "Erase everything" on the **Privacy** screen.

## API

| Request | Purpose | Session |
|---|---|---|
| `GET /health` | Check that Lumi is running | No |
| `GET /api/versions` | See the versions of the API, and when an old one ends | No |
| `POST /api/v1/session` | Sign in: `{ "api_token": "..." }` | No |
| `POST /api/v1/session/link` | Sign in with the code from the `open` command: `{ "code": "..." }` | No |
| `POST /api/v1/session/renew` | Exchange the session for a newer one | Yes |
| `GET /api/v1/status` | Check the session, the LLM key and the settings file | Yes |
| `GET /api/v1/settings` | See each setting and its source | Yes |
| `PATCH /api/v1/settings` | Change settings: `{ "changes": { "log_level": "debug" } }` | Yes |
| `GET /api/v1/records?kind=task` | List or search tasks, notes and projects, one page at a time | Yes |
| `POST /api/v1/records` | Save a new task, note or project | Yes |
| `GET`, `PATCH`, `DELETE /api/v1/records/{id}` | Read, change or delete one | Yes |
| `POST /api/v1/records/{id}/restore` | Take it out of the trash | Yes |
| `GET /api/v1/records/{id}/linked` | Count the tasks of a project | Yes |
| `GET /api/v1/records/{id}/versions` | See its history. Quick saves are grouped, unless `every_save=true`. Add `/{number}` for one version | Yes |
| `POST /api/v1/records/{id}/versions/{number}/restore` | Bring an old version back as a new one | Yes |
| `GET /api/v1/calendar?first=2026-03-02&last=2026-03-08&zone=Asia/Kolkata` | See what takes place on some days, with repeats filled in and clashes marked | Yes |
| `POST /api/v1/calendar` | Save a new event. With `"preview": true`, only see what it would clash with | Yes |
| `GET /api/v1/calendar/{id}?day=2026-03-04&zone=Asia/Kolkata` | Read an event, and when a clock change next moves it for you | Yes |
| `POST /api/v1/calendar/phrase` | Understand a time in words, such as "next Friday 5pm". Nothing is saved | Yes |
| `PATCH /api/v1/calendar/{id}` | Change or delete `this` time, this and the `following` ones, or `all`. Also has a preview | Yes |
| `GET /api/v1/folders` | See which folders Lumi may use | Yes |
| `POST /api/v1/folders` | Allow a folder, only for reading or also for writing | Yes |
| `DELETE /api/v1/folders/{id}` | Take a folder off the list. Its files stay as they are | Yes |
| `GET /api/v1/files?path=D:\Work\Alpha` | See what is in an allowed folder | Yes |
| `GET`, `PUT /api/v1/files/text` | Read or save a text file | Yes |
| `GET /api/v1/chats` | List the chats. Add `/{id}/messages` for the messages of one | Yes |
| `POST /api/v1/chats/messages` | Send a message, and start the reply | Yes |
| `GET /api/v1/replies/{id}?start=0` | Read a reply while it is written, one JSON object per line. `start` skips what you have | Yes |
| `POST /api/v1/replies/{id}/stop` | Stop it. With `/continue`, go on later | Yes |
| `GET /api/v1/models` | See the providers, models, prices and the order in which they are asked. Never a key | Yes |
| `POST /api/v1/models/refresh` | Read the keys again, and ask the providers for their models | Yes |
| `PUT /api/v1/models` | Add a model, or change its price or state. With `DELETE` and its id, take that back | Yes |
| `POST /api/v1/models/choice` | Change the default model or the fallbacks. The answer has the checks and warnings | Yes |
| `POST /api/v1/models/compare` | Ask two models the same question, one JSON object per line | Yes |
| `GET /api/v1/usage?zone=Asia/Kolkata` | See the costs of today, this week, this month and all time | Yes |
| `GET /api/v1/usage/answers` | See what each answer cost | Yes |
| `GET /api/v1/usage/replies/{id}` | See every try for one reply. `/usage/calls/{id}/text` shows what was sent | Yes |
| `POST /api/v1/meetings` | Work out the notes of a meeting. In the same way, `/slides` and `/emails` | Yes |
| `GET /api/v1/meetings` | See the topics of many meetings and the open promises | Yes |
| `GET /api/v1/runs?kind=meeting` | See the runs. Add `/{id}` for the steps and the result of one | Yes |
| `POST /api/v1/runs/{id}/resume` | Go on with a run. Also `/stop`, and `/keep` for a replay | Yes |
| `POST /api/v1/runs/{id}/again` | Do it again, from the start or from a step, perhaps with changes | Yes |
| `GET /api/v1/runs/compare?one={id}&two={id}` | Put two runs side by side | Yes |
| `PUT /api/v1/runs/{id}/draft` | Save your changes in the draft of an email | Yes |
| `DELETE /api/v1/runs/{id}` | Delete a run, and its replays if it is the main one | Yes |
| `GET`, `POST /api/v1/memories` | See what Lumi remembers, or tell it something | Yes |
| `GET`, `PATCH`, `DELETE /api/v1/memories/{id}` | See why Lumi knows something, correct it, or have it forgotten | Yes |
| `POST /api/v1/memories/{id}/decide` | Decide a conflict, or use a merged or dropped memory again | Yes |
| `POST /api/v1/memories/clean` | Tidy up now | Yes |
| `GET /api/v1/extensions` | See own assistants, plug-ins, tool servers and what Lumi has learned. The assistants are records of the kind `assistant` | Yes |
| `POST /api/v1/plugins` | Add a plug-in: `{ "folder": "D:\\Plugins\\invoice" }`. In the same way, `/tool-servers` with a `title` and a `command` | Yes |
| `PATCH`, `DELETE /api/v1/tools/{id}` | Switch it on or off, change what it may do, or remove it. With `/look`, take over a change | Yes |
| `POST /api/v1/routes/test` | See who would get a message. Nothing is sent to an assistant | Yes |
| `POST /api/v1/replies/{id}/correct` | Send the same message to another assistant, and remember that | Yes |
| `DELETE /api/v1/corrections/{id}` | Forget a correction | Yes |
| `GET /api/v1/workflows` | See the workflows, what starts them and their last run. They are records of the kind `workflow` | Yes |
| `POST /api/v1/workflows/check` | Find the problems of a workflow. With `/describe`, make one from a sentence, or change it | Yes |
| `GET /api/v1/workflows/{id}/compare?one=1&two=2` | See the differences of two versions | Yes |
| `GET /api/v1/workflows/{id}/share` | Get it as a file. `POST /workflows/receive` takes one in | Yes |
| `GET`, `POST /api/v1/workflow-runs` | See the runs, or start one. With `"is_dry": true`, only simulate | Yes |
| `GET /api/v1/workflow-runs/{id}` | See each step of a run. With `/stop`, `/resume` or `/undo`, change it | Yes |
| `GET /api/v1/approvals` | See what waits, and what was done. Add `/{id}/preview` to see what would change | Yes |
| `POST /api/v1/approvals` | Say yes or no to one or several. With `/{id}/undo`, take one back | Yes |
| `GET`, `PUT /api/v1/rules` | See or save the rules. `/check` looks at a place, and `/test` tries the rules | Yes |
| `GET /api/v1/audit` | See the audit log. Also `/verify` and `/export` | Yes |
| `GET /api/v1/privacy/sent` | See what models saw. With `/{id}/reveal`, see what was hidden | Yes |
| `GET /api/v1/alerts` | See what was unusual. With `/{id}/seen`, mark it as seen | Yes |
| `GET /api/v1/safety` | Count what waits, and see if the dry run is on | Yes |
| `GET /api/v1/export` | Get everything as a zip file | Yes |
| `GET`, `POST /api/v1/erase` | Count what would go, or erase everything: `{ "word": "ERASE" }` | Yes |
| `DELETE /api/v1/trash` | Remove everything in the trash for good. With `/{id}`, only one item | Yes |
| `GET /api/v1/jobs` | See the jobs, their progress and their problems | Yes |
| `POST /api/v1/jobs/{id}/cancel` | Cancel a job. Also `/retry`, and `/seen` for a reminder that rang | Yes |
| `PUT /api/v1/jobs/paused` | Pause the start of new jobs | Yes |
| `GET /api/v1/reminders` | See the reminders with their next time. They are saved as records of the kind `reminder` | Yes |
| `GET`, `POST /api/v1/uploads` | See the uploads, or start one | Yes |
| `PUT /api/v1/uploads/{id}/piece?start=0` | Send the next piece of the file | Yes |
| `DELETE /api/v1/uploads/{id}` | Cancel an upload. What was imported stays | Yes |
| `GET /api/v1/live?zone=Asia/Kolkata` | Follow the news about jobs and uploads, one JSON object per line | Yes |
| `GET /api/v1/hooks` | See which scripts hear about changes | Yes |
| `GET /api/v1/hooks/messages` | See what each script was told, and how it went | Yes |
| `GET /api/v1/trash` | See the trash and what expires soon | Yes |

**Saving:** each save has a `save_id`, a new UUID. Repeat the same one for a retry, and nothing is saved
twice. A change also names its `base_version`, the version it started from. If someone else changed the
same field since then, the answer is `409 changed_elsewhere`, with both versions and a combined
suggestion. Nothing is saved until you send your decision.

**Signing in:** send `LUMI_API_TOKEN` from `.env` once to `POST /api/v1/session`. The answer has an
`access_token`, which is a signed session token (JWT). Send it with every other request, as
`Authorization: Bearer <access_token>`. The API token itself does not open them.

A session lasts 24 hours. Renewing extends it, up to 7 days after signing in. To end all sessions at
once, change `LUMI_API_TOKEN` and restart Lumi.

The `open` command makes a link with a code in it. The code works once and only for a minute, and the app
exchanges it for a session. The API token is never in the link.

To try the API, open http://127.0.0.1:8000/docs. Run `POST /api/v1/session`, copy the `access_token`,
choose **Authorize** and paste it. The page loads nothing from the internet.

Every error has the same shape: a fixed `code`, a `message`, any wrong `fields`, and a `run_id`. Use the
`run_id` with the `activity` command to see what happened. It is also in the `X-Run-Id` header of the
answer. Requests that are refused by the limits below have no `run_id`, because they are not recorded.

**Limits:** a request that goes over one is not carried out, and nothing is saved.

| Limit | Answer |
|---|---|
| 200 requests at once, then 20 per second, for each sign-in | `429 too_many_requests`. Wait for the seconds in the `Retry-After` header and send it again |
| 60 requests at once, then 1 per second, for all requests without a session together | The same |
| 5 MB for one request | `413 too_large`. Without a `Content-Length` header, `411` |
| Only programs on this computer, at `127.0.0.1` or `localhost`, and no other website | `403 wrong_address`. Other computers on the network get no answer at all |

**Versions:** the version is in the address, such as `/api/v1`. An old version keeps working for at least
six months after a new one, and each of its answers has a `Sunset` header with the day it ends. The
[development guide](docs/development.md#changing-the-api) has the rules.

## Privacy in the browser

- The API token is used once to sign in and is not kept. The session stays in the session storage of one
  browser tab and is cleared when the tab closes. Neither is ever put in the address bar, the logs or
  the app's shared state. A sign-in link holds only a code, which the app removes from the address bar
  at once.
- Text that you typed but did not save stays in the same browser tab until you save it, choose Cancel or
  close the tab.
- The browser keeps no copy of what Lumi answers, and no other website can show Lumi in a hidden frame.
- The app talks only to Lumi on this computer. The page tells the browser to block everything else,
  and the tests fail if the app calls any other address.

## What leaves your computer

Only one thing: when you use a language model, Lumi sends your message to the provider that you chose, together
with the chat so far, what Lumi should remember, and what the assistant looked up in your calendar, tasks,
notes and documents. The assistants for meetings, slides and email send the text that you give them, and passages of your
documents if you allow it. To learn from a chat, Lumi sends what was written since the last time. **Usage & cost** shows the exact text. If the default model fails, a fallback of another provider gets the
same. To prevent that, set the fallback order on the **Models** screen, or add only one key.

Names, addresses, numbers, passwords and health words are replaced by labels first, unless you switch this off on the
**Privacy** screen. What Lumi does not recognise is sent as it is.

To choose the right assistant, Lumi sends your message and what each assistant is for. A tool gets only the words of the
call that you see when it asks. Whether an outside tool sends them further is up to its maker.

With Ollama, everything stays on your computer. Without a key, nothing is sent at all.

## Logs

Lumi writes what it does to `logs/lumi.log` in your data folder, one entry per line. It keeps the
last four files of about 5 MB each. For more detail, set `log_level` to `debug`.

Keys, tokens, card and phone numbers, email addresses and similar details are replaced with
`[hidden]`. Names cannot be recognised reliably, so code must never log what the user wrote.

## Activity

Lumi records every run, such as a start-up, in `activity/` in your data folder. There is one folder
per day (UTC) and one file per run, named after the run's id. Each line is one entry with the time,
status, duration, any cost and other measures. The log entries of a run carry the same id.

```powershell
.venv\Scripts\python -m app activity
.venv\Scripts\python -m app activity <run id>
```

The first command lists the latest runs and shows the folder. The second shows the steps of one run.
A step marked `unfinished` is still running or was stopped suddenly.

## Check

```powershell
cd server
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m mypy
```

```powershell
cd client
npm.cmd run check
npm.cmd run build
```

No test needs the internet or an LLM. The first screen loads about 160 KB of compressed code. The limit
is 350 KB. It appears in under 1 second on a normal laptop. The limit is 2.5 seconds.

### Keyboard

| Key | What it does |
|---|---|
| `Ctrl+K` | Go to any screen, start a new task, note or event, or search |
| `/` | Move to the search box |
| `N` | New task, note, event, chat, reminder or model, on its screen |
| Arrow keys in the calendar | Move by day or week. `Page Up` and `Page Down` move by month, `Enter` opens the day, and `Tab` goes to its events |
| `?` | Show all shortcuts. The single keys can be turned off there |
| `Esc` | Close the top window |
| `Arrow up` and `Arrow down` in a workflow | Go from step to step. `Enter` opens the step |
| `Alt` and an arrow key in a workflow | Move the step, also into a condition or loop and out again |
| `Ctrl+D`, `Delete` in a workflow | Copy or remove the step |
| `Ctrl+Z`, `Ctrl+Y`, `Ctrl+S` in a workflow | Undo, do again, save a version |

### Screen sizes

Every screen adapts to the window, from a phone (320 px) to a large desktop. To try it, open the developer
tools with `F12` and press `Ctrl+Shift+M`.

### Lighthouse

Start the client with `npm.cmd start` and measure in a private window, because browser extensions slow
the page down. The development version always scores low. Measured with Lighthouse 13.9.1:

| Screen | Performance (phone / desktop) | Accessibility | Best practices | SEO |
|---|---|---|---|---|
| Connect | 99 / 100 | 100 | 100 | 100 |
| Home | 98 to 100 / 100 | 100 | 100 | 100 |
| Chat | 96 to 100 / 100 | 100 | 100 | 100 |
| Models, and Usage & cost | 100 / 100 | 100 | 100 | 100 |
| Jobs and Reminders | 100 / 100 | 100 | 100 | 100 |
| Meeting notes | 89 / 100 | 100 | 100 | 100 |
| Slides & email, Runs, and Memory | 95 to 99 / 100 | 100 | 100 | 100 |
| Approvals, Rules, Audit log, and Privacy | 94 to 100 / 100 | 100 | 100 | 100 |
| Assistants & tools, and Workflows | 100 / 100 | 100 | 100 | 100 |
| Workflow builder, and its history | 94 to 98 / 100 | 100 | 100 | 100 |
| Tasks | 95 to 100 / 100 | 100 | 100 | 100 |
| Notes, with 10,000 notes | 96 to 100 / 100 | 100 | 100 | 100 |
| Calendar | 97 to 100 / 99 to 100 | 100 | 100 | 100 |
| Files | 100 / 100 | 100 | 100 | 100 |
| Trash | 100 / 100 | 100 | 100 | 100 |
| Settings | 96 to 100 / 100 | 100 | 100 | 100 |

The phone test imitates a slow processor, so the score drops while the computer is busy, for example
just after a build. Measure again after a moment. If Lumi blocks a folder, best practices is 96, because
the browser itself notes the refused request in its console. The targets are 85 for performance and 95 for
accessibility and best practices.

For a guided demonstration, follow the steps in the design notes of [M1](docs/m1/design.md#demonstration),
[M2](docs/m2/design.md#demonstration), [M3](docs/m3/design.md#demonstration),
[M4](docs/m4/design.md#demonstration), [M5](docs/m5/design.md#demonstration),
[M6](docs/m6/design.md#demonstration), [M7](docs/m7/design.md#demonstration),
[M8](docs/m8/design.md#demonstration) and [M9](docs/m9/design.md#demonstration). The [security review](docs/m8/security-review.md) says how the local API could be
attacked, and what we did about it.

See [docs/development.md](docs/development.md) for the folder structure and Git workflow.
See [docs/shared-terms.md](docs/shared-terms.md) for what a task, event, note, conversation and message are.
