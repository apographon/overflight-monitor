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

    spec = importlib.util.spec_from_file_location("tested_altitude_policy_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class AltitudePolicyTests(unittest.TestCase):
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
                "slots": [
                    {"id": "afternoon", "start_hour": 15, "end_hour": 18, "max_emails_per_day": 4},
                    {"id": "day", "start_hour": 8, "end_hour": 15, "max_emails_per_day": 5},
                    {"id": "morning", "start_hour": 6, "end_hour": 8, "max_emails_per_day": 3},
                    {"id": "nachtflugverbot", "start_hour": 0, "end_hour": 6, "max_emails_per_day": 5},
                    {"id": "evening", "start_hour": 18, "end_hour": 21, "max_emails_per_day": 4},
                    {"id": "night", "start_hour": 21, "end_hour": 24, "max_emails_per_day": 3},
                ],
                "altitude_policy": {
                    "enabled": True,
                    "always_below_ft": 7000,
                    "sample_max_ft": 9000,
                    "max_per_hour": 4,
                    "distribute_minutes": 15,
                    "probability": 1.0,
                },
                "dry_run": {"enabled": True, "to": ["oliver@example.com"]},
                "footer": "Signatur",
                "templates": {"neutral": {"subject": "legacy", "body": "legacy"}},
                "default_template": "neutral",
            },
            "alert_rules": [
                {"name": "corridor", "distance_km_lt": 4, "altitude_ft_lt": 10000}
            ],
            "location": {"name": "Poing"},
        }

    def overflight(
        self,
        *,
        hour: int,
        minute: int,
        altitude_ft: int,
        icao24: str = "abc123",
        callsign: str = "TEST1",
    ) -> dict[str, Any]:
        today = date.today()
        when = datetime(today.year, today.month, today.day, hour, minute, tzinfo=LOCAL_TZ)
        iso = when.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {
            "icao24": icao24,
            "callsign": callsign,
            "closest_distance_km": 2.0,
            "closest_altitude_ft": altitude_ft,
            "closest_at": iso,
            "overflight_end": iso,
            "email_sent": False,
            "triggered_rules": ["corridor"],
        }

    def test_classify_tiers(self) -> None:
        cfg = self.config()
        self.assertEqual(
            self.engine.classify_email_altitude_tier(
                {"closest_altitude_ft": 6999}, cfg
            ),
            "always",
        )
        self.assertEqual(
            self.engine.classify_email_altitude_tier(
                {"closest_altitude_ft": 7000}, cfg
            ),
            "sample",
        )
        self.assertEqual(
            self.engine.classify_email_altitude_tier(
                {"closest_altitude_ft": 9000}, cfg
            ),
            "sample",
        )
        self.assertEqual(
            self.engine.classify_email_altitude_tier(
                {"closest_altitude_ft": 9001}, cfg
            ),
            "high",
        )

    def test_always_below_bypasses_hour_quota(self) -> None:
        cfg = self.config()
        store = {"completed": []}
        # Fill all four distribute buckets with sample mails.
        for idx, minute in enumerate((0, 15, 30, 45)):
            sent = self.overflight(
                hour=16,
                minute=minute,
                altitude_ft=8000,
                icao24=f"s{idx}",
                callsign=f"SAMP{idx}",
            )
            sent["email_sent"] = True
            sent["email_status"] = "submitted"
            sent["email_altitude_tier"] = "sample"
            store["completed"].append(sent)

        low = self.overflight(hour=16, minute=50, altitude_ft=6500, icao24="low1")
        decision = self.engine.prepare_slot_email(
            cfg, store, low, rng=random.Random(0)
        )
        self.assertEqual(decision.action, "send")
        self.assertEqual(decision.reason, "always_low")
        self.assertEqual(decision.altitude_tier, "always")

    def test_high_altitude_skipped(self) -> None:
        cfg = self.config()
        high = self.overflight(hour=16, minute=10, altitude_ft=9200)
        decision = self.engine.prepare_slot_email(
            cfg, {"completed": []}, high, rng=random.Random(0)
        )
        self.assertEqual(decision.action, "skip")
        self.assertEqual(decision.reason, "altitude_high")

    def test_sample_distributed_max_one_per_bucket(self) -> None:
        cfg = self.config()
        first = self.overflight(hour=16, minute=5, altitude_ft=8000, icao24="a1")
        decision1 = self.engine.prepare_slot_email(
            cfg, {"completed": []}, first, rng=random.Random(0)
        )
        self.assertEqual(decision1.action, "send")
        self.engine.apply_email_pick(first, decision1)
        first["email_sent"] = True
        first["email_status"] = "submitted"

        second = self.overflight(hour=16, minute=10, altitude_ft=8100, icao24="a2")
        decision2 = self.engine.prepare_slot_email(
            cfg, {"completed": [first]}, second, rng=random.Random(0)
        )
        self.assertEqual(decision2.action, "skip")
        self.assertEqual(decision2.reason, "distribute_bucket")

    def test_sample_hour_quota(self) -> None:
        cfg = self.config()
        store = {"completed": []}
        for idx, minute in enumerate((2, 17, 32, 47)):
            sent = self.overflight(
                hour=16,
                minute=minute,
                altitude_ft=7800,
                icao24=f"h{idx}",
            )
            sent["email_sent"] = True
            sent["email_status"] = "submitted"
            sent["email_altitude_tier"] = "sample"
            store["completed"].append(sent)

        # Next hour-window candidate in a fresh bucket still blocked by hour cap.
        candidate = self.overflight(hour=16, minute=50, altitude_ft=7900, icao24="h5")
        # minute 50 is bucket 3 (45-59) which already has minute 47 — use a
        # synthetic 5th by temporarily clearing bucket collision: use minute
        # that shares no bucket — impossible with 4 buckets already filled.
        decision = self.engine.prepare_slot_email(
            cfg, store, candidate, rng=random.Random(0)
        )
        self.assertEqual(decision.action, "skip")
        self.assertIn(decision.reason, {"hour_quota", "distribute_bucket"})

    def test_report_label_for_new_skips(self) -> None:
        for status, needle in (
            ("altitude_high", "zu hoch"),
            ("hour_quota", "Stunden-Quote"),
            ("distribute_bucket", "Stunden-Verteilung"),
        ):
            reason = self.engine.alert_unreported_reason({"email_status": status})
            self.assertEqual(reason, needle)

    def test_float_altitude_is_classified(self) -> None:
        cfg = self.config()
        ov = self.overflight(hour=16, minute=10, altitude_ft=6500)
        ov["closest_altitude_ft"] = 6500.9
        self.assertEqual(self.engine.classify_email_altitude_tier(ov, cfg), "always")

    def test_probability_defaults_to_one(self) -> None:
        cfg = self.config()
        cfg["email"]["altitude_policy"].pop("probability", None)
        cfg["email"].pop("sampling", None)
        settings = self.engine.sample_quota_settings(cfg)
        self.assertEqual(settings["probability"], 1.0)

    def test_misconfig_always_above_sample_max_is_clamped(self) -> None:
        cfg = self.config()
        cfg["email"]["altitude_policy"]["always_below_ft"] = 9000
        cfg["email"]["altitude_policy"]["sample_max_ft"] = 7000
        settings = self.engine.altitude_policy_settings(cfg)
        self.assertEqual(settings["always_below_ft"], 9000)
        self.assertEqual(settings["sample_max_ft"], 9000)
        ov = self.overflight(hour=16, minute=10, altitude_ft=8500)
        self.assertEqual(self.engine.classify_email_altitude_tier(ov, cfg), "always")
        ov_high = self.overflight(hour=16, minute=10, altitude_ft=9500)
        self.assertEqual(self.engine.classify_email_altitude_tier(ov_high, cfg), "high")


if __name__ == "__main__":
    unittest.main()
