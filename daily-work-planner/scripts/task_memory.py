#!/usr/bin/env python3
"""Local-first task memory for Daily Work Planner."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5


SCHEMA_VERSION = "1.1"
SECRET_PATTERN = re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret)\b\s*[:=]\s*\S+")
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def memory_paths(memory_dir: str | Path) -> tuple[Path, Path]:
    root = Path(memory_dir)
    return root / "memory.jsonl", root / "MEMORY.md"


def load_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_entries(memory_dir: str | Path) -> list[dict]:
    jsonl, _ = memory_paths(memory_dir)
    if not jsonl.exists():
        return []
    entries: list[dict] = []
    for line in jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entries.append(normalize_entry(json.loads(line)))
        except json.JSONDecodeError:
            continue
    return entries


def sanitize_text(value: str, max_chars: int) -> str:
    value = SECRET_PATTERN.sub(lambda match: f"{match.group(1)}=[redacted]", str(value))
    value = EMAIL_PATTERN.sub("[redacted-email]", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value if len(value) <= max_chars else value[:max_chars].rstrip() + "..."


def normalize_entry(entry: dict) -> dict:
    normalized = dict(entry)
    seed = json.dumps(entry, ensure_ascii=False, sort_keys=True)
    normalized.setdefault("schema_version", "1.0")
    normalized.setdefault("id", str(uuid5(NAMESPACE_URL, seed)))
    normalized["goal"] = sanitize_text(normalized.get("goal", ""), 240)
    normalized["completed"] = [sanitize_text(item, 240) for item in normalized.get("completed", []) if item]
    normalized["habit"] = [sanitize_text(item, 180) for item in normalized.get("habit", []) if item]
    normalized["note"] = sanitize_text(normalized.get("note", ""), 300)
    normalized["files"] = safe_file_names(normalized.get("files", []))
    normalized["project"] = sanitize_text(normalized.get("project", ""), 120)
    return normalized


def speed_signal(planned: int | None, actual: int | None) -> str:
    if not planned or not actual:
        return "unknown"
    ratio = actual / planned
    if ratio >= 1.25:
        return "slower-than-plan"
    if ratio <= 0.80:
        return "faster-than-plan"
    return "close-to-plan"


def safe_file_names(files: list[str]) -> list[str]:
    return [sanitize_text(Path(value).name, 160) for value in files]


def build_entry(
    goal: str,
    mode: str,
    completed: list[str],
    planned_minutes: int | None = None,
    actual_minutes: int | None = None,
    files: list[str] | None = None,
    habit: list[str] | None = None,
    note: str = "",
    project: str = "",
) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "id": str(uuid4()),
        "created_at": now_iso(),
        "goal": sanitize_text(goal, 240),
        "mode": mode or "mixed",
        "completed": [sanitize_text(item, 240) for item in completed if item],
        "planned_minutes": planned_minutes,
        "actual_minutes": actual_minutes,
        "speed_signal": speed_signal(planned_minutes, actual_minutes),
        "files": safe_file_names(files or []),
        "habit": [sanitize_text(item, 180) for item in (habit or []) if item],
        "note": sanitize_text(note, 300),
        "project": sanitize_text(project, 120),
    }


def entry_from_session(
    session_path: str | Path,
    completed: list[str],
    actual_minutes: int | None = None,
    habit: list[str] | None = None,
    note: str = "",
) -> dict:
    session = load_json(session_path)
    review = session.get("review") or {}
    actual = actual_minutes or review.get("actual_minutes")
    if isinstance(actual, str) and actual.isdigit():
        actual = int(actual)
    if not completed:
        completed = [event.get("note", "") for event in session.get("events", []) if event.get("state") in {"finished", "reviewed"}]
        completed = [item for item in completed if item]
    if not completed:
        completed = ["Session completed."]
    return build_entry(
        goal=session.get("goal", ""),
        mode=session.get("mode", "mixed"),
        completed=completed,
        planned_minutes=session.get("planned_minutes"),
        actual_minutes=actual if isinstance(actual, int) else None,
        files=session.get("files", []),
        habit=habit,
        note=note,
    )


def summarize_entries(entries: list[dict]) -> str:
    buckets = defaultdict(lambda: {"sessions": 0, "planned": 0, "actual": 0})
    habits: list[str] = []
    for entry in entries:
        mode = entry.get("mode") or "mixed"
        planned = entry.get("planned_minutes")
        actual = entry.get("actual_minutes")
        bucket = buckets[mode]
        bucket["sessions"] += 1
        if isinstance(planned, int):
            bucket["planned"] += planned
        if isinstance(actual, int):
            bucket["actual"] += actual
        habits.extend(str(item) for item in entry.get("habit", []) if item)

    lines = [
        "# Daily Work Planner Memory",
        "",
        "Local-first task memory. Keep this file private unless the user explicitly wants to share it.",
        "",
        "## Usage Profile",
        "",
        "| Mode | Sessions | Planned | Actual | Signal |",
        "|---|---:|---:|---:|---|",
    ]
    if not buckets:
        lines.append("| none | 0 | 0 | 0 | Add completed sessions first. |")
    else:
        for mode, bucket in sorted(buckets.items()):
            planned = bucket["planned"]
            actual = bucket["actual"]
            if planned and actual >= planned * 1.2:
                signal = "increase estimates or buffer"
            elif planned and actual <= planned * 0.8:
                signal = "estimates may be conservative"
            else:
                signal = "close to plan"
            lines.append(f"| {mode} | {bucket['sessions']} | {planned} | {actual} | {signal} |")

    lines.extend(["", "## Habit Notes", ""])
    if habits:
        for habit in sorted(set(habits)):
            lines.append(f"- {habit}")
    else:
        lines.append("- No explicit habit notes yet.")

    lines.extend(["", "## Recent Sessions", ""])
    for entry in entries[-10:][::-1]:
        completed = "; ".join(entry.get("completed", [])) or "completed"
        lines.append(
            f"- id={entry.get('id')} | {entry.get('created_at')} | {entry.get('mode')} | {entry.get('goal')} | "
            f"planned={entry.get('planned_minutes')} actual={entry.get('actual_minutes')} | {completed}"
        )
    return "\n".join(lines) + "\n"


def write_entries(memory_dir: str | Path, entries: list[dict]) -> tuple[Path, Path]:
    jsonl, markdown = memory_paths(memory_dir)
    jsonl.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries)
    jsonl.write_text(content, encoding="utf-8")
    markdown.write_text(summarize_entries(entries), encoding="utf-8")
    return jsonl, markdown


def remember(memory_dir: str | Path, entry: dict) -> tuple[Path, Path]:
    entries = load_entries(memory_dir)
    entries.append(entry)
    return write_entries(memory_dir, entries)


def forget_entry(memory_dir: str | Path, entry_id: str) -> bool:
    entries = load_entries(memory_dir)
    kept = [entry for entry in entries if entry.get("id") != entry_id]
    write_entries(memory_dir, kept)
    return len(kept) != len(entries)


def purge_before(memory_dir: str | Path, before: datetime) -> int:
    entries = load_entries(memory_dir)
    kept: list[dict] = []
    for entry in entries:
        try:
            created = datetime.fromisoformat(str(entry.get("created_at", "")))
        except ValueError:
            kept.append(entry)
            continue
        if created >= before:
            kept.append(entry)
    write_entries(memory_dir, kept)
    return len(entries) - len(kept)


def export_entries(memory_dir: str | Path, output: str | Path) -> Path:
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(load_entries(memory_dir), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Record local Daily Work Planner task memory.")
    parser.add_argument("--memory-dir", default=".daily-work-planner")
    parser.add_argument("--session", help="Optional session.json to summarize.")
    parser.add_argument("--goal", default="")
    parser.add_argument("--mode", default="mixed")
    parser.add_argument("--planned-minutes", type=int)
    parser.add_argument("--actual-minutes", type=int)
    parser.add_argument("--completed", action="append", default=[])
    parser.add_argument("--habit", action="append", default=[])
    parser.add_argument("--note", default="")
    parser.add_argument("--project", default="")
    parser.add_argument("--retain-days", type=int, help="After recording, remove entries older than this many days.")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--list", action="store_true", help="Print the private memory summary without adding an entry.")
    actions.add_argument("--forget-id", help="Delete one memory entry by ID.")
    actions.add_argument("--purge-before", help="Delete entries created before YYYY-MM-DD.")
    actions.add_argument("--export", help="Export sanitized entries as JSON.")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args()

    if args.retain_days is not None and args.retain_days < 1:
        parser.error("--retain-days must be at least 1")

    if args.list:
        print(summarize_entries(load_entries(args.memory_dir)), end="")
        return
    if args.forget_id:
        removed = forget_entry(args.memory_dir, args.forget_id)
        print("removed" if removed else "not found")
        return
    if args.purge_before:
        removed = purge_before(args.memory_dir, datetime.fromisoformat(args.purge_before))
        print(f"removed {removed}")
        return
    if args.export:
        print(export_entries(args.memory_dir, args.export))
        return

    if args.session:
        entry = entry_from_session(args.session, args.completed, args.actual_minutes, args.habit, args.note)
    else:
        entry = build_entry(
            goal=args.goal,
            mode=args.mode,
            completed=args.completed or ["Task completed."],
            planned_minutes=args.planned_minutes,
            actual_minutes=args.actual_minutes,
            files=args.files,
            habit=args.habit,
            note=args.note,
            project=args.project,
        )
    _, markdown = remember(args.memory_dir, entry)
    if args.retain_days is not None:
        purge_before(args.memory_dir, datetime.now() - timedelta(days=args.retain_days))
    print(str(markdown))


if __name__ == "__main__":
    main()
