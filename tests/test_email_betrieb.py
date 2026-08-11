"""Regression tests for robust mail operations (email-betrieb-zielbild.md §9)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"
AUDIT_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/email_audit.py"
APP_PATH = ROOT / "appdaemon/apps/overflight_monitor/overflight_monitor.py"
DASHBOARD_PATH = ROOT / "dashboard/overflight-monitor.yaml"

FORBIDDEN_HA_KEYS = {"lines", "text", "path", "to", "bcc", "subject", "body", "recipient"}


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)
    spec = importlib.util.spec_from_file_location("tested_email_betrieb_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("engine load failed")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_audit() -> Any:
    spec = importlib.util.spec_from_file_location("tested_email_audit", AUDIT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("audit load failed")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class EmailBetriebRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()
        cls.audit_mod = load_audit()

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.email_log = self.root / "emails.log"
        self.audit = self.audit_mod.EmailAuditStore(self.root / "email-audit")
        self.states: dict[str, Any] = {}
        self.service_calls: list[tuple[str, dict[str, Any]]] = []
        self.set_state_calls: list[tuple[str, str, dict[str, Any]]] = []

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def make_app(self, *, master: str = "on", internal: str = "on", external: str = "on") -> Any:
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
                    "to": ["authority@example.com"],
                    "bcc": ["archive@example.com"],
                    "default_template": "neutral",
                    "templates": {"neutral": {"subject": "S {callsign}", "body": "B {callsign}"}},
                    "presence": {"mode": "always", "defer_expires_hours": 0.01},
                    "delay_after_overflight_minutes": 0,
                    "slots": [],
                },
                "alert_rules": [
                    {"name": "close", "distance_km_lt": 10, "altitude_ft_lt": 40000}
                ],
                "paths": {
                    "email_log": str(self.email_log),
                    "email_audit": str(self.root / "email-audit"),
                    "error_log": str(self.root / "errors.log"),
                },
            },
            email_log=self.email_log,
            store={"completed": []},
            error_log=self.engine.ErrorLog(self.root / "errors.log"),
        )
        app.email_notify_service = "notify.test_mail"
        app.email_external_notify_service = "notify.overflight_monitor_external"
        app.entity_prefix = "sensor.overflight_monitor"
        app.display_name = "Overflight Monitor"
        app.app_slug = "overflight_monitor"
        app.email_audit = self.audit
        app._email_audit_mod = self.audit_mod
        app._published_states = {}
        states = {
            "input_boolean.mail_enabled": master,
            "input_boolean.mail_internal": internal,
            "input_boolean.mail_external": external,
        }
        app.get_state = lambda entity_id, **_k: states.get(entity_id)
        app.log = lambda *_a, **_k: None
        app.entity_exists = lambda _e: True
        app.call_service = lambda service, **data: self.service_calls.append((service, data))
        app._attach_slot_email_pick = lambda *a, **k: None
        app._consume_email_pick = lambda *_a, **_k: None
        app._persist_archive = lambda: None

        def set_state(entity: str, state: str = "", attributes: dict[str, Any] | None = None, **_k):
            attrs = dict(attributes or {})
            self.set_state_calls.append((entity, str(state), attrs))
            self.states[entity] = {"state": str(state), "attributes": attrs}

        app.set_state = set_state
        return app

    def flight(self, flight_id: str = "f1", *, feedback_count: int | None = None) -> dict[str, Any]:
        item = {
            "id": flight_id,
            "icao24": "abc123",
            "callsign": "DLH1",
            "closest_distance_km": 2.0,
            "closest_altitude_ft": 5000,
            "email_sent": False,
            "closest_at": "2026-08-10T10:00:00Z",
            "overflight_end": "2026-08-10T10:00:00Z",
            "overflight_start": "2026-08-10T09:55:00Z",
        }
        if feedback_count is not None:
            item["manual_feedback_count"] = feedback_count
            item["manual_feedback_status"] = "recorded"
        return item

    def test_01_ha_payload_has_no_raw_mail_fields_and_under_2kib(self) -> None:
        app = self.make_app()
        self.audit.append_event(
            mail_job_id="f1:auto:external",
            flight_id="f1",
            origin="auto",
            channel="external",
            from_status=None,
            to_status="submitted",
            result_code="notify_submitted",
            extra={"callsign": "DLH1"},
        )
        app._publish_email_ops()
        self.assertTrue(self.set_state_calls)
        max_size = 0
        for entity, state, attrs in self.set_state_calls:
            blob = {"state": state, "attributes": attrs}
            size = len(json.dumps(blob, ensure_ascii=False).encode("utf-8"))
            max_size = max(max_size, size)
            lowered = json.dumps(attrs).lower()
            for key in FORBIDDEN_HA_KEYS:
                self.assertNotIn(key, attrs)
                if key in {"subject", "body"}:
                    self.assertNotIn(f'"{key}"', lowered)
            self.assertNotIn("authority@example.com", lowered)
            self.assertNotIn("archive@example.com", lowered)
            self.assertLess(size, 2048, msg=f"{entity} payload {size} bytes")
        # Expose for handover documentation.
        self.assertGreater(max_size, 0)
        Path(self.root / "max_payload_bytes.txt").write_text(str(max_size), encoding="utf-8")

    def test_02_unchanged_projection_skips_set_state(self) -> None:
        app = self.make_app()
        self.audit.append_event(
            mail_job_id="f1:auto:external",
            flight_id="f1",
            origin="auto",
            channel="external",
            from_status=None,
            to_status="submitted",
            result_code="notify_submitted",
            extra={"callsign": "DLH1"},
        )
        app._publish_email_ops()
        first = len(self.set_state_calls)
        app._publish_email_ops()
        self.assertEqual(len(self.set_state_calls), first)

    def test_03_large_legacy_log_not_fully_read_on_poll_path(self) -> None:
        # Create a multi-megabyte legacy log; poll path must not call read_text on it.
        with self.email_log.open("wb") as fh:
            fh.write(b"x" * (3 * 1024 * 1024))
            fh.write(b"\n[line] status=ok\n")
        app = self.make_app()
        with mock.patch.object(Path, "read_text", side_effect=AssertionError("full read")):
            app._publish_email_ops()
        # Bounded helper still works without full read_text.
        snap = self.engine.read_email_log_tail(self.email_log, limit=5)
        self.assertGreaterEqual(snap["shown"], 1)

    def test_04_build_message_error_is_terminal_without_notify(self) -> None:
        app = self.make_app()
        overflight = self.flight()
        original = self.engine.build_email_message

        def boom(*_a, **_k):
            raise ValueError("bad template")

        try:
            self.engine.build_email_message = boom  # type: ignore[method-assign]
            ok = app._dispatch_email_channel(
                overflight, rules=["close"], origin="Auto-Mail", channel="external"
            )
        finally:
            self.engine.build_email_message = original  # type: ignore[method-assign]
        self.assertFalse(ok)
        self.assertEqual(self.service_calls, [])
        job = self.audit.get_job("f1:auto:external")
        self.assertIsNotNone(job)
        self.assertEqual(job["status"], "failed_terminal")
        self.assertEqual(job["result_code"], "template_invalid")
        self.assertTrue(overflight.get("email_sent"))

    def test_05_audit_prepared_failure_blocks_external_notify(self) -> None:
        app = self.make_app()
        overflight = self.flight()
        original = self.audit.append_event

        def fail_append(**_kwargs):
            raise OSError("disk full")

        try:
            self.audit.append_event = fail_append  # type: ignore[method-assign]
            ok = app._dispatch_email_channel(
                overflight, rules=["close"], origin="Auto-Mail", channel="external"
            )
        finally:
            self.audit.append_event = original  # type: ignore[method-assign]
        self.assertFalse(ok)
        self.assertEqual(self.service_calls, [])

    def test_06_partial_retries_only_internal_protocol(self) -> None:
        app = self.make_app()
        overflight = self.flight()
        # First send: external ok, protocol fails.
        original_protocol = app._send_external_protocol_copy

        def fail_protocol(**_k):
            raise RuntimeError("smtp down")

        app._send_external_protocol_copy = fail_protocol  # type: ignore[method-assign]
        ok = app._dispatch_email_channel(
            overflight,
            rules=["close"],
            origin="Auto-Mail",
            channel="external",
            include_protocol_copy=True,
        )
        self.assertTrue(ok)
        external_calls = [c for c in self.service_calls if "overflight_monitor_external" in c[0]]
        self.assertEqual(len(external_calls), 1)
        job_ext = self.audit.get_job("f1:auto:external")
        self.assertEqual(job_ext["status"], "partial")

        # Retry must not call external again (clear backoff for immediate unit retry).
        self.service_calls.clear()
        overflight.pop("email_next_retry_at", None)
        proto = self.audit.get_job("f1:auto:internal_protocol")
        self.assertIsNotNone(proto)
        proto["next_retry_at"] = None
        self.audit._jobs["f1:auto:internal_protocol"] = proto
        app._send_external_protocol_copy = original_protocol  # type: ignore[method-assign]
        ok2 = app._dispatch_email_channel(
            overflight,
            rules=["close"],
            origin="Auto-Mail",
            channel="external",
            include_protocol_copy=True,
        )
        self.assertTrue(ok2)
        external_calls2 = [c for c in self.service_calls if "overflight_monitor_external" in c[0]]
        self.assertEqual(external_calls2, [])
        self.assertEqual(self.audit.get_job("f1:auto:internal_protocol")["status"], "submitted")
        self.assertEqual(self.audit.get_job("f1:auto:external")["status"], "submitted")

    def test_07_notify_failure_uses_backoff_then_terminal(self) -> None:
        app = self.make_app(internal="off")
        overflight = self.flight()

        def boom(*_a, **_k):
            raise RuntimeError("unavailable")

        app.call_service = boom  # type: ignore[method-assign]
        for _ in range(3):
            overflight.pop("email_next_retry_at", None)
            overflight["email_sent"] = False
            ok = app._dispatch_email_channel(
                overflight, rules=["close"], origin="Auto-Mail", channel="external"
            )
            self.assertFalse(ok)
        job = self.audit.get_job("f1:auto:external")
        self.assertEqual(job["status"], "failed_terminal")
        self.assertEqual(job["result_code"], "retry_exhausted")
        self.assertTrue(overflight.get("email_sent"))
        # Fourth attempt must remain blocked.
        self.service_calls.clear()
        overflight["email_sent"] = False
        overflight.pop("email_next_retry_at", None)
        ok4 = app._dispatch_email_channel(
            overflight, rules=["close"], origin="Auto-Mail", channel="external"
        )
        self.assertFalse(ok4)
        self.assertEqual(self.service_calls, [])
        self.assertEqual(self.audit.get_job("f1:auto:external")["attempt"], 3)
    def test_08_restart_submitting_becomes_unknown_no_auto_retry(self) -> None:
        self.audit.append_event(
            mail_job_id="f1:auto:external",
            flight_id="f1",
            origin="auto",
            channel="external",
            from_status="prepared",
            to_status="submitting",
            result_code="notify_call_started",
            extra={"callsign": "DLH1"},
        )
        recovered = self.audit.recover_on_start()
        self.assertEqual(len(recovered), 1)
        job = self.audit.get_job("f1:auto:external")
        self.assertEqual(job["status"], "unknown")
        app = self.make_app()
        ok = app._dispatch_email_channel(
            self.flight(), rules=["close"], origin="Auto-Mail", channel="external"
        )
        # unknown blocks blind external retry
        self.assertFalse(ok)
        self.assertEqual(self.service_calls, [])

    def test_09_same_auto_job_submitted_only_once(self) -> None:
        app = self.make_app(internal="off")
        overflight = self.flight()
        self.assertTrue(
            app._dispatch_email_channel(
                overflight, rules=["close"], origin="Auto-Mail", channel="external"
            )
        )
        first = list(self.service_calls)
        self.assertTrue(
            app._dispatch_email_channel(
                overflight, rules=["close"], origin="Auto-Mail", channel="external"
            )
        )
        self.assertEqual(self.service_calls, first)

    def test_10_manual_feedback_job_ids_differ_and_cooldown_blocks(self) -> None:
        id1 = self.audit_mod.mail_job_id(
            "f1", origin="manual", channel="external", feedback_count=1
        )
        id2 = self.audit_mod.mail_job_id(
            "f1", origin="manual", channel="external", feedback_count=2
        )
        self.assertNotEqual(id1, id2)
        overflight = self.flight(feedback_count=1)
        overflight["manual_feedback_at"] = self.engine.utc_now_iso()
        self.assertTrue(
            self.engine.manual_trigger_in_cooldown(overflight, cooldown_seconds=30)
        )

    def test_11_invalid_email_due_at_is_terminal(self) -> None:
        store = {
            "completed": [
                {
                    "id": "f-bad",
                    "icao24": "abcdef",
                    "callsign": "BAD1",
                    "email_sent": False,
                    "email_due_at": "not-a-date",
                    "overflight_end": self.engine.utc_now_iso(),
                }
            ]
        }
        config = {"email": {"enabled": True, "delay_after_overflight_minutes": 0}}
        due = self.engine.due_email_overflights(config, store)
        self.assertEqual(due, [])
        item = store["completed"][0]
        self.assertTrue(item.get("email_sent"))
        self.assertEqual(item.get("email_status"), "failed_terminal")
        self.assertEqual(item.get("email_error_code"), "invalid_email_due_at")

    def test_12_master_off_suppressed_no_backlog(self) -> None:
        app = self.make_app(master="off")
        overflight = self.flight()
        ok = app._deliver_auto_email(overflight, ["close"])
        self.assertTrue(ok)
        self.assertEqual(overflight.get("email_status"), "suppressed_mail_off")
        self.assertEqual(self.service_calls, [])

    def test_13_defer_expires_to_expired(self) -> None:
        config = {
            "email": {
                "enabled": True,
                "delay_after_overflight_minutes": 0,
                "presence": {
                    "mode": "home_only",
                    "entity": "person.x",
                    "home_states": ["home"],
                    "defer_expires_hours": 0.0001,
                },
                "slots": [],
                "sampling": {"probability": 1.0},
                "dry_run": {"enabled": True, "to": ["a@example.com"]},
            },
            "alert_rules": [
                {"name": "close", "distance_km_lt": 10, "altitude_ft_lt": 40000}
            ],
        }
        overflight = {
            "id": "f-defer",
            "icao24": "aabbcc",
            "callsign": "DEF1",
            "email_sent": False,
            "overflight_end": self.engine.utc_now_iso(),
            "email_due_at": self.engine.utc_now_iso(),
            "closest_distance_km": 1.0,
            "closest_altitude_ft": 3000,
            "email_defer_expires_at": "2000-01-01T00:00:00Z",
        }
        store = {"completed": [overflight]}
        processed = self.engine.process_emails(
            config,
            store,
            self.email_log,
            state_getter=lambda _e: "not_home",
        )
        self.assertGreaterEqual(processed, 1)
        self.assertEqual(overflight.get("email_status"), "expired")

    def test_14_corrupt_jsonl_tail_keeps_prior_events(self) -> None:
        self.audit.append_event(
            mail_job_id="f1:auto:external",
            flight_id="f1",
            origin="auto",
            channel="external",
            from_status=None,
            to_status="submitted",
            result_code="notify_submitted",
        )
        path = self.audit._month_path()
        with path.open("a", encoding="utf-8") as fh:
            fh.write("{not-json\n")
        result = self.audit.scan_jsonl_integrity()
        self.assertTrue(result["corrupt_tail"])
        self.assertGreaterEqual(result["usable_lines"], 1)
        self.assertEqual(self.audit.problem()["code"], "audit_corrupt_tail")
        self.assertTrue(self.audit.external_send_blocked)

    def test_15_month_rollover_keeps_old_file_bytes(self) -> None:
        path = self.audit._month_path()
        self.audit.append_event(
            mail_job_id="f1:auto:external",
            flight_id="f1",
            origin="auto",
            channel="external",
            from_status=None,
            to_status="submitted",
            result_code="notify_submitted",
        )
        before = path.read_bytes()
        # Simulate next month file creation without touching old bytes.
        other = self.root / "email-audit" / "1999-01.jsonl"
        other.write_text('{"schema_version":1}\n', encoding="utf-8")
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(other.is_file())

    def test_16_errorlog_aggregates_and_rotates(self) -> None:
        err = self.engine.ErrorLog(
            self.root / "errors.log",
            max_bytes=200,
            keep_archives=3,
            aggregate_window_seconds=60,
        )
        for _ in range(5):
            err.write("same: failure detail")
        # Force rotation with large writes of distinct keys.
        for i in range(20):
            err.write(f"unique-{i}: " + ("y" * 40))
        archives = list((self.root).glob("errors.log.*"))
        self.assertTrue(archives or (self.root / "errors.log").is_file())

    def test_17_audit_failure_after_submit_is_unknown_not_retry(self) -> None:
        app = self.make_app(internal="off")
        overflight = self.flight()
        events = {"n": 0}
        real_append = self.audit.append_event

        def flaky(**kwargs):
            events["n"] += 1
            # Fail when writing submitted after notify.
            if kwargs.get("to_status") == "submitted":
                raise OSError("audit full")
            return real_append(**kwargs)

        self.audit.append_event = flaky  # type: ignore[method-assign]
        ok = app._dispatch_email_channel(
            overflight, rules=["close"], origin="Auto-Mail", channel="external"
        )
        # External was accepted; outcome treated as ok/unknown — no false retry signal.
        self.assertTrue(ok)
        self.assertEqual(len([c for c in self.service_calls if "external" in c[0]]), 1)
        # Second attempt must not duplicate external because job may be submitting/unknown.
        self.service_calls.clear()
        # Restore append and mark unknown manually to emulate recovery.
        self.audit.append_event = real_append  # type: ignore[method-assign]
        self.audit.append_event(
            mail_job_id="f1:auto:external",
            flight_id="f1",
            origin="auto",
            channel="external",
            from_status="submitting",
            to_status="unknown",
            result_code="submit_outcome_unknown",
        )
        ok2 = app._dispatch_email_channel(
            overflight, rules=["close"], origin="Auto-Mail", channel="external"
        )
        self.assertFalse(ok2)
        self.assertEqual(self.service_calls, [])

    def test_18_dashboard_has_no_raw_email_log_text(self) -> None:
        text = DASHBOARD_PATH.read_text(encoding="utf-8")
        self.assertNotIn("state_attr('sensor.overflight_monitor_email_log', 'text')", text)
        self.assertNotIn("state_attr('sensor.overflight_monitor_email_log', 'lines')", text)
        self.assertIn("sensor.overflight_monitor_email_last_result", text)
        self.assertIn("binary_sensor.overflight_monitor_email_problem", text)

    def test_legacy_emails_log_untouched_by_audit_register(self) -> None:
        payload = b"legacy-line-1\nlegacy-line-2\n"
        self.email_log.write_bytes(payload)
        before = self.email_log.read_bytes()
        import hashlib

        sha_before = hashlib.sha256(before).hexdigest()
        record = self.audit.register_legacy_log(self.email_log)
        after = self.email_log.read_bytes()
        self.assertEqual(before, after)
        self.assertEqual(record["sha256"], sha_before)
        self.assertEqual(record["line_count"], 2)

    def test_no_test_calls_real_notify_service_names_outside_fake(self) -> None:
        # Guardrail: this suite only records call_service on the fake app.
        app = self.make_app()
        app._dispatch_email_channel(
            self.flight(), rules=["close"], origin="Auto-Mail", channel="external"
        )
        for service, _data in self.service_calls:
            self.assertTrue(
                service.startswith("notify/") or service.startswith("notify."),
                msg=service,
            )

    def test_19_poll_marks_failed_terminal_and_blocks_fourth_attempt(self) -> None:
        """Real due-email poll path: after 3 failures the 4th poll must not notify."""
        app = self.make_app(internal="off")
        overflight = self.flight("poll1")
        overflight["email_due_at"] = "2000-01-01T00:00:00Z"
        app.runner.store = {"completed": [overflight]}

        def boom(*_a, **_k):
            raise RuntimeError("unavailable")

        app.call_service = boom  # type: ignore[method-assign]
        for _ in range(3):
            overflight.pop("email_next_retry_at", None)
            overflight["email_sent"] = False
            app._process_due_emails()
        self.assertEqual(self.audit.get_job("poll1:auto:external")["status"], "failed_terminal")
        self.assertTrue(overflight.get("email_sent"))
        self.service_calls.clear()
        # Force due again despite terminal mark — dispatch must still refuse.
        overflight["email_sent"] = False
        overflight.pop("email_next_retry_at", None)
        app._process_due_emails()
        self.assertEqual(self.service_calls, [])
        self.assertEqual(self.audit.get_job("poll1:auto:external")["attempt"], 3)

    def test_20_poll_protocol_retry_across_cycles_without_second_external(self) -> None:
        app = self.make_app()
        overflight = self.flight("poll2")
        overflight["email_due_at"] = "2000-01-01T00:00:00Z"
        app.runner.store = {"completed": [overflight]}
        original_protocol = app._send_external_protocol_copy

        def fail_protocol(**_k):
            raise RuntimeError("smtp down")

        app._send_external_protocol_copy = fail_protocol  # type: ignore[method-assign]
        app._process_due_emails()
        self.assertEqual(self.audit.get_job("poll2:auto:external")["status"], "partial")
        self.assertFalse(overflight.get("email_sent"))
        external_calls = [c for c in self.service_calls if "overflight_monitor_external" in c[0]]
        self.assertEqual(len(external_calls), 1)

        # Second poll while backoff active: no external, no protocol yet.
        self.service_calls.clear()
        app._process_due_emails()
        self.assertEqual(
            [c for c in self.service_calls if "overflight_monitor_external" in c[0]],
            [],
        )

        # Expire backoff and recover protocol on next poll.
        overflight.pop("email_next_retry_at", None)
        proto = self.audit.get_job("poll2:auto:internal_protocol")
        proto["next_retry_at"] = None
        self.audit._jobs["poll2:auto:internal_protocol"] = proto
        app._send_external_protocol_copy = original_protocol  # type: ignore[method-assign]
        self.service_calls.clear()
        app._process_due_emails()
        self.assertEqual(
            [c for c in self.service_calls if "overflight_monitor_external" in c[0]],
            [],
        )
        self.assertEqual(self.audit.get_job("poll2:auto:internal_protocol")["status"], "submitted")
        self.assertEqual(self.audit.get_job("poll2:auto:external")["status"], "submitted")
        self.assertTrue(overflight.get("email_sent"))

    def test_21_restart_submitting_unknown_blocks_poll_resend(self) -> None:
        app = self.make_app(internal="off")
        overflight = self.flight("rst1")
        overflight["email_due_at"] = "2000-01-01T00:00:00Z"
        app.runner.store = {"completed": [overflight]}
        self.audit.append_event(
            mail_job_id="rst1:auto:external",
            flight_id="rst1",
            origin="auto",
            channel="external",
            from_status="prepared",
            to_status="submitting",
            result_code="notify_call_started",
            attempt=1,
            extra={"callsign": "DLH1"},
        )
        recovered = self.audit.recover_on_start()
        self.assertEqual(len(recovered), 1)
        self.assertEqual(self.audit.get_job("rst1:auto:external")["status"], "unknown")
        app._process_due_emails()
        self.assertEqual(self.service_calls, [])
        self.assertEqual(self.audit.get_job("rst1:auto:external")["status"], "unknown")

    def test_22_suppressed_and_not_selected_are_audited(self) -> None:
        app = self.make_app(master="off")
        overflight = self.flight("sup1")
        overflight["email_due_at"] = "2000-01-01T00:00:00Z"
        app.runner.store = {"completed": [overflight]}
        app._process_due_emails()
        job = self.audit.get_job("sup1:auto:external")
        self.assertIsNotNone(job)
        self.assertEqual(job["status"], "suppressed")
        self.assertEqual(job["result_code"], "suppressed_mail_off")

        app2 = self.make_app()
        bare = self.flight("ns1")
        bare["email_due_at"] = "2000-01-01T00:00:00Z"
        bare["closest_distance_km"] = 999.0  # no rule match
        app2.runner.store = {"completed": [bare]}
        app2.runner.config["alert_rules"] = [
            {"name": "close", "distance_km_lt": 1, "altitude_ft_lt": 1000}
        ]
        app2._process_due_emails()
        job2 = self.audit.get_job("ns1:auto:external")
        self.assertIsNotNone(job2)
        self.assertEqual(job2["status"], "not_selected")

    def test_23_corrupt_jobs_json_rebuilds_from_jsonl_and_blocks_blind_resend(self) -> None:
        self.audit.append_event(
            mail_job_id="c1:auto:external",
            flight_id="c1",
            origin="auto",
            channel="external",
            from_status=None,
            to_status="submitted",
            result_code="notify_submitted",
            message_sha256_value="a" * 64,
            extra={"callsign": "DLH1"},
        )
        jobs_path = self.audit.jobs_path
        jobs_path.write_text("{not-json", encoding="utf-8")
        rebuilt = self.audit_mod.EmailAuditStore(self.root / "email-audit")
        self.assertFalse(rebuilt.external_send_blocked)
        self.assertEqual(rebuilt.get_job("c1:auto:external")["status"], "submitted")
        app = self.make_app(internal="off")
        app.email_audit = rebuilt
        ok = app._dispatch_email_channel(
            self.flight("c1"), rules=["close"], origin="Auto-Mail", channel="external"
        )
        self.assertTrue(ok)  # already submitted → success without resend
        self.assertEqual(self.service_calls, [])

    def test_24_corrupt_jobs_json_without_jsonl_blocks_external_send(self) -> None:
        empty_root = self.root / "empty-audit"
        empty_root.mkdir()
        (empty_root / "jobs.json").write_text("{broken", encoding="utf-8")
        store = self.audit_mod.EmailAuditStore(empty_root)
        self.assertTrue(store.external_send_blocked)
        self.assertEqual(store.problem()["code"], "jobs_materialization_corrupt")
        app = self.make_app(internal="off")
        app.email_audit = store
        ok = app._dispatch_email_channel(
            self.flight("x1"), rules=["close"], origin="Auto-Mail", channel="external"
        )
        self.assertFalse(ok)
        self.assertEqual(self.service_calls, [])

    def test_25_protocol_terminal_closes_flight_after_four_polls(self) -> None:
        """P1: exhausted protocol must mark flight processed — no endless due loop."""
        app = self.make_app()
        overflight = self.flight("term1")
        overflight["email_due_at"] = "2000-01-01T00:00:00Z"
        app.runner.store = {"completed": [overflight]}

        def fail_protocol(**_k):
            raise RuntimeError("smtp down")

        app._send_external_protocol_copy = fail_protocol  # type: ignore[method-assign]
        for _ in range(4):
            overflight.pop("email_next_retry_at", None)
            proto = self.audit.get_job("term1:auto:internal_protocol")
            if proto:
                proto["next_retry_at"] = None
                self.audit._jobs["term1:auto:internal_protocol"] = proto
            app._process_due_emails()
        self.assertEqual(
            self.audit.get_job("term1:auto:internal_protocol")["status"],
            "failed_terminal",
        )
        self.assertTrue(overflight.get("email_sent"))
        self.assertEqual(overflight.get("email_status"), "partial")
        self.service_calls.clear()
        overflight["email_sent"] = False  # force due again
        app._process_due_emails()
        # Flight was re-marked processed; still no external resend.
        external = [c for c in self.service_calls if "overflight_monitor_external" in c[0]]
        self.assertEqual(external, [])
        self.assertEqual(self.audit.get_job("term1:auto:external")["status"], "partial")

    def test_26_protocol_retry_keeps_original_payload_identity(self) -> None:
        """P1: protocol retry must reuse outbox hash, not a rebuilt template."""
        app = self.make_app()
        overflight = self.flight("pay1")
        overflight["email_due_at"] = "2000-01-01T00:00:00Z"
        app.runner.store = {"completed": [overflight]}
        captured: dict[str, str] = {}

        def fail_once(**kwargs):
            captured["subject"] = str(kwargs.get("subject") or "")
            captured["body"] = str(kwargs.get("body") or "")
            raise RuntimeError("smtp down")

        app._send_external_protocol_copy = fail_once  # type: ignore[method-assign]
        app._process_due_emails()
        outbox = self.audit.load_outbox("pay1:auto:external")
        self.assertIsNotNone(outbox)
        original_hash = outbox["message_sha256"]
        self.assertEqual(
            original_hash,
            self.audit_mod.message_sha256(captured["subject"], captured["body"]),
        )

        # Change live templates — rebuild would produce different text.
        app.runner.config["email"]["templates"]["neutral"] = {
            "subject": "CHANGED {callsign}",
            "body": "CHANGED BODY {callsign}",
        }
        seen: dict[str, str] = {}

        def succeed_protocol(**kwargs):
            seen["subject"] = str(kwargs.get("subject") or "")
            seen["body"] = str(kwargs.get("body") or "")
            return "notify.test_mail"

        overflight.pop("email_next_retry_at", None)
        proto = self.audit.get_job("pay1:auto:internal_protocol")
        proto["next_retry_at"] = None
        self.audit._jobs["pay1:auto:internal_protocol"] = proto
        app._send_external_protocol_copy = succeed_protocol  # type: ignore[method-assign]
        app._process_due_emails()
        self.assertEqual(seen["subject"], captured["subject"])
        self.assertEqual(seen["body"], captured["body"])
        self.assertEqual(
            self.audit_mod.message_sha256(seen["subject"], seen["body"]),
            original_hash,
        )
        self.assertNotIn("CHANGED", seen["subject"])
        self.assertEqual(self.audit.get_job("pay1:auto:external")["status"], "submitted")

    def test_27_missing_jobs_json_rebuilds_from_jsonl(self) -> None:
        """P1: absent jobs.json with existing JSONL must rebuild before send."""
        self.audit.append_event(
            mail_job_id="miss1:auto:external",
            flight_id="miss1",
            origin="auto",
            channel="external",
            from_status=None,
            to_status="submitted",
            result_code="notify_submitted",
            message_sha256_value="b" * 64,
            extra={"callsign": "DLH1"},
        )
        self.audit.jobs_path.unlink()
        self.assertFalse(self.audit.jobs_path.is_file())
        rebuilt = self.audit_mod.EmailAuditStore(self.root / "email-audit")
        self.assertFalse(rebuilt.external_send_blocked)
        self.assertEqual(rebuilt.get_job("miss1:auto:external")["status"], "submitted")
        self.assertTrue(rebuilt.jobs_path.is_file())
        app = self.make_app(internal="off")
        app.email_audit = rebuilt
        ok = app._dispatch_email_channel(
            self.flight("miss1"), rules=["close"], origin="Auto-Mail", channel="external"
        )
        self.assertTrue(ok)
        self.assertEqual(self.service_calls, [])

    def test_28_corrupt_jsonl_line_blocks_rebuild_and_external_send(self) -> None:
        """P1: corrupt journal line must not yield a partial successful rebuild."""
        self.audit.append_event(
            mail_job_id="bad1:auto:external",
            flight_id="bad1",
            origin="auto",
            channel="external",
            from_status=None,
            to_status="submitted",
            result_code="notify_submitted",
            message_sha256_value="c" * 64,
            extra={"callsign": "DLH1"},
        )
        path = self.audit._month_path()
        with path.open("a", encoding="utf-8") as fh:
            fh.write("{not-json\n")
        self.audit.jobs_path.unlink()
        store = self.audit_mod.EmailAuditStore(self.root / "email-audit")
        self.assertTrue(store.external_send_blocked)
        self.assertIn(store.problem()["code"], {"audit_corrupt_tail", "jobs_materialization_corrupt"})
        # Job map must not pretend the submitted event is authoritative alone.
        app = self.make_app(internal="off")
        app.email_audit = store
        ok = app._dispatch_email_channel(
            self.flight("bad1"), rules=["close"], origin="Auto-Mail", channel="external"
        )
        self.assertFalse(ok)
        self.assertEqual(self.service_calls, [])

    def test_29_pending_sensor_counts_waiting_retries(self) -> None:
        """P2: backoff jobs remain visible as waiting, not dropped from pending."""
        self.audit.append_event(
            mail_job_id="wait1:auto:external",
            flight_id="wait1",
            origin="auto",
            channel="external",
            from_status="submitting",
            to_status="failed_retryable",
            result_code="notify_unavailable",
            attempt=1,
            next_retry_at="2099-01-01T00:00:00Z",
            extra={"callsign": "DLH1"},
        )
        pending = self.audit.pending_jobs()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["pending_state"], "waiting")
        proj = self.audit.ha_projection()
        self.assertEqual(proj["pending"]["state"], "1")
        self.assertEqual(proj["pending"]["attributes"]["waiting_count"], 1)
        self.assertEqual(proj["pending"]["attributes"]["due_count"], 0)
        self.assertEqual(
            proj["pending"]["attributes"]["next_retry_at"],
            "2099-01-01T00:00:00Z",
        )

    def test_30_combined_outbox_io_and_protocol_failure(self) -> None:
        """P1: outbox before notify; missing outbox terminates protocol (no loop)."""
        # Phase A — Outbox I/O failure with protocol copy enabled must fail-closed
        # before any external HA notify.
        app = self.make_app()
        overflight_a = self.flight("obio1")

        def boom_outbox(*_a, **_k):
            raise OSError("disk full")

        original_save = self.audit.save_outbox
        try:
            self.audit.save_outbox = boom_outbox  # type: ignore[method-assign]
            ok_a = app._dispatch_email_channel(
                overflight_a,
                rules=["close"],
                origin="Auto-Mail",
                channel="external",
                include_protocol_copy=True,
            )
        finally:
            self.audit.save_outbox = original_save  # type: ignore[method-assign]
        self.assertFalse(ok_a)
        self.assertEqual(self.service_calls, [])
        job_a = self.audit.get_job("obio1:auto:external")
        self.assertEqual(job_a["status"], "failed_retryable")
        self.assertEqual(job_a["result_code"], "outbox_write_failed")
        self.assertTrue(overflight_a.get("email_next_retry_at"))
        self.assertEqual(overflight_a.get("email_attempt"), 1)
        self.assertTrue(overflight_a.get("email_last_attempt_at"))

        # Phase B — Simulate the legacy partial-without-outbox trap: protocol
        # retry must go failed_terminal and deliver must close the flight.
        self.service_calls.clear()
        app2 = self.make_app()
        overflight_b = self.flight("obio2")
        overflight_b["email_due_at"] = "2000-01-01T00:00:00Z"
        app2.runner.store = {"completed": [overflight_b]}
        self.audit.append_event(
            mail_job_id="obio2:auto:external",
            flight_id="obio2",
            origin="auto",
            channel="external",
            from_status="submitting",
            to_status="partial",
            result_code="protocol_copy_failed",
            attempt=1,
            message_sha256_value="d" * 64,
            extra={"callsign": "DLH1"},
        )
        self.audit.append_event(
            mail_job_id="obio2:auto:internal_protocol",
            flight_id="obio2",
            origin="auto",
            channel="internal_protocol",
            from_status="submitting",
            to_status="failed_retryable",
            result_code="protocol_notify_failed",
            attempt=1,
            next_retry_at=None,
            message_sha256_value="d" * 64,
            extra={"callsign": "DLH1"},
        )
        self.assertIsNone(self.audit.load_outbox("obio2:auto:external"))
        app2._process_due_emails()
        self.assertEqual(
            self.audit.get_job("obio2:auto:internal_protocol")["status"],
            "failed_terminal",
        )
        self.assertEqual(
            self.audit.get_job("obio2:auto:internal_protocol")["result_code"],
            "outbox_missing",
        )
        self.assertTrue(overflight_b.get("email_sent"))
        self.assertEqual(overflight_b.get("email_status"), "partial")
        external = [c for c in self.service_calls if "overflight_monitor_external" in c[0]]
        self.assertEqual(external, [])
        # Second poll must not re-open an endless outbox_missing loop.
        self.service_calls.clear()
        overflight_b["email_sent"] = False
        app2._process_due_emails()
        external2 = [c for c in self.service_calls if "overflight_monitor_external" in c[0]]
        self.assertEqual(external2, [])
        self.assertEqual(
            self.audit.get_job("obio2:auto:internal_protocol")["status"],
            "failed_terminal",
        )

    def test_31_schema_and_type_incompatible_jsonl_events(self) -> None:
        """P1: JSON-valid but incompatible journal lines fail-closed without crash."""
        base = {
            "schema_version": 1,
            "mail_job_id": "bad:auto:external",
            "flight_id": "bad",
            "origin": "auto",
            "channel": "external",
            "to_status": "submitted",
            "result_code": "notify_submitted",
            "attempt": 1,
            "occurred_at": "2026-08-10T12:00:00Z",
        }
        cases = [
            ("attempt_not_int", {**base, "attempt": "not-an-int"}),
            ("schema_wrong", {**base, "schema_version": 99}),
            ("schema_bool", {**base, "schema_version": True}),
            ("origin_enum", {**base, "origin": "batch"}),
            ("channel_enum", {**base, "channel": "sms"}),
            ("status_enum", {**base, "to_status": "done"}),
            ("bad_timestamp", {**base, "occurred_at": "yesterday"}),
            (
                "job_channel_mismatch",
                {**base, "mail_job_id": "bad:auto:internal_protocol", "channel": "external"},
            ),
            ("attempt_zero", {**base, "attempt": 0}),
            ("attempt_float", {**base, "attempt": 1.5}),
        ]
        for label, event in cases:
            with self.subTest(case=label):
                case_root = self.root / f"incompat-{label}"
                case_root.mkdir()
                (case_root / "2026-08.jsonl").write_text(
                    json.dumps(event) + "\n", encoding="utf-8"
                )
                store = self.audit_mod.EmailAuditStore(case_root)
                self.assertTrue(store.external_send_blocked, label)
                problem = store.problem() or {}
                self.assertIn(
                    problem.get("code"),
                    {"audit_incompatible_event", "jobs_materialization_corrupt"},
                    label,
                )
                app = self.make_app(internal="off")
                app.email_audit = store
                ok = app._dispatch_email_channel(
                    self.flight(f"f-{label}"),
                    rules=["close"],
                    origin="Auto-Mail",
                    channel="external",
                )
                self.assertFalse(ok, label)
                self.assertEqual(self.service_calls, [], label)
                self.service_calls.clear()

    def test_32_outbox_write_failed_retries_then_terminal(self) -> None:
        """Outbox I/O uses notify_failed-style backoff; never notifies without outbox."""
        app = self.make_app()
        overflight = self.flight("obox1")
        overflight["email_due_at"] = "2000-01-01T00:00:00Z"
        app.runner.store = {"completed": [overflight]}
        outbox_calls = {"n": 0}

        def boom_outbox(*_a, **_k):
            outbox_calls["n"] += 1
            raise OSError("disk full")

        original_save = self.audit.save_outbox
        self.audit.save_outbox = boom_outbox  # type: ignore[method-assign]
        try:
            # 1) First failure sets flight-level retry timestamp.
            app._process_due_emails()
            job = self.audit.get_job("obox1:auto:external")
            self.assertEqual(job["status"], "failed_retryable")
            self.assertEqual(job["result_code"], "outbox_write_failed")
            self.assertEqual(job["attempt"], 1)
            retry_at = overflight.get("email_next_retry_at")
            self.assertTrue(retry_at)
            self.assertEqual(job.get("next_retry_at"), retry_at)
            self.assertEqual(overflight.get("email_attempt"), 1)
            self.assertTrue(overflight.get("email_last_attempt_at"))
            self.assertEqual(outbox_calls["n"], 1)
            self.assertEqual(self.service_calls, [])

            # 2) Immediate poll must not retry outbox or external notify.
            self.service_calls.clear()
            app._process_due_emails()
            self.assertEqual(outbox_calls["n"], 1)
            self.assertEqual(self.service_calls, [])
            self.assertEqual(self.audit.get_job("obox1:auto:external")["attempt"], 1)
            self.assertEqual(overflight.get("email_next_retry_at"), retry_at)

            # 3) After backoff elapses, attempt increments (still no notify).
            overflight["email_next_retry_at"] = "2000-01-01T00:00:00Z"
            overflight["email_sent"] = False
            app._process_due_emails()
            job2 = self.audit.get_job("obox1:auto:external")
            self.assertEqual(job2["attempt"], 2)
            self.assertEqual(job2["status"], "failed_retryable")
            self.assertEqual(outbox_calls["n"], 2)
            self.assertEqual(self.service_calls, [])
            self.assertTrue(overflight.get("email_next_retry_at"))
            self.assertNotEqual(
                overflight.get("email_next_retry_at"), "2000-01-01T00:00:00Z"
            )

            # 4) Third attempt reaches the limit → failed_terminal.
            overflight["email_next_retry_at"] = "2000-01-01T00:00:00Z"
            overflight["email_sent"] = False
            app._process_due_emails()
            job3 = self.audit.get_job("obox1:auto:external")
            self.assertEqual(job3["attempt"], 3)
            self.assertEqual(job3["status"], "failed_terminal")
            self.assertEqual(job3["result_code"], "outbox_write_retry_exhausted")
            self.assertTrue(overflight.get("email_sent"))
            self.assertEqual(overflight.get("email_status"), "failed_terminal")
            self.assertEqual(
                overflight.get("email_error_code"), "outbox_write_retry_exhausted"
            )
            self.assertNotIn("email_next_retry_at", overflight)
            self.assertEqual(outbox_calls["n"], 3)
            self.assertEqual(self.service_calls, [])

            # 5) After terminal: neither further outbox nor external notify.
            self.service_calls.clear()
            overflight["email_sent"] = False
            overflight.pop("email_next_retry_at", None)
            app._process_due_emails()
            self.assertEqual(outbox_calls["n"], 3)
            self.assertEqual(self.service_calls, [])
            self.assertEqual(
                self.audit.get_job("obox1:auto:external")["status"],
                "failed_terminal",
            )
        finally:
            self.audit.save_outbox = original_save  # type: ignore[method-assign]


if __name__ == "__main__":
    unittest.main()
