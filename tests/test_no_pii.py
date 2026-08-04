"""Fail if personal / live identity leaks into commit-eligible tree files.

Live site files (apps.yaml, secrets, config.site.json, …) stay gitignored;
this guard only scans paths that would be published with a normal git add.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

# Patterns that must never appear in trackable sources/docs/tests.
FORBIDDEN: list[tuple[str, str]] = [
    (r"oliver@statera\.de", "personal email"),
    (r"Oliver Schlecht", "personal name"),
    (r"oli Schlecht", "personal name"),
    (r"Eponaweg", "home street"),
    (r"0176[/ ]?21308021", "personal phone"),
    (r"notify\.oliver_schlecht", "personal notify entity"),
    (r"device_tracker\.oliphone", "personal device tracker"),
    (r"statera-api-client", "live OpenSky client id"),
    (r"overflight_monitor_oliver_test", "personal notify entity"),
    (r"#gernperdu", "personal footer tag"),
]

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

# Exact relative paths that are local-only (even if someone forgets gitignore).
SKIP_RELATIVE_FILES = {
    "appdaemon/apps.yaml",
    "appdaemon/secrets.yaml",
    "appdaemon/secrets.yaml.local",
    "appdaemon/apps/overflight_monitor/engine/config.json",
    "appdaemon/apps/overflight_monitor/engine/config.site.json",
    "appdaemon/apps/overflight_monitor/engine/email_texts.json",
    "appdaemon/apps/overflight_monitor/engine/email_texts.site.json",
    # This file lists the forbidden substrings; exclude from self-match.
    "tests/test_no_pii.py",
}

SCAN_SUFFIXES = {
    ".py",
    ".md",
    ".yaml",
    ".yml",
    ".json",
    ".txt",
    ".example",
    ".mdc",
    ".toml",
    ".cfg",
    ".ini",
    ".sh",
}


def _is_skipped(path: Path) -> bool:
    try:
        rel = path.relative_to(ROOT)
    except ValueError:
        return True
    if rel.as_posix() in SKIP_RELATIVE_FILES:
        return True
    for part in rel.parts:
        if part in SKIP_DIR_NAMES:
            return True
    if path.suffix.lower() in SCAN_SUFFIXES:
        return False
    if path.name in {"Dockerfile", "Makefile", "LICENSE", "DEPLOYED_VERSION"}:
        return False
    if path.name.endswith(".example"):
        return False
    return True


def _iter_scan_files() -> list[Path]:
    files: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if _is_skipped(path):
            continue
        files.append(path)
    return files


class NoPiiLeakTests(unittest.TestCase):
    def test_no_forbidden_personal_traces_in_trackable_files(self) -> None:
        compiled = [(re.compile(pat, re.IGNORECASE), label) for pat, label in FORBIDDEN]
        hits: list[str] = []
        for path in _iter_scan_files():
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            rel = path.relative_to(ROOT).as_posix()
            for cre, label in compiled:
                for match in cre.finditer(text):
                    line_no = text.count("\n", 0, match.start()) + 1
                    hits.append(f"{rel}:{line_no}: {label} ({match.group(0)!r})")
        self.assertEqual(
            hits,
            [],
            "Personal/live identity must not be commit-eligible:\n" + "\n".join(hits),
        )


if __name__ == "__main__":
    unittest.main()
