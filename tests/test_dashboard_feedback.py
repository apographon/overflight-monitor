from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "dashboard" / "overflight-monitor.yaml"


class DashboardFeedbackCardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = DASHBOARD.read_text(encoding="utf-8")

    def test_feedback_button_is_enabled(self) -> None:
        self.assertIn("input_button.overflight_monitor_hat_gestort", self.text)
        self.assertNotIn("input_button." + "poing" + "air_hat_gestort", self.text)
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
        self.assertIn("state_attr('sensor.overflight_monitor_last_feedback','callsign')", self.text)
        self.assertIn("state_attr('sensor.overflight_monitor_last_feedback','at')", self.text)
        self.assertIn("state_attr('sensor.overflight_monitor_last_feedback','source')", self.text)
        self.assertIn("state_attr('sensor.overflight_monitor_last_feedback','count')", self.text)
        self.assertIn("Noch kein Feedback", self.text)
        button_pos = self.text.find("input_button.overflight_monitor_hat_gestort")
        feedback_pos = self.text.find("**Letztes Feedback**")
        self.assertGreater(button_pos, 0)
        self.assertGreater(feedback_pos, button_pos)

    def test_feedback_not_blocked_by_mail_guard_copy(self) -> None:
        self.assertIn("Feedback bleibt möglich", self.text)
        self.assertNotIn("Mail- und Feedbackaktionen bleiben gesperrt", self.text)

    def test_dashboard_urls_use_overflight_monitor_path(self) -> None:
        self.assertIn("/overflight-monitor/", self.text)
        self.assertNotIn("poing" + "-air", self.text)
        self.assertNotIn("Poing" + "Air", self.text)

    def test_statistics_view_present(self) -> None:
        self.assertIn("title: Statistics", self.text)
        self.assertIn("path: statistics", self.text)
        self.assertIn("sensor.overflight_monitor_statistics", self.text)
        self.assertIn("custom:apexcharts-card", self.text)
        self.assertIn("Ø 30 Tage vs. heute", self.text)
        self.assertIn("avg_per_day", self.text)
        self.assertIn("today_count", self.text)
        self.assertIn("Verteilung Stunde × Wochentag", self.text)
        self.assertIn("Anzahl je Kalenderwoche", self.text)
        self.assertIn("Höhe Min / Mittel / Max je KW", self.text)
        self.assertIn("Höhenverteilung", self.text)
        self.assertIn("by_weekday", self.text)
        self.assertIn("by_weekday_hour", self.text)
        self.assertIn("by_week_labels", self.text)
        self.assertNotIn("chart_type: bar", self.text)
        self.assertNotIn("chart_type: heatmap", self.text)
        self.assertNotIn("type: heatmap", self.text)
        self.assertNotIn("Anzahl nach Wochentag", self.text)
        self.assertIn("graph_span: 48h", self.text)
        self.assertIn("end: isoWeek", self.text)
        self.assertIn("rows: 8", self.text)

    def test_empty_week_altitudes_are_rendered_safely(self) -> None:
        for key in ("alt_min_ft", "alt_avg_ft", "alt_max_ft"):
            self.assertIn(f"r.get('{key}')", self.text)
            self.assertNotIn(f"{{% if r.{key}", self.text)
            self.assertNotIn(f"{{{{ r.{key}", self.text)

    def test_dynamic_statistics_tables_render_contiguous_markdown(self) -> None:
        self.assertEqual(self.text.count("table.lines | join('\\n')"), 4)
        self.assertIn("namespace(lines=[])", self.text)
        self.assertIn("namespace(lines=['**Verteilung Stunde × Wochentag**', ''])", self.text)
        self.assertIn("namespace(lines=['**KW-Achse:** ", self.text)


if __name__ == "__main__":
    unittest.main()
