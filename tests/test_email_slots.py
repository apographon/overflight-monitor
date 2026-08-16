from __future__ import annotations

import importlib.util
import json
import random
import re
import sys
import types
import unittest
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"
TEXTS_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/email_texts.site.json"
if not TEXTS_PATH.is_file():
    TEXTS_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/email_texts.json.example"
LOCAL_TZ = ZoneInfo("Europe/Berlin")


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)

    spec = importlib.util.spec_from_file_location("tested_email_slots_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def base_slots() -> list[dict[str, Any]]:
    return [
        {"id": "nachtflugverbot", "start_hour": 0, "end_hour": 6, "max_emails_per_day": 5},
        {"id": "morning", "start_hour": 6, "end_hour": 8, "max_emails_per_day": 3},
        {"id": "day", "start_hour": 8, "end_hour": 15, "max_emails_per_day": 5},
        {"id": "afternoon", "start_hour": 15, "end_hour": 18, "max_emails_per_day": 4},
        {"id": "evening", "start_hour": 18, "end_hour": 21, "max_emails_per_day": 4},
        {"id": "night", "start_hour": 21, "end_hour": 24, "max_emails_per_day": 3},
    ]


class EmailSlotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def config(self, **email_extra: Any) -> dict[str, Any]:
        email = {
            "enabled": True,
            "delay_after_overflight_minutes": 0,
            "texts_file": str(TEXTS_PATH),
            "sampling": {"probability": 1.0, "max_per_slot_per_day": 3},
            "presence": {"mode": "always"},
            "slots": base_slots(),
            "dry_run": {"enabled": True, "to": ["oliver@example.com"]},
            "footer": "Signatur",
            "templates": {"neutral": {"subject": "legacy {callsign}", "body": "legacy"}},
            "default_template": "neutral",
        }
        email.update(email_extra)
        return {
            "email": email,
            "alert_rules": [
                {"name": "Very close and low", "distance_km_lt": 4, "altitude_ft_lt": 6000}
            ],
            "location": {"name": "Poing"},
        }

    def overflight(self, *, hour: int, minute: int = 15, day: date | None = None) -> dict[str, Any]:
        when = datetime(
            (day or date.today()).year,
            (day or date.today()).month,
            (day or date.today()).day,
            hour,
            minute,
            tzinfo=LOCAL_TZ,
        )
        iso = when.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {
            "icao24": "abc123",
            "callsign": "TEST1",
            "closest_distance_km": 1.0,
            "closest_altitude_ft": 3000,
            "closest_at": iso,
            "overflight_end": iso,
            "email_sent": False,
        }

    def test_texts_file_has_balanced_expanded_corpus(self) -> None:
        texts = self.engine.load_email_texts(self.config())
        slots = texts["slots"]
        self.assertEqual(
            set(slots),
            {"nachtflugverbot", "morning", "day", "afternoon", "evening", "night"},
        )
        for slot_id, entry in slots.items():
            with self.subTest(slot_id=slot_id):
                self.assertEqual(len(entry["templates"]), 34)
                tones = [template["tone"] for template in entry["templates"]]
                self.assertEqual(tones.count("freundlich"), 9)
                self.assertEqual(tones.count("neutral"), 9)
                self.assertEqual(tones.count("humorig"), 8)
                self.assertEqual(tones.count("leicht_genervt"), 8)

        templates = [
            template
            for entry in slots.values()
            for template in entry["templates"]
        ]
        ids = [template["id"] for template in templates]
        self.assertEqual(len(ids), 204)
        self.assertEqual(len(ids), len(set(ids)))
        expected_placeholders = {"{callsign}", "{date}", "{time}", "{altitude_ft}"}
        for template in templates:
            with self.subTest(template_id=template["id"]):
                self.assertFalse(re.findall(r"\{[^{}]+\}", template["subject"]))
                self.assertEqual(
                    set(re.findall(r"\{[^{}]+\}", template["body"])),
                    expected_placeholders,
                )

    def test_intentional_minor_typos_are_sparse_and_body_only(self) -> None:
        texts = json.loads(TEXTS_PATH.read_text(encoding="utf-8"))
        templates = {
            template["id"]: template
            for entry in texts["slots"].values()
            for template in entry["templates"]
        }
        intentional = {
            "nachtflugverbot_humorig_8": "deutlcih",
            "morning_neutral_9": "morgendiche",
            "day_leicht_genervt_8": "widerholt",
            "afternoon_humorig_8": "vieleicht",
            "evening_freundlich_9": "Rüchsicht",
            "night_leicht_genervt_8": "mittlerweie",
        }
        corpus = "\n".join(template["body"] for template in templates.values())
        for template_id, typo in intentional.items():
            with self.subTest(template_id=template_id):
                self.assertIn(typo, templates[template_id]["body"])
                self.assertNotIn(typo, templates[template_id]["subject"])
                self.assertEqual(corpus.count(typo), 1)

    def test_find_email_slot_covers_full_day(self) -> None:
        cfg = self.config()
        mapping = {
            1: "nachtflugverbot",
            7: "morning",
            12: "day",
            16: "afternoon",
            19: "evening",
            22: "night",
        }
        for hour, expected in mapping.items():
            when = datetime(2026, 7, 29, hour, 0, tzinfo=LOCAL_TZ)
            slot = self.engine.find_email_slot(cfg, when)
            self.assertIsNotNone(slot)
            assert slot is not None
            self.assertEqual(slot["id"], expected)

    def test_presence_home_only_defers_when_away(self) -> None:
        cfg = self.config(
            presence={
                "mode": "home_only",
                "entity": "device_tracker.phone",
                "home_states": ["home"],
            }
        )
        decision = self.engine.evaluate_presence_policy(
            cfg,
            state_getter=lambda _entity: "not_home",
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "not_home")
        self.assertFalse(decision.terminal)

        allowed = self.engine.evaluate_presence_policy(
            cfg,
            state_getter=lambda _entity: "home",
        )
        self.assertTrue(allowed.allowed)

    def test_slot_quota_skips_after_limit(self) -> None:
        cfg = self.config()
        today = date.today()
        morning = datetime(today.year, today.month, today.day, 5, 10, tzinfo=LOCAL_TZ)
        morning_iso = morning.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        store = {
            "completed": [
                {
                    "icao24": "x",
                    "callsign": "OLD1",
                    "closest_at": morning_iso,
                    "overflight_end": morning_iso,
                    "email_sent": True,
                    "email_slot_id": "morning",
                    "email_status": "internal_dry_run",
                }
                for _ in range(3)
            ]
        }
        # 07:15 Europe/Berlin = 05:15Z in summer (CEST)
        candidate = self.overflight(hour=7)
        decision = self.engine.prepare_slot_email(
            cfg,
            store,
            candidate,
            rng=random.Random(0),
            now_day=today,
        )
        self.assertEqual(decision.action, "skip")
        self.assertEqual(decision.reason, "slot_quota")

    def test_prepare_selects_slot_template_and_build_uses_placeholders(self) -> None:
        cfg = self.config()
        today = date.today()
        ov = self.overflight(hour=7)
        decision = self.engine.prepare_slot_email(
            cfg,
            {"completed": []},
            ov,
            rng=random.Random(1),
            now_day=today,
        )
        self.assertEqual(decision.action, "send")
        self.assertEqual(decision.slot_id, "morning")
        self.assertTrue(decision.subject)
        self.assertTrue(decision.body)
        self.engine.apply_email_pick(ov, decision)
        message = self.engine.build_email_message(cfg, ov, ["Very close and low"])
        self.assertNotIn("TEST1", message["subject"])
        self.assertNotIn("{callsign}", message["subject"])
        self.assertIn("TEST1", message["body"])
        self.assertIn(today.strftime("%d.%m.%Y"), message["body"])
        self.assertRegex(message["body"], r"gegen \d{1,2}:\d{2}")
        self.assertIn("ft", message["body"])
        self.assertNotIn("{callsign}", message["body"])
        self.assertNotIn("{date}", message["body"])
        self.assertNotIn("{time}", message["body"])
        self.assertNotIn("{altitude_ft}", message["body"])
        self.assertNotIn("Rufzeichen:", message["body"])
        self.assertEqual(message["slot_id"], "morning")

    def test_process_emails_defers_when_not_home(self) -> None:
        cfg = self.config(
            presence={
                "mode": "home_only",
                "entity": "device_tracker.phone",
                "home_states": ["home"],
            }
        )
        store = {"completed": [self.overflight(hour=7)]}
        processed = self.engine.process_emails(
            cfg,
            store,
            Path("/tmp/overflight-slot-emails.log"),
            deliver=lambda _ov, _rules: True,
            state_getter=lambda _entity: "not_home",
            rng=random.Random(0),
        )
        self.assertEqual(processed, 0)
        self.assertFalse(store["completed"][0]["email_sent"])

    def test_process_emails_marks_quota_skip(self) -> None:
        cfg = self.config()
        today = date.today()
        morning = datetime(today.year, today.month, today.day, 5, 0, tzinfo=LOCAL_TZ)
        morning_iso = morning.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        store = {
            "completed": [
                {
                    "icao24": "old",
                    "callsign": "OLD",
                    "closest_at": morning_iso,
                    "overflight_end": morning_iso,
                    "email_sent": True,
                    "email_slot_id": "morning",
                }
                for _ in range(3)
            ]
            + [self.overflight(hour=7)]
        }
        processed = self.engine.process_emails(
            cfg,
            store,
            Path("/tmp/overflight-slot-emails.log"),
            deliver=lambda _ov, _rules: True,
            rng=random.Random(0),
        )
        self.assertEqual(processed, 1)
        self.assertEqual(store["completed"][-1]["email_status"], "slot_quota")
        self.assertTrue(store["completed"][-1]["email_sent"])

    def test_process_emails_deliver_false_leaves_pending_and_clears_pick(self) -> None:
        """Transient deliver failure must retry: pending stays, sticky pick cleared."""
        cfg = self.config()
        flight = self.overflight(hour=7)
        flight["email_pick"] = {
            "slot_id": "morning",
            "subject": "x",
            "body": "y",
            "disposition": "always",
        }
        flight["email_altitude_tier"] = "always"
        flight["email_disposition"] = "always"
        store = {"completed": [flight]}
        processed = self.engine.process_emails(
            cfg,
            store,
            Path("/tmp/overflight-slot-emails.log"),
            deliver=lambda _ov, _rules: False,
            rng=random.Random(0),
        )
        self.assertEqual(processed, 0)
        self.assertFalse(store["completed"][0].get("email_sent"))
        self.assertNotIn("email_pick", store["completed"][0])
        self.assertNotIn("email_altitude_tier", store["completed"][0])
        self.assertNotIn("email_disposition", store["completed"][0])

    def test_process_emails_deliver_true_marks_via_callback(self) -> None:
        cfg = self.config()
        store = {"completed": [self.overflight(hour=7)]}

        def deliver(ov: dict[str, Any], _rules: list[str]) -> bool:
            self.engine.mark_email_processed(ov, status="submitted", sent=True)
            return True

        processed = self.engine.process_emails(
            cfg,
            store,
            Path("/tmp/overflight-slot-emails.log"),
            deliver=deliver,
            rng=random.Random(0),
        )
        self.assertEqual(processed, 1)
        self.assertTrue(store["completed"][0]["email_sent"])
        self.assertEqual(store["completed"][0]["email_status"], "submitted")

    def test_pick_slot_template_skips_last_template_id(self) -> None:
        cfg = self.config()
        slot_id = "day"
        templates = self.engine._slot_templates(cfg, slot_id)
        self.assertGreaterEqual(len(templates), 2)
        first_id = str(templates[0].get("id") or "")
        self.assertTrue(first_id)
        for seed in range(40):
            picked = self.engine.pick_slot_template(
                cfg,
                slot_id,
                rng=random.Random(seed),
                exclude_template_ids=[first_id],
            )
            self.assertIsNotNone(picked)
            self.assertNotEqual(str(picked.get("id") or ""), first_id)

    def test_prepare_avoids_consecutive_same_body_stem(self) -> None:
        """Shared opening paragraphs across tones must not repeat back-to-back."""
        cfg = self.config()
        today = date.today()
        store: dict[str, Any] = {"completed": []}
        previous = self.engine.prepare_slot_email(
            cfg,
            store,
            self.overflight(hour=10),
            rng=random.Random(7),
            now_day=today,
        )
        self.assertEqual(previous.action, "send")
        previous_stem = self.engine._template_body_stem(str(previous.body or ""))
        self.assertTrue(previous_stem)
        for seed in range(30):
            current = self.engine.prepare_slot_email(
                cfg,
                store,
                self.overflight(hour=10, minute=20 + (seed % 30)),
                rng=random.Random(seed),
                now_day=today,
            )
            self.assertEqual(current.action, "send")
            self.assertNotEqual(current.template_id, previous.template_id)
            current_stem = self.engine._template_body_stem(str(current.body or ""))
            self.assertNotEqual(current_stem, previous_stem)
            previous = current
            previous_stem = current_stem


if __name__ == "__main__":
    unittest.main()
