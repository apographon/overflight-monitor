"""Overview (HA Home) shortcut must press the renamed Hat-gestört button.

Regression: storage-mode default dashboard still called
``input_button.poingair_hat_gestort`` after the helper entity_id rename.
The Overflight Monitor dashboard was fixed earlier; Overview was not.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MIRROR = ROOT / "dashboard" / "overview-home-schnellzugriff.yaml"
CANONICAL_BUTTON = "input_button.overflight_monitor_hat_gestort"
FORBIDDEN_BUTTON = "input_button.poingair_hat_gestort"


class OverviewHatGestortTests(unittest.TestCase):
    def setUp(self) -> None:
        self.assertTrue(MIRROR.is_file(), f"missing mirror {MIRROR}")
        self.text = MIRROR.read_text(encoding="utf-8")

    def test_mirror_has_no_legacy_button_entity(self) -> None:
        self.assertNotIn(FORBIDDEN_BUTTON, self.text)
        self.assertIn(CANONICAL_BUTTON, self.text)

    def test_hat_gestort_shortcut_presses_canonical_entity(self) -> None:
        self.assertIn("perform_action: input_button.press", self.text)
        self.assertRegex(
            self.text,
            re.compile(
                rf"perform_action:\s*input_button\.press\s*\n"
                rf"\s*target:\s*\n"
                rf"\s*entity_id:\s*{re.escape(CANONICAL_BUTTON)}",
                re.MULTILINE,
            ),
        )
        self.assertIn("Hat gestört", self.text)
        self.assertIn("mdi:volume-vibrate", self.text)

    def test_entity_naming_contract_includes_overview_mirror(self) -> None:
        naming = (ROOT / "tests" / "test_entity_naming.py").read_text(encoding="utf-8")
        self.assertIn("overview-home-schnellzugriff.yaml", naming)


if __name__ == "__main__":
    unittest.main()
