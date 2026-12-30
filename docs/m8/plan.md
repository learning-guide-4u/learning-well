# M8 plan: safety, control and trust

**Goal.** The user can hand real data and real actions to Lumi. They decide what each assistant may do, see what it
did, preview what it would do, and can take their data with them or erase it.

## What we build

| Part | Outcome |
|---|---|
| Rules | Who may do what, where, and how much it may cost. Rules are settings, and are asked before every action |
| Approvals | A risky action waits for the user, also over a restart. No answer in time means no |
| Dry run | A switch for all assistants. They show what they would do, and do nothing |
| Undo | What an assistant did can be taken back, step by step |
| Shield, coming in | Orders to the assistant in a document, note or event are cut out, shown to the user and never followed |
| Shield, going out | Names, addresses, numbers and health words are replaced by labels before a model sees them, and put back in the answer |
| Audit log | One line for everything the assistants did or were refused. Each line is sealed with the one before it |
| Alerts | Unusual costs, and unusual access to files |
| Export | One file with everything, which another Lumi can restore and a person can read |
| Erase | Everything goes, also backups and logs. Lumi then checks that nothing is left |
| Security review | How the local API could be attacked, what we found, and what we changed |
| Client | Approvals and dry run, Rules, Audit log, and Privacy, alerts, export and erase |

**Stretch items included:** rules for each kind of action, a log that can be narrowed down, a code that proves to a
reviewer that the log is unaltered, and undo for recent actions.

## Key decisions

- **One gate for all assistants.** Every tool and every step that changes something goes through `services/safety.py`.
  A new assistant cannot forget it.
- **Rules live in the settings file.** They can be read, changed on the screen, and are checked before they are saved.
- **Blocking always wins.** Otherwise the more exact rule wins, and if nothing fits, Lumi asks.
- **A waiting action is saved as the exact change,** not as a wish. After the approval, no model is asked again.
- **Seals instead of a second program.** Each line of the log holds a code made from its content and the code before it.
- **Hiding can be undone, so it may hide too much.** A label in place of a harmless word costs little.
- **No new libraries.**

## Risks

| Risk | How we reduce it |
|---|---|
| A document takes control of an assistant | Known wordings are cut out. Beyond that, after reading a document no change happens without the user, except adding something |
| Approvals are tiring, so everything is approved blindly | Only deleting, sending and high costs ask at first. All actions of one reply are asked together |
| Lumi restarts between the approval and the action | The approval is saved first. At the next start the action is finished, and it can never happen twice |
| Somebody changes the log and all seals | The newest seal is also kept outside the database, and the user can write it down |
| A label is wrong or missing in the answer | The label is swapped back only if Lumi made it, and a label that was cut in two is put together first |
| Erasing leaves something behind | Lumi takes samples of the data first, and searches all its files for them afterwards |
| Lumi stops while it is erasing | A mark on the disk makes the next start finish it before anything else |

## Assumptions

- One user on one Windows computer. Another program with the same Windows account can read all that the user can read.
- The assistants of M4 to M7 send nothing to other people. The rule for sending is ready for later milestones.
- Names are found by rules, not by a model, so some will be missed. The screen shows what left the computer.

## What the brief does not say

The open points and our answers are in the [gap log](../gap-log.md), from row 284. The main ones are how long an
approval waits, which rule wins, what the dry run covers, and what erasing leaves alone.

## Done when

1. Each assistant is refused, asked or let through as the rules say, for actions, folders and costs.
2. A waiting approval is still there after a restart. A late one counts as no.
3. In a dry run nothing changes, and the list shows what would have happened.
4. An order hidden in a document changes nothing, and the user sees what was blocked and why.
5. A pasted message with an address, a bank reference and a medical note reaches the model without them, and the answer
   on the screen has them.
6. An assistant for one folder cannot reach notes or other folders.
7. Any change to the log is found: a changed line, a removed one, and a cut-off end.
8. Three times the usual cost, or far more files than ever, gives an alert.
9. The export can be restored on another computer. After erasing, none of the samples is found in any file of Lumi.
10. All earlier checks still pass, and the new screens reach the same scores as the others.
