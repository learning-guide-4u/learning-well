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

`main` always works. Nothing is committed to it directly.

1. Create a branch from `main`, such as `feat/m1-settings`.
2. Make small commits, each with one purpose and passing checks.
3. Run `python scripts/verify.py --update` after staging, then commit `scripts/files.txt`.
4. Push the branch, open a pull request, review it and merge with a merge commit.
5. Delete the branch.
6. When a milestone is complete, tag `main`, such as `m1`.

Branch prefixes are `feat/`, `fix/`, `docs/`, `test/` and `chore/`.

Commit messages follow `type(scope): summary`, such as `feat(server): add layered settings`.

Never commit `.env`, keys, tokens, databases, logs or personal data.
