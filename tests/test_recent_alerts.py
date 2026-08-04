from __future__ import annotations

import importlib.util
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
    spec = importlib.util.spec_from_file_location("tested_recent_alerts_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class RecentAlertRowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def overflight(self, **extra: Any) -> dict[str, Any]:
        base = {
            "id": "abc-1",
            "callsign": "DLH1UW",
            "aircraft_type": "A321",
            "closest_at": "2026-07-30T11:58:12Z",
            "overflight_end": "2026-07-30T11:58:12Z",
            "closest_distance_km": 1.815,
            "closest_altitude_ft": 7575,
            "triggered_rules": ["Reference airport departure – corridor"],
        }
        base.update(extra)
        return base

    def test_report_label_defaults_unreported(self) -> None:
        self.assertEqual(self.engine.alert_report_label(self.overflight()), "nicht gemeldet")

    def test_report_label_button(self) -> None:
        ov = self.overflight(manual_feedback_status="recorded")
        self.assertEqual(self.engine.alert_report_label(ov), "gemeldet (Button)")

    def test_report_label_system_submitted(self) -> None:
        ov = self.overflight(email_status="submitted", email_sent=True)
        self.assertEqual(self.engine.alert_report_label(ov), "gemeldet (System)")

    def test_report_label_awaiting_due_at(self) -> None:
        ov = self.overflight(email_due_at="2026-07-30T12:05:00Z")
        self.assertTrue(self.engine.email_awaiting_auto_mail(ov))
        self.assertEqual(self.engine.alert_report_label(ov), "Wird gemeldet")

    def test_report_label_includes_slot_quota_reason(self) -> None:
        ov = self.overflight(email_status="slot_quota", email_sent=True)
        self.assertEqual(
            self.engine.alert_report_label(ov),
            "nicht gemeldet · Slot-Quote",
        )
        self.assertEqual(self.engine.alert_unreported_reason(ov), "Slot-Quote")
        self.assertFalse(self.engine.email_awaiting_auto_mail(ov))

    def test_report_label_includes_not_selected_reason(self) -> None:
        ov = self.overflight(email_status="not_selected", email_sent=True)
        self.assertEqual(
            self.engine.alert_report_label(ov),
            "nicht gemeldet · keine Regel",
        )

    def test_gate_suppressions_show_plain_unreported(self) -> None:
        """Mail/channel-off must not surface backlog jargon in the UI."""
        for status in (
            "suppressed_before_auto_mail",
            "suppressed_before_channel_on",
            "suppressed_channel_off",
            "suppressed_mail_off",
        ):
            ov = self.overflight(email_status=status, email_sent=True)
            self.assertEqual(self.engine.alert_unreported_reason(ov), "")
            self.assertEqual(self.engine.alert_report_label(ov), "nicht gemeldet")

    def test_button_wins_over_pending_due(self) -> None:
        ov = self.overflight(
            manual_feedback_status="recorded",
            email_due_at="2026-07-30T12:05:00Z",
        )
        self.assertEqual(self.engine.alert_report_label(ov), "gemeldet (Button)")

    def test_recent_alert_row_fields(self) -> None:
        row = self.engine.recent_alert_row(self.overflight(email_status="slot_quota"))
        self.assertEqual(row["callsign"], "DLH1UW")
        self.assertEqual(row["aircraft_type"], "A321")
        self.assertEqual(row["distance_km"], 1.8)
        self.assertEqual(row["altitude_ft"], 7575)
        self.assertFalse(row["reported"])
        self.assertEqual(row["report_label"], "nicht gemeldet · Slot-Quote")
        line = self.engine.format_recent_alert_trace(row)
        self.assertIn("DLH1UW", line)
        self.assertIn("A321", line)
        self.assertIn("Slot-Quote", line)


if __name__ == "__main__":
    unittest.main()
