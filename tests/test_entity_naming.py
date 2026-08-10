"""Guard against renamed legacy entity leftovers that break the mail button.

Regression: AppDaemon listened on a legacy hat-gestort button entity after
the helper entity_id was renamed to ``input_button.overflight_monitor_hat_gestort``.
Dashboard presses then did nothing (no feedback, no mail).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CANONICAL_BUTTON = "input_button.overflight_monitor_hat_gestort"
# Split so repo hygiene does not treat this file as a product leftover.
FORBIDDEN_BUTTON = "input_button." + "poing" + "air_hat_gestort"

CONTRACT_PATHS = [
    ROOT / "appdaemon" / "apps.yaml.example",
    ROOT / "dashboard" / "overflight-monitor.yaml",
    ROOT / "dashboard" / "overview-home-schnellzugriff.yaml",
    ROOT / "appdaemon" / "apps" / "overflight_monitor" / "overflight_monitor.py",
]


def _default_trigger_from_source(text: str) -> str | None:
    match = re.search(
        r'email_trigger_entity\s*=\s*\(\s*self\.args\.get\("email_trigger_entity"\)\s*'
        r'or\s*"(input_button\.[^"]+)"',
        text,
        flags=re.DOTALL,
    )
    return match.group(1) if match else None


class EntityNamingContractTests(unittest.TestCase):
    def test_wrapper_default_is_canonical_button(self) -> None:
        path = ROOT / "appdaemon" / "apps" / "overflight_monitor" / "overflight_monitor.py"
        self.assertTrue(path.is_file(), f"missing {path}")
        default = _default_trigger_from_source(path.read_text(encoding="utf-8"))
        self.assertEqual(default, CANONICAL_BUTTON)

    def test_contract_files_use_canonical_button_not_legacy_entity_id(self) -> None:
        for path in CONTRACT_PATHS:
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertTrue(path.is_file(), f"missing {path}")
                text = path.read_text(encoding="utf-8")
                self.assertNotIn(
                    FORBIDDEN_BUTTON,
                    text,
                    f"{path.name} still references renamed entity {FORBIDDEN_BUTTON}",
                )
                if path.suffix in {".yaml", ".yml"}:
                    self.assertIn(CANONICAL_BUTTON, text)

    def test_dashboard_button_press_targets_canonical_entity(self) -> None:
        text = (ROOT / "dashboard" / "overflight-monitor.yaml").read_text(encoding="utf-8")
        self.assertIn(f"entity: {CANONICAL_BUTTON}", text)
        self.assertIn(f"entity_id: {CANONICAL_BUTTON}", text)
        self.assertIn("perform_action: input_button.press", text)

    def test_apps_yaml_email_trigger_is_canonical(self) -> None:
        paths = [ROOT / "appdaemon" / "apps.yaml.example"]
        live = ROOT / "appdaemon" / "apps.yaml"
        if live.is_file():
            paths.append(live)
        for path in paths:
            with self.subTest(path=str(path.relative_to(ROOT))):
                text = path.read_text(encoding="utf-8")
                match = re.search(
                    r"^\s*email_trigger_entity:\s*(\S+)\s*$",
                    text,
                    flags=re.MULTILINE,
                )
                self.assertIsNotNone(match, f"email_trigger_entity missing in {path}")
                assert match is not None
                self.assertEqual(match.group(1), CANONICAL_BUTTON)

    def test_device_tracker_see_is_not_used_anymore(self) -> None:
        text = (ROOT / "appdaemon" / "apps" / "overflight_monitor" / "overflight_monitor.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("device_tracker/see", text)
        self.assertNotIn("device_tracker.see", text)


if __name__ == "__main__":
    unittest.main()
