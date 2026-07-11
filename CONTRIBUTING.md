# Contributing

Contributions should keep Daily Work Planner local-first, execution-oriented, and portable across Agent Skills clients.

## Development Setup

```bash
git clone https://github.com/Stephen-studying/daily-work-planner.git
cd daily-work-planner
python -m pip install -e ".[dev,pdf]"
python -B -m unittest discover -s tests
```

The canonical CLI implementation lives in `daily-work-planner/scripts/`. The same files are bundled with the installable skill and packaged as the `daily_work_planner` Python package.

## Pull Requests

- Keep changes scoped and explain the user-visible behavior.
- Add or update tests for bug fixes and new deterministic behavior.
- Preserve the `SKILL.md` frontmatter contract and keep it under 500 lines.
- Do not commit generated sessions, private memory, logs, calendars, build folders, or local documents.
- Run the unit tests and an installed-package smoke test before submitting.

```bash
python -m pip wheel . --no-deps --wheel-dir dist
python -m pip install --force-reinstall dist/daily_work_planner-*.whl
python -m daily_work_planner --version
```
