#!/usr/bin/env python3
"""Create a complete Daily Work Planner session package."""

from __future__ import annotations

import argparse
import time
from datetime import datetime, timedelta
from pathlib import Path

from classify_work_mode import classify_work_mode
from estimate_profile import build_profile
from extract_file_context import expand_inputs, extract_context, render_markdown as render_context_markdown
from feasibility_score import assess_feasibility, render_markdown as render_feasibility_markdown
from inspect_tasks import estimate_goal_minutes, inspect_tasks, render_markdown as render_task_inspection_markdown
from make_ics import CalendarEvent, build_calendar, resolve_timezone, write_calendar
from make_todo import parse_milestones, render_todo
from plan_day import PlanConfig, generate_plan, parse_optional_time, parse_time, planning_budget
from rank_files import rank_files, render_markdown as render_rank_markdown
from report_writer import write_docx, write_txt
from session_state import create_session, save_session
from validate_plan import render_markdown as render_validation_markdown, validate_plan


def today_iso() -> str:
    return datetime.now().date().isoformat()


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def section(title: str, body: str) -> str:
    body = body.strip()
    lines = body.splitlines()
    if lines and lines[0].startswith("# "):
        body = "\n".join(lines[1:]).strip()
    return "\n".join([f"# {title}", "", body.strip(), ""])


def adaptive_buffer_from_logs(mode: str, log_paths: list[str]) -> dict:
    if not log_paths:
        return {"extra_percent": 0, "reason": "no profile logs supplied"}
    stats = build_profile(log_paths)
    normalized = mode.lower().replace(" mode", "").replace(" ", "-")
    for item in stats:
        if item.mode == normalized:
            ratio = item.average_delta_ratio
            if ratio > 0.20:
                return {
                    "extra_percent": 10,
                    "reason": f"history shows {mode} sessions run {ratio:.0%} over plan",
                }
            if ratio > 0.05:
                return {
                    "extra_percent": 5,
                    "reason": f"history shows {mode} sessions run {ratio:.0%} over plan",
                }
            return {"extra_percent": 0, "reason": f"history for {mode} is close to plan"}
    return {"extra_percent": 0, "reason": f"no matching history for {mode}"}


