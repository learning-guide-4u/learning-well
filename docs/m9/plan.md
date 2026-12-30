# M9 plan: one entry point, own assistants and workflows

**Goal.** The user types into one box, and Lumi finds the right assistant. They can add their own assistants, tools and
routines. A routine can be described in a sentence, is checked and tried out first, keeps all its versions, and takes
back what it did if it fails half-way.

## What we build

| Part | Outcome |
|---|---|
| Entry point | Lumi chooses one assistant or several, says why, and admits when none fits. It learns from corrections |
| Own assistants | A name, a purpose, instructions, what it may use, and one folder if wanted |
| Plug-ins | Small Python programs that run apart from Lumi and reach only their own folder |
| Outside tools | Tool servers that speak MCP. Every use goes through the rules of M8 |
| Workflow language | Assistant, action, condition, loop, variable, sub-workflow, approval, and steps side by side |
| Checking and simulating | Each problem names its step. No first real run without a simulation that worked |
| Running | Every step is saved. A restart goes on where it was. If a step fails, the earlier ones are taken back |
| Approvals | A question with a time limit and a reminder before it ends. No answer never means yes |
| Triggers | A time, a changed file, a new file in an inbox folder, a calendar event, another workflow that ended |
| Versions and history | Compare two versions, restore one, and see each step of each run |
| Sharing | A workflow as a file. What the other computer does not have is named, and nothing starts by itself |
| Client | The box, "Wrong choice?", assistants and tools, the builder, and versions, triggers and history |

**Stretch items included:** steps side by side, Lumi's own services for other programs through MCP, a workflow that
explains its plan first, and a canvas in plain SVG.

## Key decisions

- **A workflow is a list of steps, and some steps hold lists themselves.** Every workflow can so be read from top to
  bottom, the drawing needs no positions, and the keyboard can reach everything.
- **A workflow is a record like a note.** History, comparing, restoring, trash and export come from M2 and M8.
- **Our own small interpreter.** It goes through the steps from the top and takes finished ones from the database. This
  makes pausing for days, and going on after a crash, the same thing.
- **Every change of a workflow goes through the gate of M8.** So rules, log, dry run and undo hold here too.
- **Tools ask first.** Lumi cannot know what a foreign tool does, so each use needs a yes until the user decides
  otherwise.
- **No new libraries.** MCP over standard input and output is a small protocol, and we write our side ourselves.

## Risks

| Risk | How we reduce it |
|---|---|
| The model sends a request to the wrong assistant | The reason is shown. One click corrects it, and the correction counts from then on |
| A tool or plug-in is harmful, or changes later | It asks first, gets no keys, and is switched off when its files or its list of tools change |
| A description of a tool holds orders for the assistant | Descriptions and results go through the shield, like documents |
| A workflow runs in circles, or starts itself again and again | Loops, steps, depth and starts per hour have limits |
| Something was done twice after a crash | Each step has a fixed id. A tool that was cut off is not started again without the user |
| A step cannot be taken back | It asks first. If a later step fails, the history names what stays |

## Assumptions

- One user on one Windows computer. Lumi must run for a trigger to work. What it missed is handled at the next start.
- A plug-in is written by the user or somebody they know. The guard stops mistakes and simple misuse. It is no wall
  against a skilled attacker.
- Lumi sends no emails. "Email it" makes a draft that the user sends.

## What the brief does not say

The open points and our answers are in the [gap log](../gap-log.md), from row 314. The main ones are what happens after
a no, what is taken back, how a correction is remembered, and which starts are missed while Lumi is off.

## Done when

1. "Sort out my week", "what did Ahmed say about the budget" and "remind me about this" reach the right assistants.
   A request that fits nobody is not answered with an invention.
2. After one correction, the same request goes to the right assistant.
3. An own assistant cannot do or read more than its card shows. A plug-in cannot open a file outside its folder.
4. A tool server asks, is blocked, or runs, as the rules say.
5. A sentence becomes a workflow. An old version can be compared and restored.
6. Each kind of mistake is shown at its step, and a workflow with mistakes does not start.
7. A new file starts it once. An approval waits over a restart, and without an answer nothing happens.
8. The third of five steps fails at night. The first two are taken back, and in the morning Lumi says so.
9. A shared workflow arrives switched off, and names what is missing.
10. The builder works with the keyboard only. All earlier checks still pass, and the new screens reach the same scores.
