"""Repo hygiene: local-only paths must not re-enter the tracked tree."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class RepoHygieneTests(unittest.TestCase):
    def test_gitignore_excludes_cursor_dir(self) -> None:
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^\.cursor/")

    def test_cursor_rules_are_not_tracked(self) -> None:
        git_dir = ROOT / ".git"
        if not git_dir.exists():
            self.skipTest("no local git repository")
        result = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "--", ".cursor"],
            check=True,
            capture_output=True,
            text=True,
        )
        tracked = [line for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(
            tracked,
            [],
            ".cursor/ must stay local-only; tracked files:\n" + "\n".join(tracked),
        )

    def test_findings_header_matches_current_git_workspace(self) -> None:
        text = (ROOT / "code_review_findings.md").read_text(encoding="utf-8")
        # Stale claims that previously misled follow-up work.
        self.assertNotIn("kein `.git`-Verzeichnis", text)
        self.assertNotIn("`last_feedback` existiert nicht", text)
        self.assertIn("apographon/overflight-monitor", text)
        self.assertIn("sensor.overflight_monitor_last_feedback", text)


if __name__ == "__main__":
    unittest.main()
