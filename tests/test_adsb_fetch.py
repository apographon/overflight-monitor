from __future__ import annotations

import importlib.util
import sys
import types
import unittest
import urllib.error
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)
    spec = importlib.util.spec_from_file_location("tested_adsb_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class AdsbFetchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()
        cls.config = {
            "location": {"latitude": 48.0, "longitude": 11.0},
            "detection": {"radius_km": 12},
        }

    def test_successful_empty_response_is_not_an_error(self) -> None:
        with mock.patch.object(
            self.engine,
            "http_get_json",
            return_value={"ac": []},
        ) as request:
            result = self.engine.fetch_adsb_aircraft(self.config)
        self.assertTrue(result.ok)
        self.assertEqual(result.aircraft, [])
        self.assertIsNone(result.error_code)
        self.assertTrue(request.call_args.args[0].endswith("/dist/7"))

    def test_query_radius_converts_kilometres_to_covering_nautical_miles(self) -> None:
        cases = (
            (1, 1),
            (1.852, 1),
            (1.853, 2),
            (12, 7),
            (463, 250),
        )
        for radius_km, expected_nm in cases:
            with self.subTest(radius_km=radius_km):
                config = {
                    "detection": {"radius_km": radius_km},
                }
                self.assertEqual(
                    self.engine.adsb_query_radius_nm(config),
                    expected_nm,
                )

    def test_invalid_or_unsupported_radius_fails_before_http(self) -> None:
        for radius in (0, -1, True, "12", float("nan"), 464):
            with self.subTest(radius=radius):
                config = {
                    "location": {"latitude": 48.0, "longitude": 11.0},
                    "detection": {"radius_km": radius},
                }
                with mock.patch.object(self.engine, "http_get_json") as request:
                    result = self.engine.fetch_adsb_aircraft(config)
                request.assert_not_called()
                self.assertFalse(result.ok)
                self.assertEqual(result.error_code, "invalid_config")

    def test_network_error_is_distinct_from_empty_response(self) -> None:
        error = urllib.error.URLError("offline")
        with mock.patch.object(self.engine, "http_get_json", side_effect=error):
            result = self.engine.fetch_adsb_aircraft(self.config)
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "network_error")
        self.assertEqual(result.aircraft, [])

    def test_invalid_payload_is_an_error(self) -> None:
        for payload in ([], {}, {"ac": {}}, {"aircraft": "invalid"}):
            with self.subTest(payload=payload):
                with mock.patch.object(
                    self.engine,
                    "http_get_json",
                    return_value=payload,
                ):
                    result = self.engine.fetch_adsb_aircraft(self.config)
                self.assertFalse(result.ok)
                self.assertEqual(result.error_code, "invalid_payload")

    def test_failed_poll_preserves_detection_state(self) -> None:
        store = {
            "active": {"abc123": {"id": "active-flight"}},
            "candidates": {"def456": {"id": "candidate-flight"}},
            "completed": [],
            "pending_verification": [],
        }
        before_active = dict(store["active"])
        before_candidates = dict(store["candidates"])
        previous = {"abc123", "def456"}
        result = self.engine.AdsbFetchResult(
            "error",
            [],
            "network_error",
        )

        with (
            mock.patch.object(self.engine, "fetch_adsb_aircraft", return_value=result),
            mock.patch.object(self.engine, "process_detection") as detection,
            mock.patch.object(self.engine, "process_enrichment"),
            mock.patch.object(self.engine, "process_emails"),
            mock.patch.object(self.engine, "print_status"),
        ):
            returned = self.engine.run_once(
                {},
                store,
                mock.sentinel.opensky,
                Path("emails.log"),
                mock.sentinel.error_log,
                previous,
            )

        detection.assert_not_called()
        self.assertIs(returned[0], previous)
        self.assertFalse(returned[1].ok)
        self.assertEqual(store["active"], before_active)
        self.assertEqual(store["candidates"], before_candidates)
        self.assertEqual(store["completed"], [])

    def test_successful_empty_poll_reaches_detection(self) -> None:
        fetch = self.engine.AdsbFetchResult("success", [])
        with (
            mock.patch.object(self.engine, "fetch_adsb_aircraft", return_value=fetch),
            mock.patch.object(
                self.engine,
                "process_detection",
                return_value=set(),
            ) as detection,
            mock.patch.object(self.engine, "process_enrichment"),
            mock.patch.object(self.engine, "process_emails"),
            mock.patch.object(self.engine, "print_status"),
        ):
            returned = self.engine.run_once(
                {},
                {"completed": [], "pending_verification": []},
                mock.sentinel.opensky,
                Path("emails.log"),
                mock.sentinel.error_log,
                {"abc123"},
            )

        detection.assert_called_once()
        self.assertEqual(returned[0], set())
        self.assertTrue(returned[1].ok)

    def test_detection_filters_api_overfetch_to_configured_kilometres(self) -> None:
        config = {
            "location": {"latitude": 48.0, "longitude": 11.0},
            "detection": {
                "radius_km": 12,
                "dedup_window_minutes": 30,
            },
            "filters": {"ignore_light_aircraft": False},
        }
        aircraft = [
            {
                "hex": "inside",
                "lat": 48.05,
                "lon": 11.0,
                "alt_baro": 5000,
            },
            {
                "hex": "outside",
                "lat": 48.2,
                "lon": 11.0,
                "alt_baro": 5000,
            },
        ]
        store = {
            "active": {},
            "candidates": {},
            "completed": [],
            "pending_verification": [],
        }

        current = self.engine.process_detection(
            config,
            store,
            aircraft,
            None,
            mock.sentinel.opensky,
        )

        self.assertEqual(current, {"inside"})


