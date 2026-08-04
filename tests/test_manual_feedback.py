from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"
APP_PATH = ROOT / "appdaemon/apps/overflight_monitor/overflight_monitor.py"


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)

    spec = importlib.util.spec_from_file_location("tested_manual_feedback_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class ManualFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def overflight(self) -> dict[str, Any]:
        return {
            "id": "abc-1",
            "icao24": "abc123",
            "callsign": "TEST1",
            "closest_at": "2026-07-29T16:06:13Z",
            "closest_distance_km": 1.2,
            "closest_altitude_ft": 4500,
        }

    def test_record_manual_feedback_independent_fields(self) -> None:
        item = self.overflight()
        result = self.engine.record_manual_feedback(
            item,
            feedback_type="disturbed",
            source="input_button.overflight_monitor_hat_gestort",
            at="2026-07-29T20:00:00Z",
        )
        self.assertEqual(result["status"], "recorded")
        self.assertEqual(result["count"], 1)
        self.assertEqual(item["manual_feedback_status"], "recorded")
        self.assertEqual(item["manual_feedback_type"], "disturbed")
        self.assertEqual(item["manual_feedback_at"], "2026-07-29T20:00:00Z")
        self.assertEqual(
            item["manual_feedback_source"],
            "input_button.overflight_monitor_hat_gestort",
        )
        self.assertEqual(item["manual_feedback_count"], 1)

    def test_repeated_feedback_overwrites_and_increments(self) -> None:
        item = self.overflight()
        self.engine.record_manual_feedback(
            item,
            feedback_type="disturbed",
            source="button",
            at="2026-07-29T20:00:00Z",
        )
        second = self.engine.record_manual_feedback(
            item,
            feedback_type="disturbed",
            source="button",
            at="2026-07-29T20:05:00Z",
        )
        self.assertEqual(second["count"], 2)
        self.assertEqual(item["manual_feedback_at"], "2026-07-29T20:05:00Z")
        self.assertEqual(item["manual_feedback_count"], 2)

    def test_feedback_survives_blocked_mail_fields(self) -> None:
        item = self.overflight()
        self.engine.record_manual_feedback(
            item,
            feedback_type="disturbed",
            source="button",
            at="2026-07-29T20:00:00Z",
        )
        # Mail path may leave email_sent false / unset — feedback stays.
        self.assertFalse(item.get("email_sent", False))
        self.assertEqual(item["manual_feedback_status"], "recorded")

    def test_manual_window_accepts_recent_flight(self) -> None:
        now = self.engine.parse_iso("2026-07-29T16:10:00Z")
        item = self.overflight()  # closest_at 16:06:13Z
        self.assertTrue(
            self.engine.overflight_within_manual_window(item, now=now, max_age_minutes=15)
        )

    def test_manual_window_rejects_older_than_15_minutes(self) -> None:
        now = self.engine.parse_iso("2026-07-29T16:30:00Z")
        item = self.overflight()  # closest_at 16:06:13Z → ~24 min
        self.assertFalse(
            self.engine.overflight_within_manual_window(item, now=now, max_age_minutes=15)
        )

    def test_manual_window_rejects_missing_timestamp(self) -> None:
        item = {"id": "x", "callsign": "NONE"}
        self.assertFalse(self.engine.overflight_within_manual_window(item))

    def test_manual_cooldown_active_after_recent_feedback(self) -> None:
        item = self.overflight()
        item["manual_feedback_at"] = "2026-07-29T16:10:00Z"
        now = self.engine.parse_iso("2026-07-29T16:10:10Z")
        self.assertTrue(
            self.engine.manual_trigger_in_cooldown(item, now=now, cooldown_seconds=30)
        )

    def test_manual_cooldown_clears_after_window(self) -> None:
        item = self.overflight()
        item["manual_feedback_at"] = "2026-07-29T16:10:00Z"
        now = self.engine.parse_iso("2026-07-29T16:10:31Z")
        self.assertFalse(
            self.engine.manual_trigger_in_cooldown(item, now=now, cooldown_seconds=30)
        )

    def test_manual_cooldown_inactive_without_feedback(self) -> None:
        item = self.overflight()
        self.assertFalse(self.engine.manual_trigger_in_cooldown(item))

    def test_wrapper_records_feedback_before_mail(self) -> None:
        source = APP_PATH.read_text(encoding="utf-8")
        handle_idx = source.index("def _handle_manual_feedback_press")
        send_idx = source.index(
            'self._send_email_for_overflight(overflight, origin="Mail-Button")',
            handle_idx,
        )
        record_idx = source.index("record_manual_feedback", handle_idx)
        reserve_idx = source.index("_reserve_manual_trigger", handle_idx)
        self.assertLess(record_idx, send_idx)
        self.assertLess(reserve_idx, record_idx)
        self.assertIn("_publish_last_feedback", source)
        self.assertNotIn("notify_service={self.args.get('notify_service')", source)
        self.assertIn("overflight_within_manual_window", source)
        self.assertIn("manual_trigger_in_cooldown", source)
        self.assertIn("MANUAL_TRIGGER_COOLDOWN_SECONDS", source)
        self.assertIn("pick_manual_feedback_overflight", source)
        self.assertNotIn("return completed[-1]", source)

    def test_pick_prefers_last_alert_over_lower_non_alert(self) -> None:
        # Regression: ENT6632 (8.5 km / 4875 ft) beat THA925 (alert) via altitude sort.
        ent = {
            "id": "ent",
            "callsign": "ENT6632",
            "closest_altitude_ft": 4875,
            "closest_distance_km": 8.5,
            "closest_at": "2026-07-30T12:41:01Z",
            "triggered_rules": [],
        }
        tha = {
            "id": "tha",
            "callsign": "THA925",
            "closest_altitude_ft": 5975,
            "closest_distance_km": 2.5,
            "closest_at": "2026-07-30T12:44:01Z",
            "triggered_rules": ["Very close and low"],
        }
        picked = self.engine.pick_manual_feedback_overflight([ent, tha], last_alert=tha)
        self.assertEqual(picked["callsign"], "THA925")

    def test_pick_without_last_alert_prefers_rule_hit(self) -> None:
        ent = {
            "id": "ent",
            "callsign": "ENT6632",
            "closest_altitude_ft": 4875,
            "closest_distance_km": 8.5,
            "closest_at": "2026-07-30T12:41:01Z",
            "triggered_rules": [],
        }
        tha = {
            "id": "tha",
            "callsign": "THA925",
            "closest_altitude_ft": 5975,
            "closest_distance_km": 2.5,
            "closest_at": "2026-07-30T12:44:01Z",
            "triggered_rules": ["Very close and low"],
        }
        picked = self.engine.pick_manual_feedback_overflight([ent, tha])
        self.assertEqual(picked["callsign"], "THA925")


if __name__ == "__main__":
    unittest.main()
