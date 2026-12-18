# Contributing

Thanks for helping! Please read the [Code of Conduct](CODE_OF_CONDUCT.md) first. [AGENTS.md](AGENTS.md) has the technical details (commands, layout, rules) and applies to humans and AI agents alike.

## Workflow

1. Open an issue for anything bigger than a small fix, so we can agree on the approach.
2. Fork and create a branch from `master`.
3. Set up: `uv sync`.
4. Make a focused change. Keep it simple (KISS, YAGNI) and stay within scope (see "Scope" in [AGENTS.md](AGENTS.md)).
5. Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest`.
   For changes to `docs/`, the README, `SECURITY.md` or `CHANGELOG.md`, also run `uv run --group docs mkdocs build --strict` (or `mkdocs serve` to preview the docs site).
6. Open a pull request using the template. Start as Draft; mark Ready when checks are green.

## Pull request rules

- Every PR passes all three test layers (unit with stub, API/MCP with stub, integration with real Wilga) and reports the result in the description. Layers that do not exist yet are skipped; say so.
- A PR touching synthesis, concurrency, encoding or dependencies also runs `scripts/bench.py --quick` and pastes the result **with hardware details**.
- Never present claimed performance as measured. Do not call the project "official".

## Licensing

Contributions are accepted under the MIT License. Note that Wilga itself is non-commercial (see [NOTICE.md](NOTICE.md)).
