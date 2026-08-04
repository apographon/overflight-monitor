from __future__ import annotations

import importlib.util
import random
import sys
import types
import unittest
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)

    spec = importlib.util.spec_from_file_location("tested_email_delay_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class EmailDelayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def test_fixed_delay_bounds(self) -> None:
        lo, hi = self.engine.email_delay_bounds(
            {"email": {"delay_after_overflight_minutes": 0}}
        )
        self.assertEqual((lo, hi), (0.0, 0.0))

    def test_random_delay_bounds(self) -> None:
        lo, hi = self.engine.email_delay_bounds(
            {
                "email": {
                    "delay_after_overflight_minutes": 5,
                    "delay_after_overflight_minutes_min": 3,
                    "delay_after_overflight_minutes_max": 10,
                }
            }
        )
        self.assertEqual((lo, hi), (3.0, 10.0))

    def test_due_at_is_sticky(self) -> None:
        config = {
            "email": {
                "enabled": True,
                "delay_after_overflight_minutes_min": 3,
                "delay_after_overflight_minutes_max": 10,
            }
        }
        overflight = {
            "id": "f1",
            "callsign": "TEST1",
            "email_sent": False,
            "overflight_end": "2026-07-30T08:00:00Z",
        }
        rng = random.Random(7)
        first = self.engine.ensure_email_due_at(overflight, config, rng=rng)
        second = self.engine.ensure_email_due_at(overflight, config, rng=random.Random(99))
        self.assertEqual(first, second)
        self.assertEqual(overflight["email_due_at"], first)
        delay = float(overflight["email_delay_minutes"])
        self.assertGreaterEqual(delay, 3.0)
        self.assertLessEqual(delay, 10.0)

    def test_due_email_respects_due_at(self) -> None:
        config = {
            "email": {
                "enabled": True,
                "delay_after_overflight_minutes": 0,
            }
        }
        overflight = {
            "id": "f2",
            "callsign": "TEST2",
            "email_sent": False,
            "overflight_end": "2026-07-30T08:00:00Z",
            "email_due_at": "2026-07-30T08:05:00Z",
            "email_delay_minutes": 5,
        }
        store = {"completed": [overflight]}
        before = self.engine.due_email_overflights(
            config, store, now=self.engine.parse_iso("2026-07-30T08:04:59Z").timestamp()
        )
        after = self.engine.due_email_overflights(
            config, store, now=self.engine.parse_iso("2026-07-30T08:05:00Z").timestamp()
        )
        self.assertEqual(before, [])
        self.assertEqual(after, [overflight])


if __name__ == "__main__":
    unittest.main()
