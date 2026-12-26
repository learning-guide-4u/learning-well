# Development guide

## Server structure

| Folder in `server/app` | Purpose |
|---|---|
| `api/v1` | HTTP routes only, no application rules |
| `core` | Settings, logging, observability, errors |
| `models` | Database tables |
| `repositories` | Database reads and writes |
| `schemas` | Request and response shapes |
| `services` | Application rules |

Calls go one way: `api` to `services` to `repositories` to `models`. Folders for jobs, the LLM
gateway, agents, knowledge, safety and workflows are added in the milestone that needs them.

## Client structure

The components follow atomic design.

| Folder in `client/src` | Purpose | Example |
|---|---|---|
| `components/atoms` | Smallest parts | Button, Icon, Badge |
| `components/molecules` | A few atoms working together | SearchBar, FormField |
| `components/organisms` | Complete sections | Sidebar, TaskList |
| `components/templates` | Page layouts without data | AppShell |
| `pages` | Templates filled with real data | TasksPage |
| `api` | All backend calls | |
| `app` | Root component, routing and providers | |
| `store` | Redux store | |
| `hooks`, `utils`, `types` | Shared code | |
| `styles`, `assets` | Design tokens, icons and images | |

A component may only import from levels below it. Atoms, molecules, organisms and templates get
data through props. Only pages connect to the API or the store.

## Git workflow

| Branch | Purpose |
|---|---|
| `main` | Completed milestones only, each with a tag such as `m1` |
| `dev` | Finished features for the current milestone |
| `feat/...` | One feature, created from `dev` |

1. Create a branch from `dev`, such as `feat/m1-settings`.
2. Make small commits, each with one purpose.
3. Run the checks, then merge the branch into `dev` with `--no-ff` and delete it.
4. When a milestone is complete and all checks pass on `dev`, merge `dev` into `main` with `--no-ff`
   and tag it.

After changing tracked files, run `python scripts/verify.py --update` and commit `scripts/files.txt`.

Branch prefixes are `feat/`, `fix/`, `docs/`, `test/` and `chore/`.

Commit messages follow `type(scope): summary`, such as `feat(server): add layered settings`.

Never commit `.env`, keys, tokens, databases, logs or personal data.
