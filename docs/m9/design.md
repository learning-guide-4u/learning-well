# M9 design note

What we built, why, and where it differs from the brief. The plan is in [plan.md](plan.md), and every open point is in
the [gap log](../gap-log.md), from row 314.

## How it fits together

```text
One box  ->  who can help?  ->  built-in assistants  --+
             (says why,         own assistants       --+--> rules of M8 --> your data
              can be corrected) plug-ins, MCP tools  --+        ^
                                                                |
A sentence -> workflow -> checked -> simulated -> saved -> run, step by step
                 ^                                          |
   time, file, inbox, event, other workflow          each step is saved: go on, ask, take back
```

| Question | File in `server/app` |
|---|---|
| Who gets a message, and what does Lumi learn from a correction? | `services/router.py` |
| How are own assistants, plug-ins and tool servers added, watched and used? | `services/extensions.py`, `services/tools.py` |
| What may a plug-in do while it runs? | `plugin_guard.py` |
| What is a workflow, when is it wrong, and how do two versions differ? | `core/workflows.py` |
| How does a run go on, wait, fail and take things back? | `services/workflows.py` |
| What starts a workflow by itself? | `services/triggers.py` |
| How does a sentence become a workflow, and how is one shared? | `services/routines.py` |
| What may other programs of the user ask Lumi? | `services/outside.py` |

In `client/src`, all changes of a workflow and its drawing are plain functions in `utils/workflows.ts`. The screens are
`HomePage`, `AssistantsPage`, `WorkflowsPage`, `BuilderPage` and `FlowHistoryPage`.

## One message, step by step

1. The user writes "Sort out my week, and tell me what Ahmed said about the budget."
2. Lumi compares it with the corrections of the past. One that says nearly the same decides at once.
3. Otherwise a model chooses among all assistants that are switched on. It sees what each is for, and similar
   corrections as examples. If no model answers, Lumi goes by words such as "calendar" or "email".
4. Two assistants answer in turn, each its own part. The reply says who got what, and why.
5. "Wrong choice?" sends the same message to the right one, and Lumi keeps the correction.
6. If nobody fits, Lumi says so and offers to create an assistant or add a tool. No model writes an answer.

## One workflow, step by step

1. "Every Friday summarise my week and ask me before emailing it" becomes a draft. Nothing is saved yet.
2. While the user changes it, Lumi checks it. A click on a problem leads to the step and the field.
3. "Simulate" goes through all steps and shows what each would do. Nothing is changed.
4. "Save version" makes version 1. Later, "Run it on Thursday" makes version 2, and both can be compared.
5. On Thursday the workflow starts. It summarises, and then asks. The question shows the exact draft.
6. The user answers an hour later, perhaps after a restart. The run goes on at the next step.
7. If a later step fails for good, the earlier ones are taken back, the newest first. What cannot be taken back is named.

## Main decisions

| Decision | Reason | What we gave up |
|---|---|---|
| A correction counts more than the model | The user must not have to correct the same thing twice | A wrong correction counts too, until it is forgotten on the Assistants screen |
| Own assistants use the same tools and the same gate as ours | A new assistant cannot get around a rule | It can do nothing that Lumi has no tool for, except with a plug-in |
| A plug-in is a program of its own, with a guard inside | It cannot disturb Lumi, and it reaches only its folder | Starting it takes a moment for each use |
| A changed plug-in or list of tools is switched off | What the user has allowed is no longer what would run | One click after each update |
| A workflow is a list, and some steps hold lists | It reads from top to bottom, and the keyboard reaches everything | Lines cannot be drawn freely from any step to any other |
| Our own interpreter goes through the list from the top, and skips what is saved as done | Waiting for days, a crash and "go on" are one and the same case | Steps before the present one are looked at again, which costs almost nothing |
| Each change has an id made from the run and the step | It happens once, even if Lumi stops in between | |
| A real run needs a successful simulation of exactly this content | A changed workflow is a new one | One more click after each change |
| A yes in an approval step covers only the next step | The user has seen exactly that step | A second change needs its own question, unless the rules allow it |
| The drawing is SVG with real buttons on top | Screen readers and the keyboard work without extra code, and no library is needed | |

## What we checked

- 917 tests of the server and 274 of the client. None uses the internet or a real model.
- The whole story in a real browser, with a small program on this computer in place of a provider: one message for two
  assistants, a correction, a request that nobody can do, a plug-in, an MCP server, an own assistant, a workflow from a
  sentence, a mistake and its step, a simulation, "Thursday instead of Friday", comparing, an approval, and undo.
- An answer that comes after a restart, and a job that was cut off right after it had asked.
- A plug-in that tries to open files outside its folder, the network, or another program.
- 320 to 2560 px, light and dark, without problems found by axe.
- Lighthouse for the new screens: performance 94 to 100 on a phone and 100 on a desktop, and 100 for accessibility, best
  practices and SEO.
- **Not checked:** how well a real language model chooses the assistant and builds workflows, and MCP servers of other
  makers.

## Where we differ from the design

- The one box is on the **Home** screen, because "Ask your documents" already has the address `/ask`.
- In the chat, the assistant is chosen from a list instead of a row of buttons. With own assistants there can be many.
- Undo is per workflow, not per step: "Undo what it did" takes back the whole run.

## Known limits

- **Emails:** Lumi sends none. The step "Draft an email" makes a note with the draft.
- **Lumi must run** for a trigger to work. Afterwards it catches up: times as chosen in the trigger, files completely,
  and events of the last 24 hours.
- **The guard for plug-ins** stops mistakes and simple misuse. It is no wall against a skilled attacker.
- **An MCP server** is a program of somebody else. It is not kept inside a folder, and it can use the network. Lumi
  gives it no keys, but only the words of each call. What it says about itself, such as "only reads", is its own claim.
- **Only MCP servers that Lumi starts itself** can be connected, not those with a web address.
- **A tool that was at work when Lumi stopped** is not started again by itself. The user decides.
- **What a tool did** cannot be taken back. The run names it.
- Going back to the previous release loses corrections, plug-ins, tool servers, own assistants, workflows and their runs.

## Demonstration

1. **Home:** write "Sort out my week, and tell me what my documents say about the budget." Choose "Why?". Send it to
   another assistant, and then ask the same again in a new chat. It goes there at once.
2. **Home:** write "Book me a taxi". Lumi says that nobody fits.
3. **Assistants & tools:** create "Weekly planner", which may see calendar and tasks. Choose it in the chat.
4. **Workflows:** write "Every Friday at 16:00, summarise my week and ask me before drafting an email about it." Choose
   "Make a draft", and look at the steps.
5. In the builder, add a loop. Lumi says what is missing, and the click leads to the field. Press `Ctrl+Z`.
6. Choose "Simulate", and then "Save version". Choose "Say a change", write "Run it on Thursday", and save again.
7. Choose "Versions and history". Compare both versions. Simulate version 2 in the builder, and choose "Run now".
8. When it asks, stop Lumi with `Ctrl+C` and start it again. Answer. The run goes on. Then choose "Undo what it did".
9. Add the trigger "When a new file arrives" to a new workflow with one task, simulate and save it, and copy a file into
   that folder. The task appears.
10. Go through the drawing with the arrow keys only. `Enter` opens a step, `Alt` with an arrow key moves it.
