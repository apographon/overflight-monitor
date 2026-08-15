"""Repo hygiene: local-only paths and retired product slugs stay out."""

from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SKIP_DIR_NAMES = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "data",
    "ha-diagnostics",
    "docs",
    "git-docs",
    "overflight-monitor-source",
    ".cursor",
    "node_modules",
}

SCAN_SUFFIXES = {".py", ".md", ".yaml", ".yml", ".json", ".txt", ".example", ".mdc", ".sh"}


def _forbidden_patterns() -> list[tuple[re.Pattern[str], str]]:
    # Built from parts so this file itself does not contain the retired slug.
    retired_slug = "poing" + "-air"
    brand = "Poing" + "Air"
    brand_hyphen = "Poing" + "-Air"
    return [
        (re.compile(re.escape(retired_slug)), "retired dashboard URL/slug"),
        (re.compile(re.escape(brand)), "retired product branding"),
        (re.compile(re.escape(brand_hyphen)), "retired product branding"),
    ]


def _iter_files() -> list[Path]:
    out: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        try:
            rel = path.relative_to(ROOT)
        except ValueError:
            continue
        if any(part in SKIP_DIR_NAMES for part in rel.parts):
            continue
        if path.suffix.lower() not in SCAN_SUFFIXES and not path.name.endswith(".example"):
            continue
        out.append(path)
    return out


class RepoHygieneTests(unittest.TestCase):
    def test_gitignore_excludes_cursor_dir(self) -> None:
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^\.cursor/")

    def test_cursor_rules_are_not_tracked(self) -> None:
        if not (ROOT / ".git").exists():
            self.skipTest("no local git repository")
        result = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "--", ".cursor"],
            check=True,
            capture_output=True,
            text=True,
        )
        tracked = [line for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(tracked, [], ".cursor/ must stay local-only:\n" + "\n".join(tracked))

    def test_findings_header_matches_current_git_workspace(self) -> None:
        text = (ROOT / "implementation-audit-todo.md").read_text(encoding="utf-8")
        self.assertNotIn("kein `.git`-Verzeichnis", text)
        self.assertNotIn("`last_feedback` existiert nicht", text)
        self.assertIn("apographon/overflight-monitor", text)
        self.assertIn("sensor.overflight_monitor_last_feedback", text)

    def test_no_retired_product_slug(self) -> None:
        hits: list[str] = []
        for path in _iter_files():
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            rel = path.relative_to(ROOT).as_posix()
            for cre, label in _forbidden_patterns():
                for m in cre.finditer(text):
                    line_no = text.count("\n", 0, m.start()) + 1
                    hits.append(f"{rel}:{line_no}: {label} ({m.group(0)!r})")
        self.assertEqual(hits, [], "Retired product slug still present:\n" + "\n".join(hits))

    def test_dashboard_mirror_filename(self) -> None:
        self.assertTrue((ROOT / "dashboard" / "overflight-monitor.yaml").is_file())
        self.assertFalse((ROOT / "dashboard" / ("poing" + "-air.yaml")).exists())


if __name__ == "__main__":
    unittest.main()
