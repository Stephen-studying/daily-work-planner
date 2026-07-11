from __future__ import annotations

import unittest
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "daily-work-planner" / "SKILL.md"


class SkillManifestTests(unittest.TestCase):
    def test_frontmatter_matches_agent_skills_constraints(self) -> None:
        text = SKILL.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        frontmatter = text.split("---", 2)[1]
        fields = {}
        for line in frontmatter.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key.strip()] = value.strip()
        self.assertEqual(set(fields), {"name", "description"})
        self.assertEqual(fields["name"], SKILL.parent.name)
        self.assertLessEqual(len(fields["name"]), 64)
        self.assertGreater(len(fields["description"]), 0)
        self.assertLessEqual(len(fields["description"]), 1024)
        self.assertLessEqual(len(text.splitlines()), 500)

    def test_release_version_is_consistent(self) -> None:
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        package = (ROOT / "daily-work-planner" / "scripts" / "__init__.py").read_text(encoding="utf-8")
        version = re.search(r'^version = "([^"]+)"', pyproject, re.MULTILINE).group(1)
        package_version = re.search(r'__version__ = "([^"]+)"', package).group(1)
        self.assertEqual(version, package_version)
        self.assertIn(f"version-{version}", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn(f"version-{version}", (ROOT / "README.zh-CN.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
