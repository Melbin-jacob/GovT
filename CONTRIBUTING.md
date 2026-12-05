# Contributing

Read `CLAUDE.md` first: it holds the project's conventions (OSCAL rules, policy-content
rules, tenancy, AI usage). Design decisions and their reasons are in `docs/decisions.md`.

## Set up

```bash
make setup
```

This installs the workspace (`uv sync --all-packages --frozen`) and enables the repository's
git hooks (`git config core.hooksPath .githooks`).

## The gate: nothing is pushed until it passes

`.githooks/pre-push` runs `make check` (ruff lint and format check, mypy strict, the
terminology check, the full test suite) before every `git push` and **blocks the push if anything fails**. The tests
need PostgreSQL: with `RULEBOOK_TEST_DATABASE_URL` (and the other `*_TEST_DATABASE_URL`
variables) unset, `make test` starts the Compose database.

Before pushing a change that touches more than code, also run what CI runs for it:

| Change | Also run |
|---|---|
| Helm charts or `deploy/` | `make chart-check` (helm lint, Kubernetes schemas); the kind test (`deploy/scripts/kind-e2e.sh`, `make demo-k8s`) if you can run Docker |
| A golden-set CSV or groups file | advance `SOURCE_DATE` in its settings file, then `make import-golden` (CI: `rulebook check-source-date`) |
| `data/golden/crosswalk-canada.csv` or a catalog | `uv run python scripts/crosswalk.py` and `scripts/framework_profiles.py` |
| Assessment prompts, retrieval or cases | `uv run python scripts/make_synthetic_recordings.py`, then `make accuracy` |
| UI strings or French catalog text | `uv run python scripts/fr_strings.py`; `make terminology` (an Official term translated differently fails; Likely/Verify variants are listed as warnings) |
| A route or a cross-tenant read | `docs/access-matrix.toml`, then `uv run python scripts/access_matrix.py` and `uv run python scripts/itsg33.py` |
| A claim's status | `docs/claims.toml`, then `uv run python scripts/claims.py` |
| UI strings, catalogs, terminology or `docs/itsg-33/controls.toml` | `uv run python scripts/handoff.py` (the handoff packs under `docs/handoff/`) |

`git push --no-verify` skips the hook. Use it only in an emergency, and say so in the pull
request.

## Commits and pull requests

Small commits with clear messages; never put model identifiers in commits or code. A pull
request reports the gate results and, where they apply, the CI runs, the kind results and
the claims table.
