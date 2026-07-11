from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "daily-work-planner" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from classify_work_mode import classify_work_mode
from checkpoint_session import evaluate_checkpoint
from estimate_profile import build_profile
from feasibility_score import assess_feasibility
from extract_file_context import extract_context
from handoff_session import create_handoff
from inspect_tasks import estimate_goal_minutes, git_text_files, inspect_tasks
from make_ics import CalendarEvent, build_calendar, build_ics, resolve_timezone
from make_todo import parse_milestones, render_todo
from plan_day import PlanConfig, generate_plan, parse_optional_time, parse_time, planning_budget
from rank_files import rank_files
from report_writer import write_docx
from resume_session import build_resume_card
from session_state import create_session, save_session, transition, validate_session
from start_session import adaptive_buffer_from_logs, available_minutes_for
from task_memory import build_entry, export_entries, forget_entry, load_entries, remember
from validate_plan import validate_plan


class DailyWorkPlannerScriptTests(unittest.TestCase):
    def test_deadline_window_is_not_replaced_by_required_estimate(self) -> None:
        start = parse_time("09:00")
        deadline = parse_optional_time("10:00", start)
        minutes, source, limited = available_minutes_for(None, start, deadline, 225)
        self.assertEqual(minutes, 60)
        self.assertEqual(source, "hard deadline window")
        self.assertTrue(limited)

    def test_user_minutes_are_capped_by_earlier_deadline(self) -> None:
        start = parse_time("09:00")
        deadline = parse_optional_time("10:00", start)
        minutes, _, limited = available_minutes_for(180, start, deadline, 225)
        self.assertEqual(minutes, 60)
        self.assertTrue(limited)

    def test_planning_budget_is_strictly_at_most_five_percent(self) -> None:
        for minutes in (5, 10, 60, 90, 240, 480, 900):
            self.assertLessEqual(planning_budget(minutes), minutes * 0.05)

    def test_classify_code_mode(self) -> None:
        result = classify_work_mode("Fix the login bug and run tests", ["src/auth.py"])
        self.assertEqual(result.mode, "code")
        self.assertGreater(result.confidence, 0.5)

    def test_classify_additional_modes(self) -> None:
        self.assertEqual(classify_work_mode("Prepare meeting agenda and follow-up list", []).mode, "meeting")
        self.assertEqual(classify_work_mode("Screen citations for literature review", ["refs.bib"]).mode, "literature")
        self.assertEqual(classify_work_mode("Translate and polish this Chinese abstract", []).mode, "translation")

    def test_plan_validates_core_requirements(self) -> None:
        plan = generate_plan(
            PlanConfig(
                start=parse_time("14:00"),
                minutes=240,
                goal="Read two papers and draft an outline",
                mode="reading",
            )
        )
        checks = validate_plan(plan, available_minutes=240)
        self.assertTrue(all(check.passed for check in checks), checks)

    def test_plan_does_not_stretch_short_session_to_later_deadline(self) -> None:
        start = parse_time("09:00")
        plan = generate_plan(
            PlanConfig(
                start=start,
                minutes=60,
                goal="Draft report",
                mode="writing",
                hard_deadline=parse_optional_time("12:00", start),
            )
        )
        self.assertIn("- Session end: 10:00", plan)
        self.assertIn("- Hard deadline: 12:00", plan)

    def test_ics_alarm_block(self) -> None:
        ics = build_ics(
            "Test",
            datetime(2026, 6, 15, 9, 0),
            datetime(2026, 6, 15, 10, 0),
            "Description",
            alarm_minutes=10,
        )
        self.assertIn("BEGIN:VALARM", ics)
        self.assertIn("TRIGGER:-PT10M", ics)

    def test_todo_from_plan_table(self) -> None:
        plan = "\n".join(
            [
                "| Time | Task | Deliverable | Acceptance criteria |",
                "|---|---|---|---|",
                "| 09:00-09:30 | Scan files | priority map | main files known |",
            ]
        )
        todo = render_todo(parse_milestones(plan))
        self.assertIn("[ ] 09:00-09:30 Scan files -> priority map", todo)

    def test_extract_text_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.md"
            path.write_text("# Heading\n\nImportant planning notes.", encoding="utf-8")
            context = extract_context(path, max_chars=200)
            self.assertEqual(context.title, "notes")
            self.assertIn("# Heading", context.headings)
            self.assertIn("Important planning notes", context.sample)

    def test_extract_pptx_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "deck.pptx"
            slide = """<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><a:t>Core result</a:t><a:t>Evidence</a:t></p:cSld></p:sld>"""
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("ppt/slides/slide1.xml", slide)
            context = extract_context(path, max_chars=200)
            self.assertEqual(context.slide_count, 1)
            self.assertIn("Core result", context.sample)

    def test_extract_xlsx_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.xlsx"
            workbook = """<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets><sheet name="Summary" sheetId="1"/></sheets></workbook>"""
            sheet = """<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Metric</t></is></c><c r="B1"><v>42</v></c></row></sheetData></worksheet>"""
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("xl/workbook.xml", workbook)
                archive.writestr("xl/worksheets/sheet1.xml", sheet)
            context = extract_context(path, max_chars=200)
            self.assertEqual(context.sheet_count, 1)
            self.assertIn("Metric", context.sample)

    def test_rank_files_prioritizes_goal_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "final-report.docx"
            notes = Path(tmp) / "random.txt"
            report.write_text("report placeholder", encoding="utf-8")
            notes.write_text("unrelated", encoding="utf-8")
            ranked = rank_files("Revise final report", [str(report), str(notes)], mode="revision")
            self.assertEqual(Path(ranked[0].path).name, "final-report.docx")
            self.assertIn(ranked[0].priority, {"A", "B"})

    def test_estimate_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "review.md"
            log.write_text(
                "\n".join(
                    [
                        "# Work Session Review Log",
                        "",
                        "## 2026-06-15",
                        "",
                        "- Goal: Read papers",
                        "- Work mode: reading",
                        "- Planned minutes: 100",
                        "- Actual minutes: 130",
                    ]
                ),
                encoding="utf-8",
            )
            stats = build_profile([str(log)])
            self.assertEqual(stats[0].mode, "reading")
            self.assertEqual(stats[0].average_delta_minutes, 30)

    def test_adaptive_buffer_from_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "review.md"
            log.write_text(
                "\n".join(
                    [
                        "# Work Session Review Log",
                        "",
                        "## 2026-06-15",
                        "",
                        "- Goal: Build slides",
                        "- Work mode: ppt",
                        "- Planned minutes: 100",
                        "- Actual minutes: 140",
                    ]
                ),
                encoding="utf-8",
            )
            result = adaptive_buffer_from_logs("ppt", [str(log)])
            self.assertEqual(result["extra_percent"], 10)
            self.assertIn("over plan", result["reason"])

    def test_session_state_transition(self) -> None:
        session = create_session(
            goal="Draft outline",
            mode="writing",
            start="09:00",
            hard_deadline="11:00",
            planned_minutes=120,
            files=["draft.docx"],
        )
        updated = transition(session, "started", "Started work.")
        self.assertEqual(updated["state"], "started")
        self.assertEqual(updated["events"][-1]["note"], "Started work.")

    def test_session_validation_rejects_missing_fields(self) -> None:
        with self.assertRaisesRegex(ValueError, "missing required field"):
            validate_session({"state": "planned"})

    def test_write_docx_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.docx"
            write_docx(path, "# Title\n\nBody text", "Test Report")
            self.assertTrue(path.exists())
            self.assertGreater(path.stat().st_size, 500)

    def test_inspect_tasks_finds_markers_and_estimates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "tasks.md"
            path.write_text("- [ ] Update README\n\nTODO: run tests\n", encoding="utf-8")
            result = inspect_tasks(repo=root, goal="Finish repo cleanup", speed="normal", memory_dir=root / ".memory")
            self.assertGreaterEqual(len(result.tasks), 2)
            self.assertGreater(result.estimated_total_minutes, 0)

    def test_window_note_does_not_scan_repo_unless_requested(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tasks.md").write_text("TODO: hidden repo task", encoding="utf-8")
            result = inspect_tasks(
                repo=root,
                window_note="Draft the outline",
                goal="Prepare a talk",
                scan_repo=False,
                memory_dir=root / ".memory",
            )
            self.assertEqual(len(result.tasks), 1)
            self.assertEqual(result.tasks[0].source, "current-window")

    def test_estimate_goal_minutes_uses_speed(self) -> None:
        fast = estimate_goal_minutes("Fix bug and run tests", mode="code", speed="fast")
        slow = estimate_goal_minutes("Fix bug and run tests", mode="code", speed="slow")
        self.assertLess(fast, slow)

    def test_task_memory_writes_private_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            memory_dir = Path(tmp) / ".daily-work-planner"
            entry = build_entry(
                goal="Finish coding task",
                mode="code",
                completed=["Implemented task inspection"],
                planned_minutes=100,
                actual_minutes=130,
                habit=["Code tasks need extra verification"],
            )
            _, markdown = remember(memory_dir, entry)
            self.assertTrue(markdown.exists())
            entries = load_entries(memory_dir)
            self.assertEqual(entries[0]["speed_signal"], "slower-than-plan")

    def test_task_memory_redacts_exports_and_forgets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            memory_dir = Path(tmp) / ".daily-work-planner"
            entry = build_entry(
                goal="Email person@example.com with api_key=abc123",
                mode="admin",
                completed=["Sent password=hunter2"],
            )
            remember(memory_dir, entry)
            stored = load_entries(memory_dir)[0]
            self.assertNotIn("abc123", stored["goal"])
            self.assertNotIn("person@example.com", stored["goal"])
            exported = export_entries(memory_dir, Path(tmp) / "memory.json")
            self.assertTrue(exported.exists())
            self.assertTrue(forget_entry(memory_dir, stored["id"]))
            self.assertEqual(load_entries(memory_dir), [])

    def test_feasibility_recommends_minimum_when_time_is_short(self) -> None:
        result = assess_feasibility(
            goal="Finish final report",
            available_minutes=70,
            estimated_minutes=140,
            mode="writing",
        )
        self.assertEqual(result.recommended_scope, "minimum")
        self.assertEqual(result.level, "low")

    def test_checkpoint_detects_delay(self) -> None:
        session = create_session(
            goal="Finish cleanup",
            mode="code",
            start="09:00",
            hard_deadline="11:00",
            planned_minutes=120,
            files=[],
        )
        result = evaluate_checkpoint(
            session,
            now="10:00",
            done=["README"],
            remaining=["tests", "commit", "docs"],
        )
        self.assertEqual(result.state, "delayed")
        self.assertEqual(result.delay_level, "moderate")

    def test_resume_card_uses_latest_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.json"
            session = create_session(
                goal="Finish cleanup",
                mode="code",
                start="09:00",
                hard_deadline="11:00",
                planned_minutes=120,
                files=[],
            )
            checkpointed = transition(
                session,
                "checkpoint",
                "Checkpoint recorded.",
                {"done": ["README"], "remaining": ["tests"], "actual_progress": 0.5},
            )
            save_session(path, checkpointed)
            card = build_resume_card(path, Path(tmp) / ".memory")
            self.assertEqual(card.remaining, ["tests"])
            self.assertIn("tests", card.next_action)

    def test_handoff_writes_file_and_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session_path = Path(tmp) / "session.json"
            memory_dir = Path(tmp) / ".daily-work-planner"
            session = create_session(
                goal="Finish cleanup",
                mode="code",
                start="09:00",
                hard_deadline="11:00",
                planned_minutes=120,
                files=[],
            )
            save_session(session_path, session)
            output = create_handoff(
                session_path,
                completed=["Implemented handoff"],
                remaining=["Publish tag"],
                actual_minutes=130,
                output=Path(tmp) / "handoff.md",
                write_memory=True,
                memory_dir=memory_dir,
                habits=["Release work needs final verification"],
            )
            self.assertTrue(output.exists())
            self.assertTrue((memory_dir / "MEMORY.md").exists())

    def test_multi_event_ics_uses_utc_for_aware_times(self) -> None:
        self.assertEqual(resolve_timezone("UTC"), timezone.utc)
        start = datetime(2026, 7, 11, 9, 0, tzinfo=timezone.utc)
        content = build_calendar(
            [
                CalendarEvent("Session", start, start + timedelta(hours=1)),
                CalendarEvent("Milestone", start, start + timedelta(minutes=20)),
            ]
        )
        self.assertEqual(content.count("BEGIN:VEVENT"), 2)
        self.assertIn("DTSTART:20260711T090000Z", content)

    def test_git_file_listing_uses_git_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            keep = root / "keep.py"
            keep.write_text("TODO: keep", encoding="utf-8")
            with patch("inspect_tasks.subprocess.run") as run:
                run.return_value.returncode = 0
                run.return_value.stdout = b"keep.py\0ignored.log\0"
                files = git_text_files(root, 20)
            self.assertEqual(files, [keep])


if __name__ == "__main__":
    unittest.main()
