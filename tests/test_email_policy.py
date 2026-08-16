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

    spec = importlib.util.spec_from_file_location("tested_email_policy_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class EmailPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def make_app(
        self,
        states: dict[str, str],
    ) -> tuple[Any, list[tuple[str, dict[str, Any]]], list[str]]:
        app = object.__new__(self.engine.OverflightMonitor)
        app.engine = self.engine
        app.runner = types.SimpleNamespace(
            config={
                "email": {
                    "enabled": True,
                    "kill_switch_entity": "input_boolean.mail_enabled",
                    "internal_communication_entity": "input_boolean.mail_internal",
                    "external_communication_entity": "input_boolean.mail_external",
                    "dry_run": {
                        "to": ["internal@example.com"],
                        "bcc": [],
                    },
                    "to": ["external-1@example.com", "external-2@example.com"],
                    "bcc": ["archive@example.com"],
                    "default_template": "neutral",
                    "templates": {
                        "neutral": {"subject": "test", "body": "test"},
                    },
                },
                "alert_rules": [],
            },
            email_log=Path("/tmp/overflight-emails-test.log"),
        )
        app.email_notify_service = "notify.test_mail"
        app.email_external_notify_service = "notify.overflight_monitor_external"
        app.entity_prefix = "sensor.overflight_monitor"
        app.display_name = "Overflight Monitor"
        service_calls: list[tuple[str, dict[str, Any]]] = []
        log_messages: list[str] = []
        app.get_state = lambda entity_id: states.get(entity_id)
        app.log = lambda msg, *args, **_kwargs: log_messages.append(str(msg))
        app.entity_exists = lambda _entity_id: True
        app.call_service = lambda service, **data: service_calls.append((service, data))
        app._attach_slot_email_pick = lambda *a, **k: None
        app._consume_email_pick = lambda *_a, **_k: None
        app._persist_archive = lambda: None
        app._publish_email_log = lambda: None
        return app, service_calls, log_messages

    def _guard_attrs(self, states: dict[str, str]) -> dict[str, Any]:
        app, _calls, _logs = self.make_app(states)
        published: dict[str, Any] = {}

        def set_state(_entity: str, state: str, attributes: dict[str, Any] | None = None) -> None:
            published["state"] = state
            published["attributes"] = attributes or {}

        app.set_state = set_state
        app._publish_email_guard()
        return published

    def test_master_off_blocks_all(self) -> None:
        app, service_calls, _logs = self.make_app(
            {
                "input_boolean.mail_enabled": "off",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "on",
            }
        )
        app._send_email_for_overflight({"icao24": "abc123"}, origin="test")
        self.assertEqual(service_calls, [])

    def test_both_channels_send_external_plus_protocol(self) -> None:
        app, service_calls, logs = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "on",
            }
        )
        ok = app._send_email_for_overflight({"icao24": "abc123", "id": "f1"}, origin="test")
        self.assertTrue(ok)
        # external + protocol copy only (no standalone internal complaint mail)
        self.assertEqual(len(service_calls), 2)
        self.assertEqual(service_calls[0][0], "notify/overflight_monitor_external")
        self.assertEqual(
            service_calls[0][1]["target"],
            ["external-1@example.com", "external-2@example.com"],
        )
        self.assertNotIn("data", service_calls[0][1])
        self.assertEqual(service_calls[1][0], "notify/send_message")
        self.assertEqual(service_calls[1][1]["entity_id"], "notify.test_mail")
        self.assertIn("[Protokoll Extern]", service_calls[1][1]["title"])
        self.assertTrue(any("E-Mail (external)" in msg for msg in logs))
        self.assertTrue(any("Protokollkopie Extern" in msg for msg in logs))
        self.assertFalse(any("E-Mail (internal)" in msg for msg in logs))

    def test_internal_only_sends_protocol_with_prefix(self) -> None:
        app, service_calls, logs = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "off",
            }
        )
        ok = app._send_email_for_overflight({"icao24": "abc123"}, origin="test")
        self.assertTrue(ok)
        self.assertEqual(len(service_calls), 1)
        self.assertEqual(service_calls[0][0], "notify/send_message")
        self.assertTrue(service_calls[0][1]["title"].startswith("Nur Intern:"))
        self.assertIn("Interner Testversand", service_calls[0][1]["message"])
        self.assertTrue(any("E-Mail (internal)" in msg for msg in logs))
        self.assertTrue(any("Nur Intern" in msg for msg in logs))

    def test_external_only_skips_protocol_copy(self) -> None:
        app, service_calls, _logs = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "off",
                "input_boolean.mail_external": "on",
            }
        )
        ok = app._send_email_for_overflight({"icao24": "abc123"}, origin="test")
        self.assertTrue(ok)
        self.assertEqual(len(service_calls), 1)
        self.assertEqual(service_calls[0][0], "notify/overflight_monitor_external")
        self.assertEqual(
            service_calls[0][1]["target"],
            ["external-1@example.com", "external-2@example.com"],
        )
        self.assertNotIn("data", service_calls[0][1])

    def test_external_notify_target_is_top_level_kwarg(self) -> None:
        """Regression: nested data={'target': ...} made HA ignore recipients.

        Stronger contract coverage lives in ``test_external_notify_target.py``.
        """
        app, service_calls, _logs = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "off",
                "input_boolean.mail_external": "on",
            }
        )
        ok = app._send_email_for_overflight({"icao24": "abc123", "id": "f-target"}, origin="test")
        self.assertTrue(ok)
        self.assertEqual(len(service_calls), 1)
        kwargs = service_calls[0][1]
        self.assertEqual(
            kwargs.get("target"),
            ["external-1@example.com", "external-2@example.com"],
        )
        self.assertNotIn("data", kwargs)

    def test_no_channel_blocks(self) -> None:
        app, service_calls, logs = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "off",
                "input_boolean.mail_external": "off",
            }
        )
        ok = app._send_email_for_overflight({"icao24": "abc123"}, origin="test")
        self.assertFalse(ok)
        self.assertEqual(service_calls, [])
        self.assertTrue(any("kein Kanal aktiv" in msg for msg in logs))

    def test_build_channel_recipients(self) -> None:
        config = {
            "email": {
                "from_name": "T",
                "from_email": "t@example.org",
                "to": ["authority@example.com"],
                "bcc": [],
                "dry_run": {"to": ["me@example.com"]},
                "templates": {"neutral": {"subject": "s", "body": "b"}},
                "default_template": "neutral",
            },
            "alert_rules": [],
        }
        internal = self.engine.build_email_message(
            config, {"icao24": "x"}, [], channel="internal"
        )
        external = self.engine.build_email_message(
            config, {"icao24": "x"}, [], channel="external"
        )
        self.assertEqual(internal["to"], ["me@example.com"])
        self.assertEqual(internal["channel"], "internal")
        self.assertEqual(external["to"], ["authority@example.com"])
        self.assertEqual(external["channel"], "external")

    def test_external_no_longer_blocked_by_dry_run_config(self) -> None:
        config = {
            "email": {
                "dry_run": {"enabled": True, "to": ["internal@example.com"]},
                "external_communication_entity": "input_boolean.mail_external",
                "to": ["external@example.com"],
            }
        }
        decision = self.engine.evaluate_external_email_policy(
            config,
            state_getter=lambda _e: "on",
        )
        self.assertTrue(decision.external_allowed)

    def test_deliver_auto_email_consumes_when_channels_off(self) -> None:
        """While Extern+Intern off, due mails must not stay pending for later flood."""
        app, service_calls, _logs = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "off",
                "input_boolean.mail_external": "off",
            }
        )
        flight = {"icao24": "abc123", "email_sent": False}
        ok = app._deliver_auto_email(flight, ["corridor"])
        self.assertTrue(ok)
        self.assertTrue(flight.get("email_sent"))
        self.assertEqual(flight.get("email_status"), "suppressed_channel_off")
        self.assertEqual(service_calls, [])

    def test_deliver_auto_email_sends_internal_only(self) -> None:
        """Master+Intern without Extern sends local protocol/test mail."""
        app, service_calls, _logs = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "off",
            }
        )
        flight = {"icao24": "abc123", "email_sent": False}
        ok = app._deliver_auto_email(flight, ["corridor"])
        self.assertTrue(ok)
        self.assertTrue(flight.get("email_sent"))
        self.assertEqual(flight.get("email_status"), "internal")
        self.assertEqual(len(service_calls), 1)
        self.assertTrue(service_calls[0][1]["title"].startswith("Nur Intern:"))

    def test_deliver_auto_email_consumes_when_master_off(self) -> None:
        app, service_calls, _logs = self.make_app(
            {
                "input_boolean.mail_enabled": "off",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "on",
            }
        )
        flight = {"icao24": "abc123", "email_sent": False}
        ok = app._deliver_auto_email(flight, ["corridor"])
        self.assertTrue(ok)
        self.assertTrue(flight.get("email_sent"))
        self.assertEqual(flight.get("email_status"), "suppressed_mail_off")
        self.assertEqual(service_calls, [])

    def test_channel_reenable_suppresses_backlog(self) -> None:
        app, _service_calls, logs = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "off",
                "input_boolean.mail_external": "on",
            }
        )
        pending = {"icao24": "old001", "email_sent": False}
        already = {"icao24": "sent001", "email_sent": True, "email_status": "submitted"}
        app.runner.store = {"completed": [pending, already], "active": {}}
        app._on_email_channel_state(
            "input_boolean.mail_external",
            "state",
            "off",
            "on",
        )
        self.assertTrue(pending.get("email_sent"))
        self.assertEqual(pending.get("email_status"), "suppressed_before_channel_on")
        self.assertEqual(already.get("email_status"), "submitted")
        self.assertTrue(any("Backlog-Nachversand" in msg for msg in logs))

    def test_suppress_pending_emails_marks_unfinished(self) -> None:
        store = {
            "completed": [
                {"icao24": "a", "email_sent": False},
                {"icao24": "b", "email_sent": True, "email_status": "submitted"},
            ]
        }
        count = self.engine.suppress_pending_emails(
            store,
            reason="suppressed_before_channel_on",
        )
        self.assertEqual(count, 1)
        self.assertTrue(store["completed"][0]["email_sent"])
        self.assertEqual(
            store["completed"][0]["email_status"],
            "suppressed_before_channel_on",
        )

    def test_guard_delivery_mode_matrix(self) -> None:
        both = self._guard_attrs(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "on",
            }
        )
        self.assertEqual(both["state"], "armed")
        self.assertEqual(both["attributes"]["delivery_mode"], "both")
        self.assertTrue(both["attributes"]["protocol_copy_enabled"])

        external = self._guard_attrs(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "off",
                "input_boolean.mail_external": "on",
            }
        )
        self.assertEqual(external["state"], "armed")
        self.assertEqual(external["attributes"]["delivery_mode"], "external")
        self.assertFalse(external["attributes"]["protocol_copy_enabled"])

        internal = self._guard_attrs(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "off",
            }
        )
        self.assertEqual(internal["state"], "armed")
        self.assertEqual(internal["attributes"]["delivery_mode"], "internal")
        self.assertTrue(internal["attributes"]["protocol_copy_enabled"])

        none = self._guard_attrs(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "off",
                "input_boolean.mail_external": "off",
            }
        )
        self.assertEqual(none["state"], "blocked")
        self.assertEqual(none["attributes"]["delivery_mode"], "none")

        master_off = self._guard_attrs(
            {
                "input_boolean.mail_enabled": "off",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "on",
            }
        )
        self.assertEqual(master_off["state"], "blocked")

    def test_external_with_internal_skips_protocol_without_bcc(self) -> None:
        app, service_calls, logs = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "on",
            }
        )
        app.runner.config["email"]["bcc"] = []
        ok = app._send_email_for_overflight({"icao24": "abc123"}, origin="test")
        self.assertTrue(ok)
        self.assertEqual(len(service_calls), 1)
        self.assertEqual(service_calls[0][0], "notify/overflight_monitor_external")
        self.assertFalse(any("Protokollkopie Extern" in msg for msg in logs))

    def test_deliver_auto_email_statuses_by_channel(self) -> None:
        both_app, both_calls, _ = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "on",
            }
        )
        both_flight = {"icao24": "both1", "email_sent": False}
        self.assertTrue(both_app._deliver_auto_email(both_flight, ["corridor"]))
        self.assertEqual(both_flight["email_status"], "submitted_both")
        self.assertEqual(len(both_calls), 2)

        ext_app, ext_calls, _ = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "off",
                "input_boolean.mail_external": "on",
            }
        )
        ext_flight = {"icao24": "ext1", "email_sent": False}
        self.assertTrue(ext_app._deliver_auto_email(ext_flight, ["corridor"]))
        self.assertEqual(ext_flight["email_status"], "submitted")
        self.assertEqual(len(ext_calls), 1)

    def test_master_reenable_suppresses_backlog(self) -> None:
        app, _service_calls, logs = self.make_app(
            {
                "input_boolean.mail_enabled": "on",
                "input_boolean.mail_internal": "on",
                "input_boolean.mail_external": "off",
            }
        )
        pending = {"icao24": "old002", "email_sent": False}
        app.runner.store = {"completed": [pending], "active": {}}
        app._on_email_channel_state(
            "input_boolean.mail_enabled",
            "state",
            "off",
            "on",
        )
        self.assertTrue(pending.get("email_sent"))
        self.assertEqual(pending.get("email_status"), "suppressed_before_channel_on")
        self.assertTrue(any("Backlog-Nachversand" in msg for msg in logs))


if __name__ == "__main__":
    unittest.main()
