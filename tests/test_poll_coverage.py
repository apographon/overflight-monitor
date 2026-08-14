from __future__ import annotations

import importlib.util
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)
    spec = importlib.util.spec_from_file_location("tested_poll_coverage", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class PollCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def test_success_failure_downtime_and_reload(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            path = Path(raw_dir) / "coverage.json"
            tracker = self.engine.PollCoverageTracker(path, 15)
            start = datetime(2026, 8, 14, 10, 0, tzinfo=timezone.utc)
            tracker.record(self.engine.AdsbFetchResult("success", []), at=start)
            tracker.record(
                self.engine.AdsbFetchResult("error", [], "timeout"),
                at=start + timedelta(seconds=15),
            )
            tracker.record(
                self.engine.AdsbFetchResult("success", []),
                at=start + timedelta(seconds=60),
            )
            summary = tracker.summary("2026-08-14")
            self.assertEqual(summary["observed_polls"], 3)
            self.assertEqual(summary["expected_polls"], 5)
            self.assertEqual(summary["successful_polls"], 2)
            self.assertEqual(summary["failed_polls"], 1)
            self.assertEqual(summary["coverage_percent"], 40.0)
            self.assertEqual(summary["longest_gap_seconds"], 60)
            self.assertEqual(summary["error_codes"], {"timeout": 1})

            reloaded = self.engine.PollCoverageTracker(path, 15)
            self.assertEqual(reloaded.summary("2026-08-14"), summary)


if __name__ == "__main__":
    unittest.main()
