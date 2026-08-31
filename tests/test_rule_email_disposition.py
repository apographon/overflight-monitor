from __future__ import annotations

import importlib.util
import random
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
    spec = importlib.util.spec_from_file_location("tested_rule_disposition_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class RuleEmailDispositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def config(self) -> dict[str, Any]:
        return {
            "email": {
                "enabled": True,
                "delay_after_overflight_minutes": 0,
                "texts_file": str(TEXTS_PATH),
                "presence": {"mode": "always"},
                "random_tone": True,
                "sampling": {
                    "probability": 1.0,
                    "max_per_hour": 4,
                    "distribute_minutes": 15,
                    "random_tone": True,
                },
                "altitude_policy": {"enabled": False},
                "slots": [
                    {"id": "afternoon", "start_hour": 15, "end_hour": 18},
                    {"id": "day", "start_hour": 8, "end_hour": 15},
                    {"id": "morning", "start_hour": 6, "end_hour": 8},
                    {"id": "nachtflugverbot", "start_hour": 0, "end_hour": 6},
                    {"id": "evening", "start_hour": 18, "end_hour": 21},
                    {"id": "night", "start_hour": 21, "end_hour": 24},
                ],
                "templates": {
                    "neutral": {"subject": "n {callsign}", "body": "n"},
                    "disturbed": {"subject": "d {callsign}", "body": "d"},
                    "humorous": {"subject": "h {callsign}", "body": "h"},
                },
                "default_template": "neutral",
                "footer": "Sig",
            },
            "alert_rules": [
                {
                    "name": "loud near",
                    "muc_related": True,
                    "distance_km_lt": 4,
                    "altitude_ft_lt": 7000,
                    "email_action": "always",
                },
                {
                    "name": "corridor",
                    "muc_related": True,
                    "distance_km_lt": 4,
                    "altitude_ft_lt": 10000,
                    "email_action": "sample",
                },
                {
                    "name": "very close high",
                    "distance_km_lt": 4,
                    "altitude_ft_gt": 7000,
                    "altitude_ft_lt": 10000,
                    "email_action": "sample",
                },
                {
                    "name": "large high",
                    "distance_km_lt": 6,
                    "altitude_ft_gt": 8000,
                    "aircraft_type_in": ["A388"],
                    "email_action": "never",
                },
            ],
            "location": {"name": "Poing"},
        }

    def overflight(
        self,
        *,
        hour: int = 16,
        minute: int = 10,
        altitude_ft: int,
        distance_km: float = 2.0,
        muc_related: bool = True,
        aircraft_type: str = "A320",
        icao24: str = "abc123",
    ) -> dict[str, Any]:
        today = date.today()
        when = datetime(today.year, today.month, today.day, hour, minute, tzinfo=LOCAL_TZ)
        iso = when.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {
            "icao24": icao24,
            "callsign": "TEST1",
            "closest_distance_km": distance_km,
            "closest_altitude_ft": altitude_ft,
            "closest_at": iso,
            "overflight_end": iso,
            "muc_related": muc_related,
            "aircraft_type": aircraft_type,
            "email_sent": False,
        }

    def test_core_below_6600_always_alongside_7000_sample(self) -> None:
        cfg = self.config()
        cfg["alert_rules"] = [
            {
                "name": "Civil aircraft – core below 6600 ft",
                "distance_km_lt": 4,
                "altitude_ft_lt": 6600,
                "email_action": "always",
                "email_template": "disturbed",
            },
            {
                "name": "Civil aircraft – core below 7000 ft",
                "distance_km_lt": 4,
                "altitude_ft_lt": 7000,
                "email_action": "sample",
                "email_probability": 1.0,
                "email_template": "disturbed",
            },
            {
                "name": "Civil aircraft – core corridor",
                "distance_km_lt": 4,
                "altitude_ft_lt": 10000,
                "email_action": "sample",
                "email_probability": 0.8,
                "email_template": "neutral",
            },
        ]
        ov = self.overflight(altitude_ft=6200)
        rules = self.engine.evaluate_rules(cfg, ov)
        self.assertIn("Civil aircraft – core below 6600 ft", rules)
        self.assertIn("Civil aircraft – core below 7000 ft", rules)
        self.assertEqual(self.engine.resolve_email_disposition(cfg, rules), "always")
        # Slot quota full — always rule must still send.
        store = {
            "completed": [
                {
                    "email_sent": True,
                    "email_status": "submitted",
                    "email_disposition": "sample",
                    "email_slot_id": "day",
                    "email_sent_at": ov["overflight_end"],
                    "overflight_end": ov["overflight_end"],
                }
            ]
            * 20
        }
        decision = self.engine.prepare_slot_email(
            cfg, store, ov, rng=random.Random(0), rules=rules
        )
        self.assertEqual(decision.action, "send")
        self.assertEqual(decision.reason, "always_rule")

    def test_disposition_priority_always_over_sample(self) -> None:
        cfg = self.config()
        rules = ["loud near", "corridor"]
        self.assertEqual(self.engine.resolve_email_disposition(cfg, rules), "always")

    def test_disposition_never_beats_sample(self) -> None:
        cfg = self.config()
        rules = ["corridor", "large high"]
        self.assertEqual(self.engine.resolve_email_disposition(cfg, rules), "never")

    def test_loud_near_always_sends(self) -> None:
        cfg = self.config()
        ov = self.overflight(altitude_ft=6500)
        rules = self.engine.evaluate_rules(cfg, ov)
        self.assertIn("loud near", rules)
        decision = self.engine.prepare_slot_email(
            cfg, {"completed": []}, ov, rng=random.Random(0), rules=rules
        )
        self.assertEqual(decision.action, "send")
        self.assertEqual(decision.reason, "always_rule")

    def test_large_never_skips_even_with_corridor(self) -> None:
        cfg = self.config()
        ov = self.overflight(altitude_ft=8500, aircraft_type="A388")
        rules = self.engine.evaluate_rules(cfg, ov)
        self.assertIn("large high", rules)
        self.assertIn("corridor", rules)
        decision = self.engine.prepare_slot_email(
            cfg, {"completed": []}, ov, rng=random.Random(0), rules=rules
        )
        self.assertEqual(decision.action, "skip")
        self.assertEqual(decision.reason, "rule_never")

    def test_button_bypasses_never(self) -> None:
        cfg = self.config()
        ov = self.overflight(altitude_ft=8500, aircraft_type="A388")
        rules = self.engine.evaluate_rules(cfg, ov)
        decision = self.engine.prepare_slot_email(
            cfg,
            {"completed": []},
            ov,
            rng=random.Random(0),
            rules=rules,
            enforce_disposition=False,
        )
        self.assertEqual(decision.action, "send")

    def test_button_bypasses_legacy_altitude_high(self) -> None:
        cfg = self.config()
        cfg["alert_rules"] = [
            {
                "name": "corridor",
                "distance_km_lt": 4,
                "altitude_ft_lt": 20000,
            }
        ]
        cfg["email"]["altitude_policy"] = {
            "enabled": True,
            "always_below_ft": 7000,
            "sample_max_ft": 9000,
            "max_per_hour": 4,
            "distribute_minutes": 15,
            "probability": 1.0,
        }
        ov = self.overflight(altitude_ft=12000)
        auto = self.engine.prepare_slot_email(
            cfg, {"completed": []}, ov, rng=random.Random(0)
        )
        self.assertEqual(auto.action, "skip")
        self.assertEqual(auto.reason, "altitude_high")
        button = self.engine.prepare_slot_email(
            cfg,
            {"completed": []},
            ov,
            rng=random.Random(0),
            enforce_disposition=False,
        )
        self.assertEqual(button.action, "send")

    def test_legacy_submitted_without_tier_ignored_by_hour_quota(self) -> None:
        cfg = self.config()
        store: dict[str, Any] = {"completed": []}
        for idx, minute in enumerate((2, 17, 32, 47)):
            legacy = self.overflight(altitude_ft=8000, minute=minute, icao24=f"leg{idx}")
            legacy["email_sent"] = True
            legacy["email_status"] = "submitted"
            # no email_disposition / email_altitude_tier
            store["completed"].append(legacy)
        self.assertEqual(
            self.engine.emails_sent_sample_in_local_hour(
                store,
                cfg,
                self.engine.overflight_email_when(store["completed"][0]),
            ),
            0,
        )
        ov = self.overflight(altitude_ft=8200, minute=50, icao24="new")
        ov["muc_related"] = False
        rules = self.engine.evaluate_rules(cfg, ov)
        decision = self.engine.prepare_slot_email(
            cfg, store, ov, rng=random.Random(0), rules=rules
        )
        self.assertEqual(decision.action, "send")
        self.assertEqual(decision.altitude_tier, "sample")

    def test_sample_hour_quota(self) -> None:
        cfg = self.config()
        store: dict[str, Any] = {"completed": []}
        for idx, minute in enumerate((2, 17, 32, 47)):
            sent = self.overflight(altitude_ft=8000, minute=minute, icao24=f"s{idx}")
            sent["email_sent"] = True
            sent["email_status"] = "submitted"
            sent["email_disposition"] = "sample"
            store["completed"].append(sent)
        ov = self.overflight(altitude_ft=8200, minute=50, icao24="new")
        # non-muc so only very close high / not loud
        ov["muc_related"] = False
        rules = self.engine.evaluate_rules(cfg, ov)
        decision = self.engine.prepare_slot_email(
            cfg, store, ov, rng=random.Random(0), rules=rules
        )
        self.assertEqual(decision.action, "skip")
        self.assertIn(decision.reason, {"hour_quota", "distribute_bucket"})

    def test_random_tone_varies(self) -> None:
        cfg = self.config()
        seen = {
            self.engine._email_variant(cfg, ["corridor"], rng=random.Random(seed))
            for seed in range(40)
        }
        self.assertGreaterEqual(len(seen), 2)

    def test_empty_slots_still_enforces_rule_never(self) -> None:
        """slots_disabled must not bypass email_action=never."""
        cfg = self.config()
        cfg["email"]["slots"] = []
        ov = self.overflight(altitude_ft=8500, aircraft_type="A388")
        rules = self.engine.evaluate_rules(cfg, ov)
        self.assertIn("large high", rules)
        decision = self.engine.prepare_slot_email(
            cfg, {"completed": []}, ov, rng=random.Random(0), rules=rules
        )
        self.assertEqual(decision.action, "skip")
        self.assertEqual(decision.reason, "rule_never")

    def test_empty_slots_always_may_send_without_template(self) -> None:
        cfg = self.config()
        cfg["email"]["slots"] = []
        ov = self.overflight(altitude_ft=6500)
        rules = self.engine.evaluate_rules(cfg, ov)
        decision = self.engine.prepare_slot_email(
            cfg, {"completed": []}, ov, rng=random.Random(0), rules=rules
        )
        self.assertEqual(decision.action, "send")
        self.assertEqual(decision.reason, "slots_disabled")


if __name__ == "__main__":
    unittest.main()
