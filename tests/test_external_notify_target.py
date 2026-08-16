"""HA SMTP notify recipient contract (legacy fallback) + nested-target guard.

Modern HA SMTP notify entities reject address lists in ``target`` (expects an
entity dict). Production therefore prefers direct SMTP (``smtp_send`` /
``260816.03``). This module still guards the nested-``data.target`` regression
and documents the legacy notify fallback shape.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
WRAPPER_PATH = ROOT / "appdaemon" / "apps" / "overflight_monitor" / "overflight_monitor.py"

SMTP_DEFAULT_RECIPIENT = "smtp-default@example.com"
AUTHORITY_RECIPIENTS = [
    "authority-a@example.com",
    "authority-b@example.com",
    "authority-c@example.com",
]


def ha_smtp_effective_recipients(
    service_kwargs: dict[str, Any],
    *,
    default_recipient: str = SMTP_DEFAULT_RECIPIENT,
) -> list[str]:
    """Model what classic HA SMTP delivered when ``target`` was a string list."""
    target = service_kwargs.get("target")
    if isinstance(target, str) and target.strip():
        return [target.strip()]
    if isinstance(target, (list, tuple)):
        addrs = [str(x).strip() for x in target if str(x).strip()]
        if addrs:
            return addrs
    return [default_recipient]


class HaSmtpTargetContractTests(unittest.TestCase):
    def test_nested_data_target_falls_back_to_smtp_default(self) -> None:
        buggy = {
            "title": "Beschwerde",
            "message": "body",
            "data": {"target": list(AUTHORITY_RECIPIENTS)},
        }
        self.assertEqual(
            ha_smtp_effective_recipients(buggy),
            [SMTP_DEFAULT_RECIPIENT],
        )

    def test_top_level_target_reaches_authorities(self) -> None:
        fixed = {
            "title": "Beschwerde",
            "message": "body",
            "target": list(AUTHORITY_RECIPIENTS),
        }
        self.assertEqual(
            ha_smtp_effective_recipients(fixed),
            AUTHORITY_RECIPIENTS,
        )


class ExternalNotifySourceGuardTests(unittest.TestCase):
    def test_wrapper_source_forbids_nested_data_target(self) -> None:
        text = WRAPPER_PATH.read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r'data\s*=\s*\{\s*["\']target["\']', text),
            "Extern-Notify must not nest target under data= "
            "(HA ignores it → SMTP default recipient only)",
        )
        self.assertIn("send_email_smtp", text)
        # Legacy fallback still uses top-level target=list(to_addrs).
        self.assertRegex(
            text,
            r"target\s*=\s*list\(\s*to_addrs\s*\)",
        )


if __name__ == "__main__":
    unittest.main()
