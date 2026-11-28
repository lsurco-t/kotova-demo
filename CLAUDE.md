# Rules for this project

Read PROJECT.md for what to build. These rules apply to all code.

## Code structure
- Functions do one thing, max ~30 lines. If longer, split it.
- Routes (main.py) only parse input, call a function, return a response. No business logic there.
- Business logic lives in pure functions: input in, result out, no DB, no HTTP, no global state.
- Reuse helpers instead of copying code. If the same logic appears twice, extract it.
- Files under 600 lines. Split by responsibility, not by size alone.
- Clear names: `find_replacement_candidates`, not `process` or `handle`.
- Type hints on all functions. Small dataclasses/models instead of loose dicts.
- No magic numbers: weekly hour limit, score weights and late threshold are named constants in one config place.

## Errors and edge cases
- Validate input at the edge (routes). Return clear messages, not stack traces.
- Handle the empty case explicitly (no candidates, no shifts).

## Tests
- Every rule in ranking.py has a test, including edge cases and the exceptions.
- Run `pytest` and `ruff check` before each commit. Show me the output.
- Tests must be readable: name says what is tested, e.g. `test_excludes_cleaner_over_weekly_limit`.

## Git
- Small commits, conventional commits (feat:, fix:, test:, docs:, refactor:).
- No secrets in the repo. Env vars only, with `.env.example`.

## Working with me
- Keep it simple. Prefer the plain solution over a clever one.
- Do not add libraries PROJECT.md does not ask for, unless needed for a stated requirement. Tell me why first.
- Do not add features that PROJECT.md does not ask for.
- Explain each non-obvious choice in 1-2 sentences.
- If a rule here conflicts with a task, tell me instead of silently breaking it.
