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


if __name__ == "__main__":
    unittest.main()
