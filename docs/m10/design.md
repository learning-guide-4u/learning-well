# M10 design note

What we built, why, and where it differs from the brief. The plan is in [plan.md](plan.md), the findings about security
are in the [security report](security-report.md), and every open point is in the [gap log](../gap-log.md), from row 354.

## How it fits together

```text
What Lumi does  -->  activity, costs, runs  -->  Monitoring: find a run, forecast, what-if budget
Errors          -->  crash reports (local)  -->  Tests & health: how Lumi is, in plain words
Changed prompt  -->  questions in a second Lumi  -->  checks, judge, statistics  -->  passes, worse, not sure
Broken copy     -->  drill  -->  seconds until everything works again
Code            -->  checks on GitHub  -->  one package  -->  `lumi start`
```

| Question | File in `server/app` |
|---|---|
| What happened in a run, what will Lumi cost, and how is it? | `services/monitoring.py` |
| How good are the answers, and does a new wording make them worse? | `services/evaluation.py` |
| Which questions are asked, and which wording was tested last? | `evaluation/cases.json`, `evaluation/baseline.json` |
| What may be chance, and what is a real difference? | `core/numbers.py` |
| What went wrong inside Lumi? | `core/crashes.py` |
| Does Lumi recover from a failure? | `services/drills.py` |
| How are copies made, checked and brought back? | `core/database.py`, `services/leaving.py` |
| How do server and screens become one program? | `api/web.py`, `scripts/build_package.py` |

In `client/src`, the screens are `MonitoringPage` and `ChecksPage`. The menu for all window sizes is `NavRail`.

## One quality test, step by step

1. A developer changes the instructions of the assistant "Calendar", and runs `python -m app check-quality`.
2. Lumi says what the test will cost, and stops when the limit in dollars is reached.
3. It builds a second, whole Lumi in a temporary folder, with an invented calendar, tasks, notes and documents.
4. The old and the new wording answer the same questions there, in turn, three times each.
5. Fixed checks look at what was really done. If the wrong event was moved, the score is 0.
6. A model judges the other answers from 1 to 5.
7. The statistics compare question by question. The result is "better", "no difference that matters", "worse" or "not
   sure yet".
8. Only a wording that is shown to be no worse passes. If one group of questions got worse, it fails, even if the
   average is fine.
9. With `--save`, the tested wording goes into `baseline.json`. Without that, a test in the project fails.

## Main decisions

| Decision | Reason | What we gave up |
|---|---|---|
| Tests use a second Lumi | They try the real code, and cannot touch real data | Each answer takes a little longer |
| Fixed checks come before the judge | A friendly text cannot hide a wrong action | Somebody must write down what is right |
| The question counts, not the single answer | Otherwise asking the same more often would look like proof | More questions are needed for a clear result |
| "Not sure" does not pass | Silence is not proof that nothing got worse | Sometimes a test must be repeated with more answers |
| A lock in place of a quality test on GitHub | A test needs a key and costs money | A person must run it once for each change |
| The forecast draws 2,000 possible futures from the past days | It needs no guess about the kind of curve | It does not know about plans, such as a holiday |
| Crash reports hold no message of the error | A message can repeat what the user wrote | Finding a mistake can take longer |
| Lumi never replaces a damaged database by itself | An older copy loses the newest changes, so the user decides | One command after a damage |
| One program serves data and screens | One command and one address are enough | |
| Our own small scripts for the package, the browser and the libraries | No new library is needed | They do only what Lumi needs |

## What we checked

- 979 tests of the server and 286 of the client. None uses the internet or a real model.
- Seven flows in a real browser with the real server: signing in, a task with the keyboard only, an assistant and its run,
  a backend that stops and comes back, typing while other work goes on, the menu on a phone, and all screens with axe in three looks.
- 14 window sizes from 280 to 2560 px, for all screens. Nothing sticks out. At 320 px and below, some long titles are
  shortened.
- Lighthouse for the new screens: performance 94 and 99 on a phone and 100 on a desktop, and 100 for accessibility, best
  practices and SEO.
- 10,000 entries in the audit log: 16.6 ms for a usual picture while scrolling, and never more than 26 rows drawn.
- Typing and clicking while a reply and two imports are under way: the slowest answer took 80 and 144 ms in two runs. The
  limit is 200 ms.
- The first download is 161 kB of the 350 kB that we allow, and the largest screen adds 13 kB of 60.
- All eight drills, from the project and from the installed package. The README lists the times.
- The package in an empty environment: setup, drills, start, and the screens.
- What the server connects to while the flows run: only this computer. Details are in the
  [security report](security-report.md).
- **Not checked:** the quality test with a real language model. `baseline.json` says so, and there are no scores yet. The
  automatic checks have also not yet run on GitHub.

## Where we differ from the design

- **Menu:** below 1024 px, a button with three lines opens the whole menu. The design shows a bar with icons there.
- **Cost chart:** it shows the sum of the month day by day, with the forecast as a band and the budget as a line. The
  question is whether the month stays within the budget, and single days do not show that.
- **Picture for an unknown run:** the one of an empty search, because `ill-not-found.svg` is not there.

## Known limits

- **30 questions are few.** They find large differences. Small ones often end as "not sure yet".
- **The grades that test the judge** were set while Lumi was built. Read the 12 answers in `cases.json` once, and
  change a grade if you see it differently.
- **The judge is the same model** that answers. It can like its own style. The fixed checks do not depend on it.
- **Daily copies are on the same disk.** They help against damage, not against a lost computer. For that, keep an export on
  another disk.
- **The practice copies in the drills are small.** With much data, reading back takes longer.
- **Crash reports go nowhere** unless somebody has a service for them and enters its address.
- **Not built:** container, changes without a connection, a second language, and a window of its own.
- Going back to the previous release loses the quality tests and own test questions.

## Demonstration

1. Run `python -m app start`. The browser opens, already signed in.
2. Make the window narrow. Press the button with three lines, choose a screen, and try `Escape` too.
3. **Monitoring:** look at the forecast. Move the slider "what if my budget were ...". It changes nothing until you save.
4. Choose a run in the list. Steps, times and costs appear, but nothing of what was written.
5. **Monitoring**, second tab: read the health of Lumi, and the crash reports exactly as they are kept.
6. With a key: choose "Test the judge", and then compare two wordings. The price is shown before the start.
7. Run `python -m app drill`. Lumi breaks a practice copy in eight ways, and shows how fast it recovers.
8. Change one word in `INSTRUCTIONS` in `services/assistants.py`, and run
   `python -m pytest tests/test_evaluation.py`. A test fails and says what to do. Take the word back.
9. **Settings:** choose the look with high contrast.
