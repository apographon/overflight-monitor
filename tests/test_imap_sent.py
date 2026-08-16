"""Unit tests for IMAP Sent APPEND helper and HA-safe failure isolation."""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
IMAP_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/imap_sent.py"
WRAPPER_PATH = ROOT / "appdaemon/apps/overflight_monitor/overflight_monitor.py"
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"


def load_imap() -> Any:
    spec = importlib.util.spec_from_file_location("tested_imap_sent", IMAP_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("imap_sent module missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)
    spec = importlib.util.spec_from_file_location("tested_imap_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("engine missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class FakeImap:
    def __init__(self, *_a, **_k) -> None:
        self.login_calls: list[tuple[str, str]] = []
        self.append_calls: list[tuple[Any, ...]] = []
        self.logged_out = False

    def login(self, user: str, password: str) -> tuple[str, list[Any]]:
        self.login_calls.append((user, password))
        return ("OK", [b"Logged in"])

    def append(self, mailbox: str, flags: str, date_time: Any, message: bytes) -> tuple[str, list[Any]]:
        self.append_calls.append((mailbox, flags, date_time, message))
        return ("OK", [b"Append completed"])

    def logout(self) -> tuple[str, list[Any]]:
        self.logged_out = True
        return ("OK", [b"Bye"])


class ImapSentHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.imap = load_imap()

    def test_build_message_contains_authority_to_header(self) -> None:
        raw = self.imap.build_rfc822_message(
            from_header="Sender <sender@example.com>",
            to_addrs=["a@example.com", "b@example.com"],
            subject="Test subject",
            body="Hello body",
            reply_to="Sender <sender@example.com>",
            date_ts=1_700_000_000,
        )
        text = raw.decode("utf-8", errors="replace")
        self.assertIn("To: a@example.com, b@example.com", text)
        self.assertIn("Subject: Test subject", text)
        self.assertIn("Hello body", text)
        self.assertNotIn("smtp-default@example.com", text)

    def test_append_uses_sent_folder_and_seen_flag(self) -> None:
        fake = FakeImap()
        raw = self.imap.build_rfc822_message(
            from_header="sender@example.com",
            to_addrs=["authority@example.com"],
            subject="S",
            body="B",
        )
        folder = self.imap.append_message_to_imap_folder(
            host="imap.example.com",
            port=993,
            username="sender@example.com",
            password="secret",
            folder="Sent",
            raw_message=raw,
            imap_factory=lambda *a, **k: fake,
        )
        self.assertEqual(folder, "Sent")
        self.assertEqual(fake.login_calls, [("sender@example.com", "secret")])
        self.assertEqual(len(fake.append_calls), 1)
        mailbox, flags, _dt, message = fake.append_calls[0]
        self.assertEqual(mailbox, '"Sent"')
        self.assertEqual(flags, "(\\Seen)")
        self.assertIn(b"To: authority@example.com", message)
        self.assertTrue(fake.logged_out)

    def test_disabled_cfg_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.imap.append_external_mail_to_sent(
                imap_cfg={"enabled": False},
                from_header="a@example.com",
                to_addrs=["b@example.com"],
                subject="s",
                body="b",
            )


class WrapperSentAppendIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def make_app(self, *, imap_enabled: bool) -> tuple[Any, list[tuple[str, dict[str, Any]]]]:
        app = object.__new__(self.engine.OverflightMonitor)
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
                    "to": ["authority@example.com"],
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
            email_log=Path("/tmp/overflight-emails-imap-test.log"),
            error_log=types.SimpleNamespace(write=lambda *_a, **_k: None),
        )
        app.email_notify_service = "notify.test_mail"
        app.email_external_notify_service = "notify.overflight_monitor_external"
        app.entity_prefix = "sensor.overflight_monitor"
        app.display_name = "Overflight Monitor"
        app.imap_sent_cfg = {
            "enabled": imap_enabled,
            "host": "imap.example.com",
            "port": 993,
            "username": "sender@example.com",
            "password": "secret",
            "folder": "Sent",
            "timeout_seconds": 5,
        }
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
        # Minimal audit stubs so dispatch succeeds.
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
            "to": ["authority@example.com"],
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
        return app, service_calls

    def test_sent_append_failure_does_not_fail_external_notify(self) -> None:
        # Load real wrapper class methods onto a lightweight object is hard;
        # call the helper method from the loaded wrapper module instead.
        hassapi = types.ModuleType("hassapi")

        class Hass:  # noqa: D401
            pass

        hassapi.Hass = Hass
        sys.modules["hassapi"] = hassapi
        spec = importlib.util.spec_from_file_location("tested_imap_wrapper", WRAPPER_PATH)
        assert spec and spec.loader
        wrapper = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = wrapper
        spec.loader.exec_module(wrapper)

        app, _calls = self.make_app(imap_enabled=True)
        # Bind methods from real wrapper class
        app.__class__ = wrapper.OverflightMonitor  # type: ignore[misc]
        boom = mock.Mock(side_effect=RuntimeError("imap down"))
        app._imap_sent_mod = types.SimpleNamespace(append_external_mail_to_sent=boom)
        detail = wrapper.OverflightMonitor._append_external_mail_to_sent(
            app,
            message={"from": "Sender <sender@example.com>", "reply_to": ""},
            to_addrs=["authority@example.com"],
            subject="s",
            body="b",
        )
        self.assertTrue(detail.startswith("sent_append=failed:"))


if __name__ == "__main__":
    unittest.main()
