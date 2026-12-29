import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "daily-work-planner" / "scripts"


class CalendarCliTests(unittest.TestCase):
    def test_both_writers_use_one_crlf(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            commands = [
                ("make_ics.py", "--title", "review", "--start", "2026-01-02T09:00",
                 "--end", "2026-01-02T10:00", "--output", str(out / "event.ics")),
                ("start_session.py", "--goal", "review", "--start", "09:00",
                 "--hard-deadline", "10:00", "--output-dir", str(out)),
            ]
            for script, *args in commands:
                subprocess.run([sys.executable, str(SCRIPTS / script), *args, "--timezone", "UTC"],
                               cwd=out, check=True, capture_output=True)
            for name in ("event.ics", "session.ics"):
                data = (out / name).read_bytes()
                self.assertTrue(data.startswith(b"BEGIN:VCALENDAR\r\n"))
                self.assertTrue(data.endswith(b"END:VCALENDAR\r\n"))
                self.assertNotRegex(data.replace(b"\r\n", b""), rb"[\r\n]")

    def test_documented_subcommands_and_options(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for line in text.splitlines():
            if not line.startswith("python -m daily_work_planner "):
                continue
            args = line.split()[3:]
            if args[0].startswith("-"):
                continue
            command = args[:2] if args[0] == "session" else args[:1]
            with self.subTest(command=command):
                result = subprocess.run(
                    [sys.executable, "-m", "scripts", *command, "--help"],
                    cwd=SCRIPTS.parent, capture_output=True, check=True,
                )
                for flag in re.findall(r"(?<!\S)--[^\s=]+", line):
                    self.assertIn(flag.encode(), result.stdout)
