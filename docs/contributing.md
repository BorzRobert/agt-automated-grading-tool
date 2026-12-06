# Contributing

## Branch and commit conventions

| Item | Format | Example |
| --- | --- | --- |
| Branch name | `AGT-<id>-<message>` (id is a number; message is lowercase letters, digits and hyphens) | `AGT-21-login-page` |
| Commit message | `AGT-<id> <message>` | `AGT-21 Added login page` |
| Pull request title | `AGT-<id> <message>` (used as the commit message when squash-merging) | `AGT-21 Added login page` |

- `main` is the only branch exempt from the branch naming rule.
- Merge, revert, `fixup!` and `squash!` commits are exempt from the commit message rule.
- Every commit on a pull request must follow the format. To fix a wrong message, use `git commit --amend` (last commit) or `git rebase -i` (older commits), then force-push your branch.
- To rename a branch: `git branch -m AGT-21-login-page`.

## Enabling the local checks

The rules are enforced by Git hooks in [`.githooks/`](../.githooks). Enable them once per clone:

```bash
git config core.hooksPath .githooks
```

- `pre-commit` and `pre-push` reject branches that do not match the branch format.
- `commit-msg` rejects commit messages that do not match the commit format.

The same rules are checked on every pull request by the `naming / check` GitHub Actions workflow ([`.github/workflows/naming.yml`](../.github/workflows/naming.yml)). Skipping the local hooks with `--no-verify` will not get around it: the pull request cannot be merged until the check passes.

## Automated tests (CI)

The `ci` workflow ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)) runs on every pull request and on every push to `main`:

| Job | What it runs |
| --- | --- |
| `server` | Python 3.11, `pip install -r requirements-dev.txt`, `pytest -v -m "not manual_dataset"` (test results are uploaded as an artifact when it fails) |
| `frontend` | Node 22, `npm ci`, `npm run lint`, `npm run build` (type-check + build), `npm test` |
| `ci` | Aggregates the two jobs above into a single status check |

Run the same commands locally before pushing; see [Development](development.md#running-the-checks-locally). The workflow has no path filters, so the checks are always reported and never stay "pending".

The GitHub Pages deployment also runs lint and the frontend tests before building, so a broken frontend is not deployed.

**Repository setting (manual, admin only):** in *Settings → Branches → Branch protection rules* for `main`, enable *Require status checks to pass before merging* and select `ci` and `naming / check`.
