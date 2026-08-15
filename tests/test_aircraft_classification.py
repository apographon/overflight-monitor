from __future__ import annotations

import importlib.util
import json
import random
import sys
import types
import unittest
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"
TEXTS_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/email_texts.json.example"
LOCAL_TZ = ZoneInfo("Europe/Berlin")


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)
    spec = importlib.util.spec_from_file_location("tested_aircraft_classification", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class AircraftClassificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def config(self) -> dict[str, Any]:
        return {
            "location": {"name": "Test", "latitude": 48.0, "longitude": 11.0},
            "detection": {"radius_km": 12},
            "filters": {
                "require_known_civil_for_email": True,
                "archive_excluded_aircraft": True,
            },
            "calibration": {
                "corridor_distance_km_lt": 4,
                "corridor_altitude_ft_lt": 10000,
                "observation_distance_km_lt": 12,
                "observation_altitude_ft_lt": 5000,
            },
            "email": {
                "presence": {"mode": "always"},
                "texts_file": str(TEXTS_PATH),
                "sampling": {
                    "probability": 0.8,
                    "max_per_hour": 4,
                    "minimum_gap_minutes_min": 20,
                    "minimum_gap_minutes_max": 45,
                    "selection_seed": "test",
                },
                "slots": [
                    {
                        "id": "day",
                        "start_hour": 0,
                        "end_hour": 24,
                        "min_emails_per_day": 1,
                        "max_emails_per_day": 2,
                    }
                ],
            },
            "alert_rules": [
                {
                    "name": "Civil aircraft – core below 7000 ft",
                    "distance_km_lt": 4,
                    "altitude_ft_lt": 7000,
                    "email_action": "sample",
                    "email_probability": 1.0,
                },
                {
                    "name": "Civil aircraft – core corridor",
                    "distance_km_lt": 4,
                    "altitude_ft_lt": 10000,
                    "email_action": "sample",
                    "email_probability": 0.8,
                },
            ],
        }

    def flight(self, **values: Any) -> dict[str, Any]:
        when = datetime(2026, 8, 14, 12, 0, tzinfo=LOCAL_TZ)
        iso = when.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        result = {
            "id": "flight-1",
            "icao24": "abc123",
            "callsign": "TEST1",
            "aircraft_type": "A320",
            "category": "A3",
            "closest_distance_km": 2.0,
            "closest_altitude_ft": 6500,
            "closest_speed_kts": 250,
            "closest_at": iso,
            "overflight_start": iso,
            "overflight_end": iso,
            "email_sent": False,
        }
        result.update(values)
        return result

    def test_classification_matrix(self) -> None:
        cases = [
            ({"aircraft_type": "A320", "category": "A3"}, "allowed_airliner"),
            ({"aircraft_type": "C25B", "category": "A2"}, "allowed_business_jet"),
            ({"aircraft_type": "C182", "category": "A1"}, "excluded_light_aircraft"),
            ({"aircraft_type": "EC35", "category": "A7"}, "excluded_helicopter"),
            ({"aircraft_type": "DIMO", "category": "B1"}, "excluded_glider"),
            ({"aircraft_type": "GL5T", "category": "A2", "db_flags": 1}, "excluded_military"),
            ({"aircraft_type": "", "category": ""}, "unknown"),
        ]
        for values, expected in cases:
            with self.subTest(expected=expected):
                decision = self.engine.classify_aircraft(self.flight(**values), self.config())
                self.assertEqual(decision.code, expected)

    def test_normalize_preserves_db_flags(self) -> None:
        normalized = self.engine.normalize_aircraft(
            {
                "hex": "abc123",
                "flight": "TEST1",
                "lat": 48.0,
                "lon": 11.0,
                "alt_baro": 5000,
                "dbFlags": 1,
            },
            self.config(),
        )
        self.assertIsNotNone(normalized)
        self.assertEqual(normalized["db_flags"], 1)

    def test_non_reference_low_airliner_is_eligible(self) -> None:
        flight = self.flight(muc_related=False)
        rules = self.engine.evaluate_rules(self.config(), flight)
        self.assertIn("Civil aircraft – core below 7000 ft", rules)
        decision = self.engine.prepare_slot_email(
            self.config(), {"completed": []}, flight, rules=rules, rng=random.Random(0)
        )
        self.assertEqual(decision.action, "send")

    def test_unknown_and_excluded_are_blocked_even_for_manual_path(self) -> None:
        for flight, reason in (
            (self.flight(aircraft_type="", category=""), "aircraft_unknown"),
            (
                self.flight(aircraft_type="C182", category="A1"),
                "aircraft_excluded_light_aircraft",
            ),
        ):
            with self.subTest(reason=reason):
                decision = self.engine.prepare_slot_email(
                    self.config(),
                    {"completed": []},
                    flight,
                    rng=random.Random(0),
                    enforce_disposition=False,
                )
                self.assertEqual(decision.action, "skip")
                self.assertEqual(decision.reason, reason)

    def test_outer_low_is_observation_only(self) -> None:
        flight = self.flight(closest_distance_km=8.0, closest_altitude_ft=4500)
        self.assertEqual(
            self.engine.classify_corridor(flight, self.config()),
            "outer_low_observation",
        )
        self.assertEqual(self.engine.evaluate_rules(self.config(), flight), [])

    def test_sample_uses_slot_target_and_jittered_minimum_gap(self) -> None:
        config = self.config()
        config["email"]["slots"][0]["min_emails_per_day"] = 2
        config["email"]["slots"][0]["max_emails_per_day"] = 2
        first = self.flight()
        first.update(
            {
                "email_sent": True,
                "email_status": "submitted",
                "email_disposition": "sample",
                "email_slot_id": "day",
            }
        )
        second = self.flight(
            id="flight-2",
            closest_at="2026-08-14T10:10:00Z",
            overflight_end="2026-08-14T10:10:00Z",
        )
        decision = self.engine.prepare_slot_email(
            config,
            {"completed": [first]},
            second,
            rules=self.engine.evaluate_rules(config, second),
            rng=random.Random(0),
        )
        self.assertEqual(decision.action, "skip")
        self.assertEqual(decision.reason, "minimum_gap")

    def test_daily_slot_target_is_stable_and_bounded(self) -> None:
        config = self.config()
        slot = config["email"]["slots"][0]
        day = datetime(2026, 8, 14, tzinfo=LOCAL_TZ).date()
        first = self.engine.slot_daily_target(slot, config, day)
        second = self.engine.slot_daily_target(slot, config, day)
        self.assertEqual(first, second)
        self.assertGreaterEqual(first, 1)
        self.assertLessEqual(first, 2)

    def test_replay_is_deterministic_and_does_not_mutate_inputs(self) -> None:
        config = self.config()
        flight = self.flight()
        store = {"completed": []}
        before_flight = deepcopy(flight)
        before_store = deepcopy(store)
        first = self.engine.evaluate_overflight_decision(config, store, flight, seed="fixed")
        second = self.engine.evaluate_overflight_decision(config, store, flight, seed="fixed")
        self.assertEqual(first, second)
        self.assertEqual(first["decision"], "send")
        self.assertEqual(flight, before_flight)
        self.assertEqual(store, before_store)

    def test_sampling_defaults_are_synchronized_across_examples(self) -> None:
        configs = {
            name: json.loads((ENGINE_PATH.parent / name).read_text(encoding="utf-8"))
            for name in (
                "config.base.json",
                "config.json.example",
                "config.site.json.example",
            )
        }
        for name, config in configs.items():
            with self.subTest(name=name):
                corridor_rule = next(
                    rule
                    for rule in config["alert_rules"]
                    if rule["name"] == "Civil aircraft – core corridor"
                )
                self.assertEqual(corridor_rule["email_probability"], 0.8)

        for name in ("config.base.json", "config.json.example"):
            with self.subTest(name=name):
                sampling = configs[name]["email"]["sampling"]
                self.assertEqual(sampling["probability"], 0.8)
                self.assertEqual(sampling["max_per_hour"], 4)
                email = configs[name]["email"]
                self.assertEqual(
                    email["kill_switch_entity"],
                    "input_boolean.overflight_monitor_e_mail_aktiv",
                )
                self.assertEqual(
                    email["internal_communication_entity"],
                    "input_boolean.overflight_monitor_email_dry_run",
                )
                self.assertEqual(
                    email["external_communication_entity"],
                    "input_boolean.overflight_monitor_external_communication_helper",
                )
                slot_ranges = {
                    slot["id"]: (
                        slot["min_emails_per_day"],
                        slot["max_emails_per_day"],
                    )
                    for slot in configs[name]["email"]["slots"]
                }
                self.assertEqual(
                    slot_ranges,
                    {
                        "nachtflugverbot": (0, 2),
                        "morning": (0, 2),
                        "day": (2, 6),
                        "afternoon": (2, 4),
                        "evening": (2, 3),
                        "night": (2, 3),
                    },
                )

    def test_config_files_remain_valid_json(self) -> None:
        for name in ("config.base.json", "config.json.example", "config.site.json.example"):
            path = ENGINE_PATH.parent / name
            self.assertIsInstance(json.loads(path.read_text(encoding="utf-8")), dict)


if __name__ == "__main__":
    unittest.main()