def available_minutes_for(
    user_minutes: int | None,
    start: datetime,
    hard_deadline: datetime | None,
    required_minutes: int,
) -> tuple[int, str, bool]:
    if user_minutes is not None and user_minutes <= 0:
        raise ValueError("--minutes must be greater than zero.")

    deadline_minutes = None
    if hard_deadline is not None:
        deadline_minutes = round((hard_deadline - start).total_seconds() / 60)
        if deadline_minutes <= 0:
            raise ValueError("Hard deadline must be after the session start.")

    if user_minutes is None:
        if deadline_minutes is not None:
            return deadline_minutes, "hard deadline window", True
        return required_minutes, "estimated required time", False

    if deadline_minutes is not None and deadline_minutes < user_minutes:
        return deadline_minutes, "user minutes capped by hard deadline", True
    return user_minutes, "user supplied --minutes", False


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a complete work-session package.")
    parser.add_argument("--goal", required=True)
    parser.add_argument("--start", required=True, help="Start time in HH:MM.")
    parser.add_argument("--minutes", type=int, help="Available work minutes. If omitted, estimate from goal, files, repo tasks, and history.")
    parser.add_argument("--hard-deadline", help="Hard deadline in HH:MM. Defaults to start + minutes.")
    parser.add_argument("--mode", default="auto")
    parser.add_argument("--risk", default="normal", choices=["normal", "high"])
    parser.add_argument("--speed", default="normal", choices=["fast", "normal", "slow"], help="User speed profile used when estimating missing minutes.")
    parser.add_argument("--date", default=today_iso(), help="Date for ICS events: YYYY-MM-DD.")
    parser.add_argument("--alarm-minutes", type=int, default=10)
    parser.add_argument("--timezone", default="local", help="IANA timezone, 'local', or 'floating' for calendar output.")
    parser.add_argument("--output-dir", default="work-session")
    parser.add_argument("--repo", default=".", help="Repository path to inspect when --scan-repo is used.")
    parser.add_argument("--scan-repo", action="store_true", help="Inspect local repo tasks from git status, TODO/FIXME markers, and Markdown checkboxes.")
    parser.add_argument("--window-note", default="", help="Text copied from the current work window or current user task.")
    parser.add_argument("--memory-dir", default=".daily-work-planner", help="Local task memory directory for timing habits.")
    parser.add_argument("--recursive", action="store_true")
    parser.add_argument("--max-files", type=int, default=30)
    parser.add_argument("--profile-log", action="append", default=[], help="Review log used to adapt buffer. Repeatable.")
    parser.add_argument("--split-files", action="store_true", help="Also write separate Markdown/todo helper files.")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args()
    planning_started = time.perf_counter()

    output_dir = Path(args.output_dir)
    start = parse_time(args.start)
    hard_deadline = parse_optional_time(args.hard_deadline, start)
    source_files = expand_inputs(args.files, args.recursive, args.max_files) if args.files else []
    mode = args.mode
    if mode == "auto":
        mode = classify_work_mode(args.goal, [str(path) for path in source_files]).mode
    adaptive_buffer = adaptive_buffer_from_logs(mode, args.profile_log)
    task_inspection = None
    if args.scan_repo or args.window_note:
        task_inspection = inspect_tasks(
            repo=args.repo,
            window_note=args.window_note,
            goal=args.goal,
            scan_repo=args.scan_repo,
            speed=args.speed,
            profile_logs=args.profile_log,
            memory_dir=args.memory_dir,
            max_files=max(args.max_files, 50),
        )

    if task_inspection and task_inspection.estimated_total_minutes:
        required_minutes = task_inspection.estimated_total_minutes
        estimated_source = "task inspection"
    else:
        required_minutes = estimate_goal_minutes(
            args.goal,
            mode=mode,
            file_count=len(source_files),
            speed=args.speed,
            profile_logs=args.profile_log,
            memory_dir=args.memory_dir,
        )
        estimated_source = "goal/files/history heuristic"

    available_minutes, availability_source, deadline_limited = available_minutes_for(
        args.minutes,
        start,
        hard_deadline,
        required_minutes,
    )
    hard_deadline_text = args.hard_deadline or (start + timedelta(minutes=available_minutes)).strftime("%H:%M")
    plan = generate_plan(
        PlanConfig(
            start=start,
            minutes=available_minutes,
            goal=args.goal,
            mode=mode,
            hard_deadline=hard_deadline,
            risk=args.risk,
            buffer_extra_percent=adaptive_buffer["extra_percent"],
            buffer_reason=adaptive_buffer["reason"],
        )
    )
    outputs: dict[str, str] = {}

    milestones = parse_milestones(plan)
    todo = render_todo(milestones)
    validation = render_validation_markdown(validate_plan(plan, available_minutes))
    feasibility = assess_feasibility(
        goal=args.goal,
        available_minutes=available_minutes,
        estimated_minutes=required_minutes,
        mode=mode,
        file_count=len(source_files),
        task_count=len(task_inspection.tasks) if task_inspection else 0,
        speed=args.speed,
        risk=args.risk,
    )
    file_context = ""
    file_priority = ""
    task_inspection_markdown = render_task_inspection_markdown(task_inspection) if task_inspection else ""
    review_template = "\n".join(
        [
            "# Work Session Review Log",
            "",
            f"## {args.date}",
            "",
            f"- Goal: {args.goal}",
            f"- Work mode: {mode}",
            f"- Planned minutes: {available_minutes}",
            "- Actual minutes:",
            "- Soft deadline met: yes/no",
            "- Hard deadline met: yes/no",
            "- Minimum deliverable completed: yes/no",
            "- Main delay reason:",
            "- Estimate adjustment for next time:",
            "",
        ]
    )

    if source_files:
        contexts = [extract_context(path, max_chars=1000) for path in source_files]
        file_context = render_context_markdown(contexts)
        ranked = rank_files(args.goal, [str(path) for path in source_files], mode=mode, recursive=False, max_files=args.max_files)
        file_priority = render_rank_markdown(ranked)

    budget_minutes = planning_budget(available_minutes)
    planning_elapsed_seconds = round(time.perf_counter() - planning_started, 3)
    report = "\n".join(
        [
            section("Session Summary", "\n".join([
                f"- Goal: {args.goal}",
                f"- Mode: {mode}",
                f"- Start: {args.start}",
                f"- Available minutes: {available_minutes}",
                f"- Required-time estimate: {required_minutes}",
                f"- Availability source: {availability_source}",
                f"- Estimation source: {estimated_source}",
                f"- Deadline limited: {'yes' if deadline_limited else 'no'}",
                f"- Planning runtime: {planning_elapsed_seconds:.3f} sec / {budget_minutes:g} min budget",
                f"- Speed profile: {args.speed}",
                f"- Hard deadline: {hard_deadline_text}",
                f"- Adaptive buffer: +{adaptive_buffer['extra_percent']}% ({adaptive_buffer['reason']})",
            ])),
            section("Task Inspection", task_inspection_markdown or "Task inspection was not requested."),
            section("Feasibility", render_feasibility_markdown(feasibility)),
            section("Work Session Plan", plan),
            section("File Context", file_context or "No source files were provided."),
            section("File Priority", file_priority or "No source files were ranked."),
            section("Todo Checklist", todo),
            section("Plan Validation", validation),
            section("Review Template", review_template),
        ]
    )
    write_txt(output_dir / "work_session.txt", report)
    write_docx(output_dir / "work_session.docx", report, "Daily Work Planner Session")
    outputs["report_txt"] = "work_session.txt"
    outputs["report_docx"] = "work_session.docx"

    if args.split_files:
        write(output_dir / "session_plan.md", plan)
        outputs["session_plan"] = "session_plan.md"
        write(output_dir / "todo.txt", todo)
        outputs["todo"] = "todo.txt"
        write(output_dir / "plan_validation.md", validation)
        outputs["plan_validation"] = "plan_validation.md"
        if file_context:
            write(output_dir / "file_context.md", file_context)
            outputs["file_context"] = "file_context.md"
        if file_priority:
            write(output_dir / "file_priority.md", file_priority)
            outputs["file_priority"] = "file_priority.md"

    zone = resolve_timezone(args.timezone)
    start_dt = datetime.strptime(f"{args.date}T{args.start}", "%Y-%m-%dT%H:%M")
    if zone is not None:
        start_dt = start_dt.replace(tzinfo=zone)
    end_dt = start_dt + timedelta(minutes=available_minutes)
    calendar_events = [
        CalendarEvent(
            title=f"Work session: {args.goal[:60]}",
            start=start_dt,
            end=end_dt,
            description="Generated by Daily Work Planner. See work_session.txt or work_session.docx for milestones.",
            alarm_minutes=args.alarm_minutes,
        )
    ]
    for time_range, task, deliverable in milestones:
        milestone_start_text, milestone_end_text = time_range.split("-", 1)
        milestone_start = datetime.strptime(f"{args.date}T{milestone_start_text}", "%Y-%m-%dT%H:%M")
        milestone_end = datetime.strptime(f"{args.date}T{milestone_end_text}", "%Y-%m-%dT%H:%M")
        if zone is not None:
            milestone_start = milestone_start.replace(tzinfo=zone)
            milestone_end = milestone_end.replace(tzinfo=zone)
        if milestone_start < start_dt:
            milestone_start += timedelta(days=1)
        if milestone_end < milestone_start:
            milestone_end += timedelta(days=1)
        elif milestone_end == milestone_start:
            milestone_end += timedelta(minutes=1)
        calendar_events.append(
            CalendarEvent(
                title=f"Milestone: {task}",
                start=milestone_start,
                end=milestone_end,
                description=f"Deliverable: {deliverable}",
            )
        )
    ics = build_calendar(calendar_events)
    write_calendar(output_dir / "session.ics", ics)
    outputs["ics"] = "session.ics"
    session = create_session(
        goal=args.goal,
        mode=mode,
        start=args.start,
        hard_deadline=hard_deadline_text,
        planned_minutes=available_minutes,
        files=[str(path) for path in source_files],
        outputs=outputs,
        adaptive_buffer=adaptive_buffer,
        estimation={
            "estimated": args.minutes is None,
            "source": estimated_source,
            "speed": args.speed,
            "required_minutes": required_minutes,
            "available_minutes": available_minutes,
            "availability_source": availability_source,
            "deadline_limited": deadline_limited,
            "planning_budget_minutes": budget_minutes,
            "planning_elapsed_seconds": round(time.perf_counter() - planning_started, 3),
            "planning_within_budget": (time.perf_counter() - planning_started) <= budget_minutes * 60,
        },
        task_inspection={
            "open_tasks": len(task_inspection.tasks) if task_inspection else 0,
            "estimated_total_minutes": task_inspection.estimated_total_minutes if task_inspection else 0,
        },
        feasibility={
            "score": feasibility.score,
            "level": feasibility.level,
            "recommended_scope": feasibility.recommended_scope,
            "estimated_minutes": feasibility.estimated_minutes,
        },
    )
    save_session(output_dir / "session.json", session)
    print(str(output_dir))


if __name__ == "__main__":
    main()
