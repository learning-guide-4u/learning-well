# Development guide

## Server structure

| Folder in `server/app` | Purpose |
|---|---|
| `api/v1` | HTTP routes only, no application rules |
| `core` | Settings, logging, observability, errors |
| `migrations` | The numbered steps that change the database structure |
| `models` | Database tables |
| `repositories` | Database reads and writes |
| `schemas` | Request and response shapes |
| `services` | Application rules |

Calls go one way: `api` to `services` to `repositories` to `models`. The parts for knowledge, safety and
workflows are added in the milestone that needs them.

### Changing the database

The kinds of records are defined in `core/records.py`, and all of them share one table. A new field or a
new kind therefore needs no change to the database (see [shared terms](shared-terms.md)).

To change the structure itself, change `models/tables.py` and add the next file in `migrations`, such as
`step_0013_example.py`. Never edit a step that was released. When Lumi starts, it makes a backup and
runs the missing steps. A test checks that the steps and the tables agree. With the first step after a
release, set `PREVIOUS_RELEASE` in `core/database.py` to the last step of that release, because
`undo-upgrade` goes back to it.

### Working with language models

Every call to a model goes through `services/gateway.py`. Never use the library of a provider anywhere else, or
the call has no fallback and no cost.

- **A provider:** add a line to `PROVIDERS` in `core/providers.py`: its name, its address, the name of its key, and
  its language, `openai` or `anthropic`. If its keys have a form that no other company uses, add that to `KEY_FORMS`.
- **A model:** add a line to `MODELS` with its price, and change `PRICES_CHECKED` after you have checked them all.
- **A tool for an assistant:** write a method in `Toolbox` in `services/assistants.py` and add it to the
  assistants in `tools`. The model reads its description, so say when to use it. Change data only through the
  existing services, and use `_save_id`, so that a retry does nothing twice.
- **The instructions:** change `COMMON` or `INSTRUCTIONS` in the same file. The code that is saved with every
  call changes by itself.
- **Tests** use the invented models in `tests/fake_models.py`. A test must never call a real one.

### Working with documents

- **A kind of file:** add its ending to `KINDS` in `services/readers.py`, and a function that returns its passages with
  their places. Raise `UnreadableError` with a reason that the user understands.
- **The search:** after each change of the numbers in `services/retrieval.py`, change `METHOD` too. The quality
  screen then shows from which run on the new way counts. Run the question set before and after.
- **The index:** if its structure changes, raise its version in `repositories/index.py`. Lumi then builds it anew.
- **Before anything is shown,** ask `Retrieval.choice` or `Retrieval.allowed`. They leave out what Lumi may not use now.
- **Tests** use the folder from `tests/sample_documents.py`, and invented meanings in place of the real model.

### Working with assistants in steps

- **A new assistant** is a class with `build`, `result`, `lines` and `keep`, as `Recipe` in `services/runs.py` describes.
  Add it to the recipes in `main.py`, and its name to `RunKind`.
- **A step** is a function that gets what the steps before it made, and returns something that can be saved as JSON.
  Make it with `flow.node`: `needs` are results without which it cannot work, `uses` are those it takes if they are there.
- **What a step changes outside the run** must have an id that is always the same, because a step can run again after a
  crash. Do nothing outside if `flow.run.is_main` is false, but wait for `keep`.
- **Ask a model** only with `step.ask`. Put texts of other people between lines with `data`, and check everything that
  comes back.
- **The key of a step** is saved. If it is renamed, older runs cannot be resumed at it.

### Working with safety

- **What an assistant changes** goes through `Safety.carry_out` in `services/safety.py`, with an `Operation` that holds the exact
  change. Never call a service that saves something directly from a tool. A new kind of change also needs a case in
  `_perform`, which carries it out after an approval.
- **What an assistant reads** starts with `Safety.read` for a part of Lumi, or `sort_files` and `have_read` for files.
- **Texts that others wrote** pass `cut_orders` in `services/shield.py`. The results of tools do so by themselves.
- **Private details** are hidden in the gateway, for every call. A new kind of detail is a line in `_PATTERNS`. Add an example to
  `tests/test_shield.py`, and one of a normal sentence that must stay as it is.
- **A new place with data,** such as a file or a folder, must be added to `erase_files` in `services/leaving.py`, and to the export.
- **A new kind of action** is added to `Deed` and `RuleAction` in `core/rules.py`.

### Working with workflows and tools

- **A new action** is a line in `ACTIONS` in `core/workflows.py`, and a case in `services/workflows.py`: in `_act` if it changes
  something, in `_read` if not. The builder and the check know it by themselves, because they ask the server.
- **A new kind of step** is a class in `core/records.py`. It also needs a method in `_Flow`, a sentence in `name_step`,
  and in the client a line in `STEP_KINDS`, a case in `newStep` and fields in `StepPanel.tsx`.
- **What a step makes** must have an id made from the run and the key of the step, so that it happens once.
- **A new kind of trigger** goes into `Triggers._find`. Return what was seen and the reasons that are new. The first look
  only remembers, and starts nothing.
