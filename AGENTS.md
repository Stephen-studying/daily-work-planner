# Daily Work Planner Repository Instructions

This repository contains a portable work-session planning skill. The installable skill folder is `daily-work-planner/`.

When using this repository as an agent skill source:

- For Codex or OpenAI-compatible skill loaders, use `daily-work-planner/SKILL.md`.
- For Claude Code, install to `~/.claude/skills/daily-work-planner`.
- For Gemini CLI, install to `~/.gemini/skills/daily-work-planner` or the `.agents/skills` alias.
- For generic agents that read `AGENTS.md`, use `daily-work-planner/AGENTS.md`.
- For command-line use, install the package and run `python -m daily_work_planner --help`.

When modifying the repository:

- Keep `daily-work-planner/SKILL.md` as the Codex/OpenAI skill entrypoint.
- Keep `daily-work-planner/AGENTS.md` as the generic agent entrypoint.
- Keep scripts dependency-light and runnable with the Python standard library when possible.
- Treat `daily-work-planner/scripts/` as the canonical Python package source; do not create a duplicate CLI implementation.
- Run `python -B -m unittest discover -s tests` before committing.
- Do not commit generated `outputs/`, `.daily-work-planner/`, `work-session/`, `.ics`, logs, or review logs.
