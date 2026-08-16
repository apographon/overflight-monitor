"""Unit tests for direct SMTP external delivery (HA notify schema bypass)."""

from __future__ import annotations

import importlib.util
import re
import sys
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SMTP_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/smtp_send.py"
WRAPPER_PATH = ROOT / "appdaemon/apps/overflight_monitor/overflight_monitor.py"
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"

AUTHORITY_RECIPIENTS = [
    "authority-a@example.com",
    "authority-b@example.com",
    "authority-c@example.com",
]


def load_smtp() -> Any:
    spec = importlib.util.spec_from_file_location("tested_smtp_send", SMTP_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("smtp_send module missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)
    spec = importlib.util.spec_from_file_location("tested_smtp_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("engine missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class FakeSmtp:
    def __init__(self, *_a, **_k) -> None:
        self.login_calls: list[tuple[str, str]] = []
        self.sendmail_calls: list[tuple[Any, ...]] = []
        self.starttls_calls = 0
        self.ehlo_calls = 0
        self.quit_calls = 0

    def ehlo(self) -> None:
        self.ehlo_calls += 1

    def starttls(self, *, context: Any = None) -> None:
        self.starttls_calls += 1

    def login(self, user: str, password: str) -> None:
        self.login_calls.append((user, password))

    def sendmail(self, envelope_from: str, recipients: list[str], raw: bytes) -> dict:
        self.sendmail_calls.append((envelope_from, list(recipients), raw))
        return {}

    def quit(self) -> None:
        self.quit_calls += 1


class SmtpSendHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.smtp = load_smtp()

    def test_envelope_from_parses_display_name(self) -> None:
        self.assertEqual(
            self.smtp.envelope_from_address("Sender Name <sender@example.com>"),
            "sender@example.com",
        )

    def test_send_starttls_delivers_to_all_recipients(self) -> None:
        fake = FakeSmtp()
        detail = self.smtp.send_email_smtp(
            smtp_cfg={
                "enabled": True,
                "host": "smtp.example.com",
                "port": 587,
                "username": "sender@example.com",
                "password": "secret",
                "encryption": "starttls",
                "timeout_seconds": 5,
            },
            from_header="Sender <sender@example.com>",
            to_addrs=list(AUTHORITY_RECIPIENTS),
            subject="Beschwerde",
            body="Body text",
            reply_to="Sender <sender@example.com>",
            smtp_factory=lambda *a, **k: fake,
        )
        self.assertEqual(detail, "smtp_direct:to=3")
        self.assertEqual(fake.starttls_calls, 1)
        self.assertEqual(fake.login_calls, [("sender@example.com", "secret")])
        self.assertEqual(len(fake.sendmail_calls), 1)
        envelope_from, recipients, raw = fake.sendmail_calls[0]
        self.assertEqual(envelope_from, "sender@example.com")
        self.assertEqual(recipients, AUTHORITY_RECIPIENTS)
        self.assertIn(b"To: authority-a@example.com, authority-b@example.com, authority-c@example.com", raw)
        self.assertEqual(fake.quit_calls, 1)

    def test_disabled_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.smtp.send_email_smtp(
                smtp_cfg={"enabled": False},
                from_header="a@example.com",
                to_addrs=["b@example.com"],
                subject="s",
                body="b",
            )


class WrapperSmtpDispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()
        hassapi = types.ModuleType("hassapi")

        class Hass:
            pass

        hassapi.Hass = Hass
        sys.modules["hassapi"] = hassapi
        spec = importlib.util.spec_from_file_location("tested_smtp_wrapper", WRAPPER_PATH)
        assert spec and spec.loader
        cls.wrapper = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.wrapper
        spec.loader.exec_module(cls.wrapper)

    def make_app(self, *, smtp_enabled: bool) -> tuple[Any, list[tuple[str, dict[str, Any]]]]:
        app = object.__new__(self.wrapper.OverflightMonitor)
        app.engine = self.engine
        app.install_dir = WRAPPER_PATH.parent
        app.runner = types.SimpleNamespace(
            config={
                "email": {
                    "enabled": True,
                    "kill_switch_entity": "input_boolean.mail_enabled",
                    "internal_communication_entity": "input_boolean.mail_internal",
                    "external_communication_entity": "input_boolean.mail_external",
                    "dry_run": {"to": ["internal@example.com"], "bcc": []},
                    "to": list(AUTHORITY_RECIPIENTS),
                    "bcc": [],
                    "from_name": "Sender",
                    "from_email": "sender@example.com",
                    "reply_to_name": "Sender",
                    "reply_to_email": "sender@example.com",
                    "default_template": "neutral",
                    "templates": {"neutral": {"subject": "test", "body": "test"}},
                },
                "alert_rules": [],
            },
            email_log=Path("/tmp/overflight-emails-smtp-test.log"),
            error_log=types.SimpleNamespace(write=lambda *_a, **_k: None),
        )
        app.email_notify_service = "notify.test_mail"
        app.email_external_notify_service = "notify.oliver_schlecht"
        app.entity_prefix = "sensor.overflight_monitor"
        app.display_name = "Overflight Monitor"
        app.smtp_cfg = {
            "enabled": smtp_enabled,
            "host": "smtp.example.com",
            "port": 587,
            "username": "sender@example.com",
            "password": "secret",
            "encryption": "starttls",
            "timeout_seconds": 5,
        }
        app.imap_sent_cfg = {"enabled": False}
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
        events: list[dict[str, Any]] = []

        class FakeAudit:
            external_send_blocked = False

            def get_job(self, _job_id: str) -> None:
                return None

            def append_event(self, **kwargs: Any) -> None:
                events.append(kwargs)

            def save_outbox(self, *_a, **_k) -> None:
                return None

            def clear_outbox(self, *_a, **_k) -> None:
                return None

            def set_problem(self, *_a, **_k) -> None:
                return None

            def clear_problem_if_codes(self, *_a, **_k) -> None:
                return None

        app.email_audit = FakeAudit()
        app._email_audit_mod = types.SimpleNamespace(
            RECIPIENT_ROLE_AUTHORITY="authority",
            RECIPIENT_ROLE_INTERNAL_ARCHIVE="internal_archive",
            mail_job_id=lambda *a, **k: "job-1",
            message_sha256=lambda *_a, **_k: "hash",
            MAX_RETRY_ATTEMPTS=3,
        )
        app._require_email_audit = lambda: app.email_audit
        app._publish_email_ops = lambda: None
        app.engine.mark_email_processed = lambda *a, **k: None
        app.engine.build_email_message = lambda *a, **k: {
            "from": "Sender <sender@example.com>",
            "reply_to": "Sender <sender@example.com>",
            "to": list(AUTHORITY_RECIPIENTS),
            "bcc": [],
            "subject": "sub",
            "body": "body",
            "template_id": "t",
            "slot_id": "morning",
            "tone": "neutral",
        }
        app.engine._normalize_email_addresses = (
            lambda value: [str(x).strip() for x in (value or []) if str(x).strip()]
        )
        app.engine.utc_now_iso = lambda: "2026-08-16T00:00:00Z"
        app.engine.append_email_log = lambda *a, **k: None
        app._append_external_mail_to_sent = lambda **_k: "sent_append=skipped"
        return app, service_calls

    def test_smtp_enabled_bypasses_ha_notify(self) -> None:
        app, service_calls = self.make_app(smtp_enabled=True)
        sent: list[dict[str, Any]] = []

        def fake_send(**kwargs: Any) -> str:
            sent.append(kwargs)
            return "smtp_direct:to=3"

        app._smtp_send_mod = types.SimpleNamespace(send_email_smtp=fake_send)
        ok = self.wrapper.OverflightMonitor._send_email_for_overflight(
            app,
            {"icao24": "abc123", "id": "smtp-direct-1"},
            origin="verify",
        )
        self.assertTrue(ok)
        self.assertEqual(service_calls, [])
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["to_addrs"], AUTHORITY_RECIPIENTS)

    def test_smtp_disabled_uses_legacy_notify_target(self) -> None:
        app, service_calls = self.make_app(smtp_enabled=False)
        ok = self.wrapper.OverflightMonitor._send_email_for_overflight(
            app,
            {"icao24": "abc123", "id": "smtp-legacy-1"},
            origin="verify",
        )
        self.assertTrue(ok)
        self.assertEqual(len(service_calls), 1)
        self.assertEqual(service_calls[0][0], "notify/oliver_schlecht")
        self.assertEqual(service_calls[0][1].get("target"), AUTHORITY_RECIPIENTS)


class ExternalNotifySourceGuardTests(unittest.TestCase):
    def test_wrapper_prefers_smtp_direct_path(self) -> None:
        text = WRAPPER_PATH.read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r'data\s*=\s*\{\s*["\']target["\']', text),
            "Extern must not nest target under data=",
        )
        self.assertIn("send_email_smtp", text)
        self.assertIn("smtp_cfg.get(\"enabled\")", text)


if __name__ == "__main__":
    unittest.main()