class AdsbMissToleranceTests(unittest.TestCase):
    """Regression for detection.exit_miss_polls (adsb-miss-toleranz-handover)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def setUp(self) -> None:
        self.config = {
            "location": {"latitude": 48.0, "longitude": 11.0},
            "detection": {
                "radius_km": 12,
                "dedup_window_minutes": 30,
                "exit_miss_polls": 3,
            },
            "filters": {"ignore_light_aircraft": False, "only_muc_related": False},
        }
        self.last_seen = "2026-08-10T10:00:00Z"
        self.aircraft_raw = {
            "hex": "abc123",
            "lat": 48.05,
            "lon": 11.0,
            "alt_baro": 5000,
            "gs": 250,
            "flight": "TEST1",
        }

    def _active_record(self, *, icao: str = "abc123", **extra: Any) -> dict[str, Any]:
        record = {
            "id": f"{icao}-flight",
            "icao24": icao,
            "callsign": "TEST1",
            "registration": None,
            "aircraft_type": "A320",
            "category": "A3",
            "status": "active",
            "overflight_start": "2026-08-10T09:55:00Z",
            "overflight_end": None,
            "closest_distance_km": 5.0,
            "closest_altitude_ft": 5000,
            "closest_speed_kts": 250,
            "closest_latitude": 48.05,
            "closest_longitude": 11.0,
            "closest_at": self.last_seen,
            "last_latitude": 48.05,
            "last_longitude": 11.0,
            "last_altitude_ft": 5000,
            "last_distance_km": 5.0,
            "last_speed_kts": 250,
            "last_seen_at": self.last_seen,
            "missed_polls": 0,
            "email_sent": False,
            "triggered_rules": [],
            "enrichment_status": "pending",
            "enrichment_attempts": 0,
            "muc_related": None,
            "created_at": self.last_seen,
            "updated_at": self.last_seen,
        }
        record.update(extra)
        return record

    def _store(self, *, active=None, candidates=None) -> dict[str, Any]:
        return {
            "active": dict(active or {}),
            "candidates": dict(candidates or {}),
            "completed": [],
            "pending_verification": [],
        }

    def _detect(self, store: dict[str, Any], aircraft: list[dict[str, Any]]) -> set[str]:
        return self.engine.process_detection(
            self.config,
            store,
            aircraft,
            {"abc123", "cand01"},
            mock.sentinel.opensky,
        )

    def test_01_single_empty_success_keeps_active_with_one_miss(self) -> None:
        store = self._store(active={"abc123": self._active_record()})
        self._detect(store, [])
        self.assertIn("abc123", store["active"])
        self.assertEqual(store["active"]["abc123"]["missed_polls"], 1)
        self.assertEqual(store["completed"], [])
        self.assertEqual(store["active"]["abc123"]["last_seen_at"], self.last_seen)

    def test_02_two_misses_below_limit_stay_active(self) -> None:
        store = self._store(active={"abc123": self._active_record()})
        self._detect(store, [])
        self._detect(store, [])
        self.assertIn("abc123", store["active"])
        self.assertEqual(store["active"]["abc123"]["missed_polls"], 2)
        self.assertEqual(store["completed"], [])

    def test_03_third_miss_completes_once_with_last_seen_end(self) -> None:
        store = self._store(active={"abc123": self._active_record()})
        self._detect(store, [])
        self._detect(store, [])
        self._detect(store, [])
        self.assertNotIn("abc123", store["active"])
        self.assertEqual(len(store["completed"]), 1)
        finished = store["completed"][0]
        self.assertEqual(finished["overflight_end"], self.last_seen)
        self.assertEqual(finished["missed_polls"], 3)

    def test_04_further_empty_snapshots_do_not_duplicate_completion(self) -> None:
        store = self._store(active={"abc123": self._active_record()})
        for _ in range(3):
            self._detect(store, [])
        self.assertEqual(len(store["completed"]), 1)
        self._detect(store, [])
        self._detect(store, [])
        self.assertEqual(len(store["completed"]), 1)
        self.assertEqual(store["active"], {})

    def test_05_reappear_after_misses_resets_same_record(self) -> None:
        store = self._store(active={"abc123": self._active_record()})
        self._detect(store, [])
        self._detect(store, [])
        self.assertEqual(store["active"]["abc123"]["missed_polls"], 2)
        flight_id = store["active"]["abc123"]["id"]
        self._detect(store, [self.aircraft_raw])
        self.assertIn("abc123", store["active"])
        self.assertEqual(store["active"]["abc123"]["id"], flight_id)
        self.assertEqual(store["active"]["abc123"]["missed_polls"], 0)
        self.assertEqual(store["completed"], [])
        self.assertNotEqual(store["active"]["abc123"]["last_seen_at"], self.last_seen)

    def test_06_candidate_brief_miss_then_reappear_keeps_candidate(self) -> None:
        cand = self._active_record(icao="cand01", id="cand01-flight", status="active")
        store = self._store(candidates={"cand01": cand})
        self._detect(store, [])
        self.assertIn("cand01", store["candidates"])
        self.assertEqual(store["candidates"]["cand01"]["missed_polls"], 1)
        self.assertEqual(store["completed"], [])
        raw = dict(self.aircraft_raw)
        raw["hex"] = "cand01"
        self._detect(store, [raw])
        self.assertIn("cand01", store["candidates"])
        self.assertEqual(store["candidates"]["cand01"]["missed_polls"], 0)
        self.assertEqual(store["candidates"]["cand01"]["id"], "cand01-flight")
        self.assertEqual(store["completed"], [])

    def test_07_candidate_reaches_limit_finalizes_once(self) -> None:
        cand = self._active_record(icao="cand01", id="cand01-flight")
        store = self._store(candidates={"cand01": cand})
        for _ in range(3):
            self._detect(store, [])
        self.assertNotIn("cand01", store["candidates"])
        self.assertEqual(len(store["completed"]), 1)
        self.assertEqual(store["completed"][0]["overflight_end"], self.last_seen)
        self._detect(store, [])
        self.assertEqual(len(store["completed"]), 1)

    def test_08_provider_error_does_not_change_miss_counters(self) -> None:
        active = self._active_record(missed_polls=1)
        store = self._store(active={"abc123": active})
        before_misses = active["missed_polls"]
        before_seen = active["last_seen_at"]
        result = self.engine.AdsbFetchResult("error", [], "network_error")
        with (
            mock.patch.object(self.engine, "fetch_adsb_aircraft", return_value=result),
            mock.patch.object(self.engine, "process_detection") as detection,
            mock.patch.object(self.engine, "process_enrichment"),
            mock.patch.object(self.engine, "process_emails"),
            mock.patch.object(self.engine, "print_status"),
        ):
            self.engine.run_once(
                self.config,
                store,
                mock.sentinel.opensky,
                Path("emails.log"),
                mock.sentinel.error_log,
                {"abc123"},
            )
        detection.assert_not_called()
        self.assertEqual(store["active"]["abc123"]["missed_polls"], before_misses)
        self.assertEqual(store["active"]["abc123"]["last_seen_at"], before_seen)
        self.assertEqual(store["completed"], [])

    def test_09_empty_success_counts_miss_failed_fetch_does_not(self) -> None:
        store = self._store(active={"abc123": self._active_record()})
        # Successful empty snapshot → miss.
        empty_ok = self.engine.AdsbFetchResult("success", [])
        with (
            mock.patch.object(self.engine, "fetch_adsb_aircraft", return_value=empty_ok),
            mock.patch.object(self.engine, "process_enrichment"),
            mock.patch.object(self.engine, "process_emails"),
            mock.patch.object(self.engine, "print_status"),
        ):
            self.engine.run_once(
                self.config,
                store,
                mock.sentinel.opensky,
                Path("emails.log"),
                mock.sentinel.error_log,
                {"abc123"},
            )
        self.assertEqual(store["active"]["abc123"]["missed_polls"], 1)
        # Provider failure → counters unchanged.
        failed = self.engine.AdsbFetchResult("error", [], "http_error")
        with (
            mock.patch.object(self.engine, "fetch_adsb_aircraft", return_value=failed),
            mock.patch.object(self.engine, "process_enrichment"),
            mock.patch.object(self.engine, "process_emails"),
            mock.patch.object(self.engine, "print_status"),
        ):
            self.engine.run_once(
                self.config,
                store,
                mock.sentinel.opensky,
                Path("emails.log"),
                mock.sentinel.error_log,
                {"abc123"},
            )
        self.assertEqual(store["active"]["abc123"]["missed_polls"], 1)
        self.assertEqual(store["active"]["abc123"]["last_seen_at"], self.last_seen)

    def test_10_exit_miss_polls_one_is_immediate_and_invalid_falls_back(self) -> None:
        self.config["detection"]["exit_miss_polls"] = 1
        store = self._store(active={"abc123": self._active_record()})
        self._detect(store, [])
        self.assertNotIn("abc123", store["active"])
        self.assertEqual(len(store["completed"]), 1)
        self.assertEqual(store["completed"][0]["overflight_end"], self.last_seen)

        for invalid in (0, -2, True, 1.5, "3", None):
            with self.subTest(invalid=invalid):
                cfg = {
                    "detection": {"exit_miss_polls": invalid},
                }
                self.assertEqual(self.engine.exit_miss_polls(cfg), 3)
        # Missing key → default 3
        self.assertEqual(self.engine.exit_miss_polls({}), 3)
        # Legacy record without fields: first miss starts at 1, no crash
        legacy = self._active_record()
        legacy.pop("missed_polls", None)
        legacy.pop("last_seen_at", None)
        store2 = self._store(active={"abc123": legacy})
        self.config["detection"]["exit_miss_polls"] = 3
        self._detect(store2, [])
        self.assertEqual(store2["active"]["abc123"]["missed_polls"], 1)

    def test_11a_legacy_active_seen_on_init_poll_gets_last_seen(self) -> None:
        """A: Bootstrap updates legacy active without registering new flights."""
        legacy = self._active_record()
        legacy.pop("last_seen_at", None)
        legacy.pop("missed_polls", None)
        flight_id = legacy["id"]
        store = self._store(active={"abc123": legacy})
        baseline = self.engine.process_detection(
            self.config,
            store,
            [self.aircraft_raw],
            None,
            mock.sentinel.opensky,
        )
        self.assertEqual(baseline, {"abc123"})
        record = store["active"]["abc123"]
        self.assertEqual(record["id"], flight_id)
        self.assertTrue(record.get("last_seen_at"))
        self.assertEqual(record.get("missed_polls"), 0)
        self.assertEqual(store["completed"], [])
        self.assertEqual(store["candidates"], {})

    def test_11b_legacy_candidate_seen_on_init_poll_stays_same_record(self) -> None:
        """B: Bootstrap updates legacy candidate without duplication."""
        legacy = self._active_record(icao="cand01", id="cand01-flight")
        legacy.pop("last_seen_at", None)
        legacy.pop("missed_polls", None)
        store = self._store(candidates={"cand01": legacy})
        raw = dict(self.aircraft_raw)
        raw["hex"] = "cand01"
        baseline = self.engine.process_detection(
            self.config,
            store,
            [raw],
            None,
            mock.sentinel.opensky,
        )
        self.assertEqual(baseline, {"cand01"})
        self.assertEqual(list(store["candidates"].keys()), ["cand01"])
        record = store["candidates"]["cand01"]
        self.assertEqual(record["id"], "cand01-flight")
        self.assertTrue(record.get("last_seen_at"))
        self.assertEqual(record.get("missed_polls"), 0)
        self.assertEqual(store["active"], {})
        self.assertEqual(store["completed"], [])

    def test_11c_active_missing_on_init_poll_is_not_a_miss(self) -> None:
        """C: Missing on init baseline must not count misses or finalize."""
        legacy = self._active_record(missed_polls=2)
        legacy.pop("last_seen_at", None)
        store = self._store(active={"abc123": legacy})
        before = dict(store["active"]["abc123"])
        baseline = self.engine.process_detection(
            self.config,
            store,
            [],
            None,
            mock.sentinel.opensky,
        )
        self.assertEqual(baseline, set())
        self.assertIn("abc123", store["active"])
        self.assertEqual(store["active"]["abc123"].get("missed_polls"), before.get("missed_polls"))
        self.assertNotIn("last_seen_at", store["active"]["abc123"])
        self.assertEqual(store["completed"], [])

    def test_11d_unknown_aircraft_on_init_only_enters_baseline(self) -> None:
        """D: Unknown ICAOs on init form baseline only — no active/candidate."""
        store = self._store()
        baseline = self.engine.process_detection(
            self.config,
            store,
            [self.aircraft_raw],
            None,
            mock.sentinel.opensky,
        )
        self.assertEqual(baseline, {"abc123"})
        self.assertEqual(store["active"], {})
        self.assertEqual(store["candidates"], {})
        self.assertEqual(store["completed"], [])

    def test_11e_init_sighting_then_miss_limit_ends_at_init_last_seen(self) -> None:
        """E: overflight_end uses init sighting, not the final miss poll clock."""
        legacy = self._active_record()
        legacy.pop("last_seen_at", None)
        legacy.pop("missed_polls", None)
        store = self._store(active={"abc123": legacy})
        self.engine.process_detection(
            self.config,
            store,
            [self.aircraft_raw],
            None,
            mock.sentinel.opensky,
        )
        init_seen = store["active"]["abc123"]["last_seen_at"]
        self.assertTrue(init_seen)
        # Subsequent polls use a non-None previous set (post-init).
        for _ in range(3):
            self._detect(store, [])
        self.assertNotIn("abc123", store["active"])
        self.assertEqual(len(store["completed"]), 1)
        self.assertEqual(store["completed"][0]["overflight_end"], init_seen)


if __name__ == "__main__":
    unittest.main()
