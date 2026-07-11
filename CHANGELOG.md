# Changelog

All notable changes are recorded here. Versions follow Semantic Versioning.

## [1.3.0] - 2026-07-11

### Fixed

- Keep required-time estimates separate from actual available time and hard-deadline windows.
- Package every CLI command in built wheels instead of relying on the source checkout.
- Respect Git ignore rules when scanning repository task markers.
- Emit timezone-safe calendar timestamps and remove deprecated UTC handling.

### Added

- PPTX and XLSX context extraction, plus an explicit legacy DOC conversion warning.
- Measured planning runtime and strict planning budgets at or below 5%.
- Sanitized memory IDs, listing, deletion, retention, purge, and JSON export.
- Session validation before state files are read or written.
- Named Codex, Claude Code, Gemini CLI, and generic Agent Skills installers.
- Cross-platform Python and installer CI, community files, and release checks.

## [1.2.0] - 2026-06-20

- Added task inspection, feasibility scoring, checkpoint, resume, handoff, consolidated reports, and local memory.
- Added portable `SKILL.md` and `AGENTS.md` entrypoints.

## [1.0.0] - 2026-06-12

- Initial public Daily Work Planner skill.
