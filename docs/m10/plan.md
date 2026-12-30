# M10 plan: monitoring, evaluation and shipping

**Goal.** Somebody who has never seen Lumi can install it, see what it does and what it costs, notice when it gets
worse, and trust that it gets back on its feet after a failure.

## What we build

| Part | Outcome |
|---|---|
| Find a run | Type an id, and see the steps, times and costs. What was written stays hidden |
| Costs | A forecast for the month and the quarter as a range, and a slider "what if my budget were ..." |
| Quality tests | Lumi answers test questions in a separate place with invented data. Fixed checks and a model judge the answers |
| Comparing wordings | The current and a proposed wording answer the same questions. Statistics say if the difference is real |
| A lock for prompts | The automatic checks fail if a prompt was changed and nobody has tested the new wording |
| Questions for new assistants | Lumi writes test questions for an own assistant. The user looks at them first |
| Crash reports | Kept on this computer. They hold the kind of error and the place in the code, and no text of the user |
| Drills | `python -m app drill` breaks a practice copy of Lumi on purpose, and measures how long it takes to recover |
| Backups | A checked copy each day, `repair` for a damaged database, and a fingerprint that shows if two copies are equal |
| Health | One page that says in plain words how Lumi is |
| Shipping | One package with server and screens, one command to start, and checks that run on GitHub without us |

**Stretch items included:** how much the judge's grades vary, publishing a release with a tag, and health in plain
words. From the client's list: a three-line menu on small screens, and a dark and a high-contrast look.

## Key decisions

- **Tests run in a whole second Lumi in a temporary folder.** They use the real code, and cannot touch the user's data.
- **Fixed checks come before the judge.** If an answer changed the wrong thing, its score is 0, no matter how nice it is.
- **The test question is the unit, not the single answer.** Ten answers to one question are not ten pieces of evidence.
- **"Not sure" is a result of its own.** The gate lets a change through only if it is shown to be no worse.
- **A forecast is always a range.** With less than five days of data there is none.
- **A damaged database is never replaced without the user.** One command does it, and the damaged file is kept.
- **No new libraries.** Statistics, charts, the browser tests and the package need nothing that is not there already.

## Risks

| Risk | How we reduce it |
|---|---|
| The judge is wrong, or likes its own answers | It is tested itself, with answers whose grade is fixed. The page shows how often it agrees |
| Tests cost money | The price is shown before the start, and each test has a limit in dollars |
| A crash report holds something private | It is built only from names in our own code. A test puts secrets into errors and looks for them |
| A drill damages real data | It works only in a new temporary folder |
| The forecast looks more certain than it is | The range includes that few days say little, and the page says how many days it is based on |

## Assumptions

- One user on one computer. "Operate" means: install, start, back up, repair and update.
- A quality test needs a key and costs a little, so GitHub cannot run it. The lock makes sure that a person did.
- Prices stay as they are now. A change of price changes the forecast from that day on.

## What the brief does not say

The open points and our answers are in the [gap log](../gap-log.md), from row 354. The main ones are what "worse"
means in numbers, where crash reports go after a yes, and how fast is fast enough after a failure.

## Done when

- Every row of the first table works, and has tests that need neither a language model nor the internet.
- `drill` shows that each failure is overcome within its target.
- A person installs Lumi on an empty folder with the README alone.
- The security report lists every finding of M8 and M10 with its state.
