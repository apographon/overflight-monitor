from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"
LOCAL_TZ = ZoneInfo("Europe/Berlin")


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)
    spec = importlib.util.spec_from_file_location("tested_statistics_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _iso(local_dt: datetime) -> str:
    return local_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class CorridorBreakdownTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def setUp(self) -> None:
        self.config = {
            "location": {"latitude": 48.17, "longitude": 11.79},
            "reference_airport": {"icao": "EDDM"},
            "calibration": {
                "corridor_distance_km_lt": 8,
                "corridor_altitude_ft_lt": 10000,
                "loud_distance_km_lt": 6,
                "loud_altitude_ft_lt": 8000,
                "audible_distance_km_lt": 6,
                "audible_altitude_ft_lt": 12000,
            },
            "statistics": {"lookback_days": 14, "week_count": 4},
            "detection": {"radius_km": 12},
        }

    def _flight(
        self,
        *,
        local_dt: datetime,
        altitude_ft: int,
        distance_km: float = 3.0,
        icao: str = "abc123",
    ) -> dict[str, Any]:
        return {
            "id": f"{icao}-{local_dt.isoformat()}",
            "icao24": icao,
            "callsign": icao.upper(),
            "closest_altitude_ft": altitude_ft,
            "closest_distance_km": distance_km,
            "last_altitude_ft": altitude_ft,
            "overflight_end": _iso(local_dt),
            "closest_at": _iso(local_dt),
            "on_ground": False,
        }

    def test_breakdown_by_hour_weekday_and_week(self) -> None:
        # Freeze "today" indirectly by placing flights relative to local now.
        now = datetime.now(LOCAL_TZ)
        today = now.replace(hour=12, minute=0, second=0, microsecond=0)
        monday = today - timedelta(days=today.weekday())

        flights = [
            self._flight(local_dt=today.replace(hour=8), altitude_ft=5000, icao="h08a"),
            self._flight(local_dt=today.replace(hour=8), altitude_ft=7000, icao="h08b"),
            self._flight(local_dt=today.replace(hour=18), altitude_ft=6000, icao="h18"),
            self._flight(local_dt=monday.replace(hour=10), altitude_ft=4500, icao="mon"),
            # Near distance but above corridor altitude → only altitude bands.
            self._flight(
                local_dt=today.replace(hour=12),
                altitude_ft=12000,
                distance_km=2.0,
                icao="high",
            ),
            # Outside corridor distance → ignored.
            self._flight(
                local_dt=today.replace(hour=9),
                altitude_ft=4000,
                distance_km=20.0,
                icao="far",
            ),
        ]
        # Corridor subset (distance/altitude thresholds from config) — used for
        # weekday expectations so the test stays stable when today is Monday.
        corridor_local_dts = [
            today.replace(hour=8),
            today.replace(hour=8),
            today.replace(hour=18),
            monday.replace(hour=10),
        ]
        expected_by_weekday = [0] * 7
        for local_dt in corridor_local_dts:
            expected_by_weekday[local_dt.weekday()] += 1

        store = {"completed": flights, "active": {}}
        result = self.engine.collect_corridor_breakdown(
            self.config,
            store,
            lookback_days=14,
            week_count=4,
        )

        self.assertEqual(result["lookback_days"], 14)
        self.assertEqual(result["week_count"], 4)
        self.assertEqual(result["corridor_total"], 4)
        self.assertEqual(len(result["by_hour"]), 24)
        self.assertEqual(result["by_hour"][8]["count"], "2")
        self.assertEqual(result["by_hour"][8]["hour"], "8")
        self.assertEqual(result["by_hour"][8]["today_count"], "2")
        self.assertEqual(result["by_hour"][8]["avg_per_day"], "0.0")
        self.assertEqual(result["by_hour"][8]["alt_min_ft"], 5000)
        self.assertEqual(result["by_hour"][8]["alt_max_ft"], 7000)
        self.assertEqual(result["by_hour"][8]["alt_avg_ft"], 6000)
        self.assertEqual(result["by_hour"][18]["count"], "1")
        self.assertEqual(result["by_hour"][18]["today_count"], "1")
        self.assertEqual(result["by_hour"][9]["count"], "0")
        self.assertEqual(result["by_hour"][0]["hour"], "0")
        self.assertEqual(result["hour_baseline_days"], 14)
        self.assertEqual(result["by_hour_today_count"][8], "2")
        self.assertEqual(result["by_hour_avg_per_day"][8], "0.0")
        if monday.date() < today.date():
            self.assertEqual(result["by_hour"][10]["today_count"], "0")
            self.assertEqual(result["by_hour"][10]["avg_per_day"], "0.07")
        else:
            self.assertEqual(result["by_hour"][10]["today_count"], "1")
            self.assertEqual(result["by_hour"][10]["avg_per_day"], "0.0")

        self.assertEqual(len(result["by_weekday"]), 7)
        self.assertEqual(result["by_weekday"][0]["label"], "Mo")
        for weekday, expected in enumerate(expected_by_weekday):
            self.assertEqual(
                result["by_weekday"][weekday]["count"],
                str(expected),
                f"weekday={weekday}",
            )
        self.assertEqual(len(result["by_week"]), 4)
        self.assertTrue(all(row["label"].startswith("KW") for row in result["by_week"]))
        self.assertEqual(sum(int(row["count"]) for row in result["by_week"]), 4)

        band_total = sum(int(row["count"]) for row in result["altitude_bands"])
        # four corridor + one high near-distance band flight
        self.assertEqual(band_total, 5)
        self.assertEqual(result["by_hour_count"][8], "2")
        self.assertEqual(result["by_hour_labels"][8], "08")

        self.assertEqual(len(result["by_weekday_hour"]), 7)
        self.assertEqual(len(result["by_weekday_hour"][0]), 24)
        self.assertEqual(result["by_weekday_hour"][today.weekday()][8], "2")
        self.assertEqual(result["by_weekday_hour"][today.weekday()][18], "1")
        self.assertEqual(result["by_weekday_hour"][monday.weekday()][10], "1")
        self.assertEqual(
            sum(int(v) for row in result["by_weekday_hour"] for v in row),
            4,
        )

    def test_statistics_settings_clamp(self) -> None:
        settings = self.engine.statistics_settings(
            {"statistics": {"lookback_days": 1, "week_count": 100}}
        )
        self.assertEqual(settings["lookback_days"], 7)
        self.assertEqual(settings["week_count"], 52)

    def test_empty_archive(self) -> None:
        result = self.engine.collect_corridor_breakdown(
            self.config,
            {"completed": [], "active": {}},
        )
        self.assertEqual(result["corridor_total"], 0)
        self.assertEqual(result["by_hour_count"], ["0"] * 24)
        self.assertEqual(result["by_hour_avg_per_day"], ["0.0"] * 24)
        self.assertEqual(result["by_hour_today_count"], ["0"] * 24)
        self.assertEqual(result["by_weekday_count"], ["0"] * 7)
        self.assertTrue(all(v == "" for v in result["by_week_alt_avg"]))
        self.assertEqual(result["by_weekday_hour"], [["0"] * 24 for _ in range(7)])

    def test_altitude_bands_split_near_corridor(self) -> None:
        now = datetime.now(LOCAL_TZ).replace(hour=11, minute=0, second=0, microsecond=0)
        store = {
            "completed": [
                self._flight(local_dt=now, altitude_ft=3000, icao="low"),
                self._flight(local_dt=now, altitude_ft=6500, icao="mid"),
                self._flight(local_dt=now, altitude_ft=9000, icao="hi"),
                self._flight(
                    local_dt=now,
                    altitude_ft=15000,
                    distance_km=2.0,
                    icao="above",
                ),
            ],
            "active": {},
        }
        result = self.engine.collect_corridor_breakdown(
            self.config,
            store,
            lookback_days=14,
            week_count=4,
        )
        labels = result["altitude_band_labels"]
        counts = {
            row["label"]: int(c)
            for row, c in zip(result["altitude_bands"], result["altitude_band_counts"])
        }
        self.assertEqual(labels[0], "0–5.000 ft")
        self.assertEqual(counts["0–5.000 ft"], 1)
        self.assertEqual(counts["5–8.000 ft"], 1)
        self.assertEqual(counts["8–10.000 ft"], 1)
        self.assertEqual(counts["> 10.000 ft"], 1)
        self.assertEqual(result["corridor_total"], 3)

    def test_runner_corridor_breakdown(self) -> None:
        now = datetime.now(LOCAL_TZ).replace(hour=14, minute=0, second=0, microsecond=0)
        runner = self.engine.OverflightMonitorRunner(
            config_path=None,
            engine_dir=ENGINE_PATH.parent,
            persist="ha",
            config_overrides=self.config,
        )
        runner.store = {
            "completed": [self._flight(local_dt=now, altitude_ft=5500, icao="run")],
            "active": {},
        }
        result = runner.corridor_breakdown(lookback_days=14, week_count=4)
        self.assertEqual(result["corridor_total"], 1)
        self.assertEqual(result["by_hour"][14]["count"], "1")


if __name__ == "__main__":
    unittest.main()
