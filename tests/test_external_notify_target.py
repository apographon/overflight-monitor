"""HA SMTP notify recipient contract for Overflight Monitor.

Home Assistant's notify services take ``target`` as a *top-level* service-data
field. AppDaemon forwards ``call_service`` kwargs 1:1. Nesting recipients as
``data={"target": [...]}`` makes HA ignore them and fall back to the SMTP
integration's default recipient.

Regression: introduced in commit c15dc6f (2026-08-15), fixed in 260816.01.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import types
import unittest
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
WRAPPER_PATH = ROOT / "appdaemon" / "apps" / "overflight_monitor" / "overflight_monitor.py"
ENGINE_PATH = ROOT / "appdaemon" / "apps" / "overflight_monitor" / "engine" / "overflight_monitor.py"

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
    """Model what HA SMTP actually delivers to.

    Only a non-empty top-level ``target`` overrides the integration default.
    A nested ``data["target"]`` is ignored (the live failure mode).
    """
    target = service_kwargs.get("target")
    if isinstance(target, str) and target.strip():
        return [target.strip()]
    if isinstance(target, (list, tuple)):
        addrs = [str(x).strip() for x in target if str(x).strip()]
        if addrs:
            return addrs
    return [default_recipient]


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)

    spec = importlib.util.spec_from_file_location(
        "tested_external_notify_target_engine", ENGINE_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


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
        self.assertRegex(
            text,
            r"target\s*=\s*list\(\s*to_addrs\s*\)",
            "Extern-Notify must pass target=list(to_addrs) as top-level kwarg",
        )


class ExternalNotifyDispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def make_app(self) -> tuple[Any, list[tuple[str, dict[str, Any]]]]:
        app = object.__new__(self.engine.OverflightMonitor)
        app.engine = self.engine
        app.runner = types.SimpleNamespace(
            config={
                "email": {
                    "enabled": True,
                    "kill_switch_entity": "input_boolean.mail_enabled",
                    "internal_communication_entity": "input_boolean.mail_internal",
                    "external_communication_entity": "input_boolean.mail_external",
                    "dry_run": {"to": ["internal@example.com"], "bcc": []},
                    "to": list(AUTHORITY_RECIPIENTS),
                    "bcc": ["archive@example.com"],
                    "default_template": "neutral",
                    "templates": {"neutral": {"subject": "test", "body": "test"}},
                },
                "alert_rules": [],
            },
            email_log=Path("/tmp/overflight-emails-target-contract.log"),
        )
        app.email_notify_service = "notify.test_mail"
        app.email_external_notify_service = "notify.overflight_monitor_external"
        app.entity_prefix = "sensor.overflight_monitor"
        app.display_name = "Overflight Monitor"
        service_calls: list[tuple[str, dict[str, Any]]] = []
        app.get_state = lambda entity_id: {
            "input_boolean.mail_enabled": "on",
            "input_boolean.mail_internal": "off",
            "input_boolean.mail_external": "on",
        }.get(entity_id)
        app.log = lambda *_a, **_k: None
        app.entity_exists = lambda _entity_id: True
        app.call_service = lambda service, **data: service_calls.append((service, data))
        app._attach_slot_email_pick = lambda *a, **k: None
        app._consume_email_pick = lambda *_a, **_k: None
        app._persist_archive = lambda: None
        app._publish_email_log = lambda: None
        return app, service_calls

    def test_external_dispatch_kwargs_are_honored_by_ha_smtp_model(self) -> None:
        app, service_calls = self.make_app()
        ok = app._send_email_for_overflight(
            {"icao24": "abc123", "id": "verify-target-contract"},
            origin="verify",
        )
        self.assertTrue(ok)
        self.assertEqual(len(service_calls), 1)
        service, kwargs = service_calls[0]
        self.assertEqual(service, "notify/overflight_monitor_external")
        self.assertEqual(kwargs.get("target"), AUTHORITY_RECIPIENTS)
        self.assertNotIn("data", kwargs)
        self.assertEqual(
            ha_smtp_effective_recipients(kwargs),
            AUTHORITY_RECIPIENTS,
        )
        self.assertNotEqual(
            ha_smtp_effective_recipients(kwargs),
            [SMTP_DEFAULT_RECIPIENT],
        )


if __name__ == "__main__":
    unittest.main()