- **The format of `plugin.json`** is described in the [README](../README.md#one-box-your-own-assistants-and-tools). The input
  is a JSON schema of the type `object`.
- **Tests** never wait for the clock. Call `triggers.look` with the time that you need.

### Adding a kind of job

1. Write an async function that takes the job and a `report` function, and returns what came out in a few
   words. Call `await report(done, total, note)` between the steps. A cancelled job stops there.
2. Add it to `workers` in `main.py`. `is_quick` is only for work that takes a moment.
3. Raise `CannotWorkError` if another try is of no use. Any other error is tried again.
4. A job can run a second time after a crash. Give what it saves an id that is always the same, so that
   nothing is saved twice.

Work that needs the processor for longer than about 50 milliseconds at a time belongs in a thread, or in
the separate process as in `services/uploads.py`. Otherwise all other answers wait for it.

### Changing the API

Scripts that other people wrote use the API, so a version never changes in a way that breaks them.

| Change | New version? |
|---|---|
| A new route, a new optional field in a request, a new field in an answer, a new error code | No |
| A field or route is removed or renamed, or its type or meaning changes | Yes |
| A field becomes required, or a value that was accepted is refused | Yes |

Programs that use the API should therefore ignore fields and codes that they do not know.

To make a new version:

1. Add `api/v2` with only the routes that change. Both versions use the same `services`, so the rules
   stay in one place.
2. In `VERSIONS` in `api/protection.py`, add `v2`. Give `v1` its `replaced_by`, `replaced_on` and
   `ends_on`. Lumi does not start if that is less than six months.
3. Each answer of `v1` now has the headers `Deprecation`, `Sunset` and `Link`, which name the last day
   and the new version. From that day, `v1` answers `410 version_ended`.
4. Remove the code of `v1` in a later release.

## Client structure

The components follow atomic design.

| Folder in `client/src` | Purpose | Example |
|---|---|---|
| `components/atoms` | Smallest parts | Button, Icon, Pill |
| `components/molecules` | A few atoms working together | SearchBox, FormField |
| `components/organisms` | Complete sections | NavRail, TaskTable |
| `components/templates` | Page layouts without data | AppShell |
| `pages` | Templates filled with real data | TasksPage |
| `api` | All backend calls | |
| `app` | Root component, routing and providers | |
| `store` | Redux store | |
| `hooks`, `utils`, `types` | Shared code | |
| `styles`, `assets` | Design tokens, icons and images | |

Each component has its own folder with its code and its styles, such as `Button/Button.tsx` and
`Button/Button.module.scss`.

A component may only import from levels below it. Atoms, molecules, organisms and templates get
data through props. Only pages connect to the API or the store.

### Rules

- **Backend calls:** only `api/request.ts` sends requests. Add new calls to `api/lumiApi.ts`,
  to `api/workApi.ts` for chats, jobs, reminders and uploads, to `api/modelsApi.ts` for models and costs, to
  `api/documentsApi.ts` for documents, to `api/safetyApi.ts` for rules, approvals, the log and privacy, or to `api/workflowsApi.ts` for
  workflows, own assistants and tools. Each name may be used only once in all of them.
- **Changes of a workflow** are functions in `utils/workflows.ts` that return a new list. Never change a step in place, or undo
  shows the wrong state.
- **Text from a model:** show it only with `SafeMarkdown`, never as HTML.
- **Money:** show the amounts that the server sends, with `utils/money.ts`. Never add them up in the client.
- **Session:** read it only through `api/session.ts`. Never put it, or the API token, in the store, an
  address or a log.
- **Checks of input:** import `z` from `utils/schema.ts`, not from `zod`. It is smaller, and it follows
  the security policy of the page.
- **Saving:** use `saveWithRetry`, with one new save id for each save.
- **Icons and images:** use the files in `assets`, such as `<Icon name="calendar" />`. Do not paste
  SVG code into components.
- **Screen sizes:** use the shared rules in `styles/_screens.scss`. Check a new screen at 320, 768, 1280 and
  1920 px, and also at a height of 540 px, which is a small laptop with large text.
- **Colours, spacing and timing:** use the variables in `assets/tokens/tokens.css`.

If the client tests stop with "failed to find the runner", the terminal opened the folder with a
lower-case drive letter. Run `cd C:\` and then open the project folder again with a capital `C:`.

## Git workflow

| Branch | Purpose |
|---|---|
| `main` | Completed milestones only, each with a tag such as `m1` |
| `dev` | Finished features for the current milestone |
| `feat/...` | One milestone or feature, created from `dev` |

Small fixes to documents or settings may go directly on `dev`.

1. Create a branch from `dev`, such as `feat/m1-foundation`.
2. Make small commits, each with one purpose.
3. Run the checks, then merge the branch into `dev` with `--no-ff` and delete it.
4. When a milestone is complete and all checks pass on `dev`, merge `dev` into `main` with `--no-ff`
   and tag it.

Branch prefixes are `feat/`, `fix/`, `docs/`, `test/` and `chore/`.

Commit messages follow `type(scope): summary`, such as `feat(server): add layered settings`.

Never commit `.env`, keys, tokens, databases, logs or personal data.
