from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "dashboard" / "poing-air.yaml"


class DashboardFeedbackCardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = DASHBOARD.read_text(encoding="utf-8")

    def test_feedback_button_is_enabled(self) -> None:
        self.assertIn("input_button.overflight_monitor_hat_gestort", self.text)
        self.assertNotIn("input_button.poingair_hat_gestort", self.text)
        self.assertIn("Letzten Alarm melden", self.text)
        self.assertIn("perform_action: input_button.press", self.text)
        self.assertNotIn("Noch nicht freigegeben", self.text)
        self.assertNotIn("action: none", self.text)

    def test_alarm_top_section_present(self) -> None:
        self.assertIn("heading: Alarm", self.text)
        self.assertIn("Letzter Alarm", self.text)
        self.assertIn("Letzte Alarmflüge", self.text)
        self.assertIn("recent_traces", self.text)
        self.assertIn("report_label", self.text)
        self.assertIn("nächster Poll", self.text)

    def test_last_feedback_sensor_is_visible(self) -> None:
        self.assertIn("sensor.overflight_monitor_last_feedback", self.text)
        self.assertIn("Letztes Feedback", self.text)
        # Card must render key attributes, not only reference the entity id.
        self.assertIn("state_attr('sensor.overflight_monitor_last_feedback','callsign')", self.text)
        self.assertIn("state_attr('sensor.overflight_monitor_last_feedback','at')", self.text)
        self.assertIn("state_attr('sensor.overflight_monitor_last_feedback','source')", self.text)
        self.assertIn("state_attr('sensor.overflight_monitor_last_feedback','count')", self.text)
        self.assertIn("Noch kein Feedback", self.text)
        # Feedback status sits with the alarm action, not buried elsewhere only.
        button_pos = self.text.find("input_button.overflight_monitor_hat_gestort")
        feedback_pos = self.text.find("**Letztes Feedback**")
        self.assertGreater(button_pos, 0)
        self.assertGreater(feedback_pos, button_pos)

    def test_feedback_not_blocked_by_mail_guard_copy(self) -> None:
        self.assertIn("Feedback bleibt möglich", self.text)
        self.assertNotIn("Mail- und Feedbackaktionen bleiben gesperrt", self.text)


if __name__ == "__main__":
    unittest.main()
