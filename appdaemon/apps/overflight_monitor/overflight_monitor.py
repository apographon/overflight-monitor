"""
Overflight Monitor AppDaemon app – 24/7 Überflug-Monitor für Home Assistant.

Lädt die Engine aus apps/overflight_monitor/engine.py (siehe appdaemon/install.sh).

Persistenz (Home Assistant):
- Abgeschlossene Überflüge landen im HA-Recorder (`sensor.<prefix>_flight` + Event)
  und dauerhaft in `/homeassistant/.storage/{storage_basename}`.
- Statistik/Korridor beziehen sich auf den lokalen Kalendertag (Europe/Berlin).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import hassapi as hass


def _load_engine_module(engine_dir: Path) -> Any:
    engine_path = engine_dir / "engine.py"
    if not engine_path.is_file():
        raise FileNotFoundError(f"Overflight Monitor engine nicht gefunden: {engine_path}")
    spec = importlib.util.spec_from_file_location("overflight_monitor_engine", engine_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Overflight Monitor engine konnte nicht geladen werden: {engine_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _find_engine_dir(app_dir: Path) -> Path:
    candidates = [
        app_dir,
        app_dir.parent / "overflight_monitor",
    ]
    for candidate in candidates:
        if (candidate / "engine.py").is_file():
            return candidate
    raise FileNotFoundError(
        "Overflight Monitor engine not found. Bitte appdaemon/install.sh auf Home Assistant ausführen."
    )


class OverflightMonitor(hass.Hass):
    # Fixed slots so the Lovelace map card can list stable entity IDs.
    MAP_SLOTS = 16
    ARCHIVE_KEEP_DAYS = 90

    def initialize(self) -> None:
        # Avoid assigning self.app_dir — AppDaemon 4.5+ exposes that as a read-only property.
        self.install_dir = Path(
            self.args.get("app_dir", str(Path(__file__).resolve().parent))
        )
        self.project_dir = Path(self.args.get("project_dir", str(self.install_dir)))
        engine_dir = _find_engine_dir(self.install_dir)
        self.engine = _load_engine_module(engine_dir)

        config_path = Path(self.args.get("config", str(engine_dir / "config.json")))
        config_overrides: dict[str, Any] = {}

        opensky_id = self.args.get("opensky_client_id", "").strip()
        opensky_secret = self.args.get("opensky_client_secret", "").strip()
        if opensky_id and opensky_secret:
            config_overrides["opensky"] = {
                "client_id": opensky_id,
                "client_secret": opensky_secret,
            }

        poll_override = self.args.get("poll_interval")
        if poll_override is not None:
            config_overrides.setdefault("detection", {})["poll_interval_seconds"] = int(poll_override)

        if self.args.get("paths"):
            config_overrides["paths"] = dict(self.args["paths"])

        email_overrides: dict[str, Any] = {}
        presence_mode = (self.args.get("email_presence_mode") or "").strip()
        presence_entity = (self.args.get("email_presence_entity") or "").strip()
        presence_states = self.args.get("email_presence_home_states")
        kill_switch_entity = (
            self.args.get("email_kill_switch_entity")
        or "input_boolean.overflight_monitor_e_mail_aktiv"
        ).strip()
        legacy_home_entity = (self.args.get("email_suppress_when_home_entity") or "").strip()
        legacy_home_states = self.args.get("email_suppress_when_home_states")
        if presence_mode:
            email_overrides["presence_mode"] = presence_mode
        elif legacy_home_entity:
            email_overrides["presence_mode"] = "away_only"
        if presence_entity:
            email_overrides["presence_entity"] = presence_entity
        elif legacy_home_entity:
            email_overrides["presence_entity"] = legacy_home_entity
        if presence_states is not None:
            email_overrides["presence_home_states"] = presence_states
        elif legacy_home_states is not None:
            email_overrides["presence_home_states"] = legacy_home_states
        if kill_switch_entity:
            email_overrides["kill_switch_entity"] = kill_switch_entity
        if legacy_home_entity and not presence_mode:
            # Preserve the old behavior when only the legacy config is present.
            email_overrides.setdefault("presence_mode", "away_only")
        if email_overrides:
            config_overrides.setdefault("email", {}).update(email_overrides)

        self.engine.configure_sinks(
            log_fn=self._log_engine,
            alert_fn=self._on_alert,
            email_fn=self._on_email,
            weather_fn=self._read_weather_snapshot,
            state_fn=self._read_entity_state,
            project_dir=self.project_dir,
        )

        self.runner = self.engine.OverflightMonitorRunner(
            config_path,
            project_dir=self.project_dir,
            config_overrides=config_overrides or None,
            persist="ha",
        )

        self.notify_service = (self.args.get("notify_service") or "").strip()
        self.email_notify_service = (self.args.get("email_notify_service") or "").strip()
        self.email_kill_switch_entity = kill_switch_entity
        self.entity_prefix = self.args.get("entity_prefix", "sensor.overflight_monitor").rstrip(".")
        self.display_name = (self.args.get("display_name") or "Overflight Monitor").strip()
        self.app_slug = (self.args.get("app_slug") or "").strip() or self._slug_from_entity_prefix(self.entity_prefix)
        self.storage_basename = (self.args.get("storage_basename") or "").strip() or f"{self.app_slug}_overflights"
        raw_slots = self.args.get("map_slots", self.MAP_SLOTS)
        try:
            slots = int(raw_slots)
        except (TypeError, ValueError):
            slots = self.MAP_SLOTS
        # 0 / negative accidentally disables the map — fall back to default.
        self.map_slots = slots if slots > 0 else self.MAP_SLOTS
        self._map_slot_for_icao: dict[str, int] = {}
        self._icao_for_slot: dict[int, str] = {}
        self.archive_path = self._resolve_archive_path()
        self._archived_ids: set[str] = set()
        self.report_button = (
            self.args.get("report_button") or f"input_button.{self.app_slug}_hat_gestort"
        ).strip()
        self._last_report_status: str = "none"
        self.weather_entity = (
            self.args.get("weather_entity") or "weather.finsing_kraftwerk"
        ).strip()
        self.weather_cloud_entity = (
            self.args.get("weather_cloud_entity")
            or "sensor.finsing_kraftwerk_bewolkungsgrad"
        ).strip()
        self.weather_precip_entity = (
            self.args.get("weather_precip_entity")
            or "sensor.finsing_kraftwerk_niederschlag"
        ).strip()
        self.weather_fog_entity = (
            self.args.get("weather_fog_entity")
            or "sensor.finsing_kraftwerk_nebelwahrscheinlichkeit"
        ).strip()

        completed = self._bootstrap_archive()
        self.runner.load_completed(completed)
        self._archived_ids = {str(item.get("id")) for item in completed if item.get("id")}

        poll_seconds = int(
            poll_override or self.runner.config["detection"]["poll_interval_seconds"]
        )

        self.log(
            f"{self.display_name} gestartet – Poll alle {poll_seconds}s, Persistenz HA "
            f"({self.archive_path}, {len(completed)} Flüge), "
            f"Notify: {self.notify_service or 'deaktiviert'}, "
            f"E-Mail: {self.email_notify_service or 'Simulation/Log'}, "
            f"Map-Slots: {self.map_slots}, "
            f"Melden: {self.report_button}, "
            f"Wetter: {self.weather_entity}"
        )

        self._ensure_map_slots()
        if self.entity_exists(self.report_button):
            self.listen_state(self._on_report_button, self.report_button)
        else:
            self.log(
                f"Warnung: Melde-Button {self.report_button} fehlt – "
                "Helper in HA anlegen (input_button)."
            )
        self.run_every(self.poll, "now", poll_seconds)
        self.poll({})

    @staticmethod
    def _slug_from_entity_prefix(prefix: str) -> str:
        if "." in prefix:
            return prefix.split(".", 1)[1]
        return prefix.replace("-", "_")

    def _tracker_dev_id(self, slot: int) -> str:
        return f"{self.app_slug}_{slot:02d}"

    def _event_name(self, kind: str) -> str:
        return f"{self.app_slug}_{kind}"

    def _tracker_active_attr(self) -> str:
        return f"{self.app_slug}_active"

    def _ensure_map_slots(self) -> None:
        """Register device_tracker slots so the map card always has entities."""
        loc = self.runner.config.get("location", {})
        lat = loc.get("latitude")
        lon = loc.get("longitude")
        for slot in range(1, self.map_slots + 1):
            dev_id = self._tracker_dev_id(slot)
            entity_id = f"device_tracker.{dev_id}"
            if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                try:
                    # device_tracker.see creates/registers the entity in HA.
                    self.call_service(
                        "device_tracker/see",
                        dev_id=dev_id,
                        gps=[float(lat), float(lon)],
                        gps_accuracy=1,
                        location_name="home",
                    )
                except Exception as exc:  # noqa: BLE001
                    self.log(f"Map-Slot anlegen fehlgeschlagen ({dev_id}): {exc}")
            self._clear_map_slot(slot)
            if not self.entity_exists(entity_id):
                self.log(f"Warnung: {entity_id} nach Anlegen nicht vorhanden")

    def _resolve_archive_path(self) -> Path:
        configured = (self.args.get("ha_storage_path") or "").strip()
        if configured:
            return Path(configured)
        basename = self.storage_basename
        candidates = [
            Path(f"/homeassistant/.storage/{basename}"),
            Path(f"/config/.storage/{basename}"),
            self.install_dir / "data" / f"{basename}.storage",
        ]
        for path in candidates[:-1]:
            if path.parent.is_dir():
                return path
        return candidates[-1]

    def _legacy_txt_path(self) -> Path:
        return Path(self.runner.db_path)

    def _bootstrap_archive(self) -> list[dict[str, Any]]:
        completed = self.engine.load_ha_storage(self.archive_path)
        if completed:
            self.log(f"HA-Archiv geladen: {len(completed)} Überflüge aus {self.archive_path}")
            return completed

        legacy = self._legacy_txt_path()
        if legacy.is_file():
            store = self.engine.load_store(legacy)
            self.engine.prune_completed(store, keep_days=self.ARCHIVE_KEEP_DAYS)
            completed = list(store.get("completed", []))
            if completed:
                self.engine.save_ha_storage(self.archive_path, completed)
                # Avoid flooding the recorder with hundreds of historical state writes.
                # New completions are written to the recorder going forward.
                renamed = legacy.with_suffix(legacy.suffix + ".migrated")
                try:
                    legacy.rename(renamed)
                    self.log(
                        f"Migration: {len(completed)} Überflüge aus {legacy.name} → HA-Storage; "
                        f"Datei umbenannt nach {renamed.name}"
                    )
                except OSError as exc:
                    self.log(f"Migration ok, Rename von {legacy} fehlgeschlagen: {exc}")
                return completed

        self.engine.save_ha_storage(self.archive_path, [])
        self.log(f"Neues HA-Archiv angelegt: {self.archive_path}")
        return []

    def _persist_archive(self) -> None:
        completed = list(self.runner.store.get("completed", []))
        self.engine.prune_completed(self.runner.store, keep_days=self.ARCHIVE_KEEP_DAYS)
        completed = list(self.runner.store.get("completed", []))
        self.engine.save_ha_storage(self.archive_path, completed)

    def _flight_attributes(self, overflight: dict[str, Any]) -> dict[str, Any]:
        weather = self.engine.preferred_weather(overflight) or {}
        return {
            "friendly_name": f"{self.display_name} Flug-Archiv",
            "icon": "mdi:airplane-check",
            "source": self.app_slug,
            "flight_id": overflight.get("id"),
            "icao24": overflight.get("icao24"),
            "callsign": overflight.get("callsign"),
            "aircraft_type": overflight.get("aircraft_type"),
            "registration": overflight.get("registration"),
            "overflight_start": overflight.get("overflight_start"),
            "overflight_end": overflight.get("overflight_end"),
            "closest_distance_km": overflight.get("closest_distance_km"),
            "closest_altitude_ft": overflight.get("closest_altitude_ft"),
            "closest_speed_kts": overflight.get("closest_speed_kts"),
            "closest_latitude": overflight.get("closest_latitude"),
            "closest_longitude": overflight.get("closest_longitude"),
            "closest_at": overflight.get("closest_at"),
            "departure_icao": overflight.get("departure_icao"),
            "arrival_icao": overflight.get("arrival_icao"),
            "muc_related": overflight.get("muc_related"),
            "triggered_rules": overflight.get("triggered_rules", []),
            "trace": self.engine.format_trace(overflight),
            "route": self.engine.format_route(overflight),
            "weather_condition": weather.get("condition"),
            "weather_cloud_cover_pct": weather.get("cloud_cover_pct"),
            "weather_precip_mm_h": weather.get("precip_mm_h"),
            "weather_wind_speed_kmh": weather.get("wind_speed_kmh"),
            "weather_wind_bearing": weather.get("wind_bearing"),
            "weather_temperature_c": weather.get("temperature_c"),
            "weather_humidity_pct": weather.get("humidity_pct"),
            "weather_visibility_km": weather.get("visibility_km"),
            "weather_brief": self.engine.format_weather_brief(weather or None),
            "weather_at_closest": overflight.get("weather_at_closest"),
            "weather_at_end": overflight.get("weather_at_end"),
            "local_day": (
                self.engine.overflight_local_date(overflight).isoformat()
                if self.engine.overflight_local_date(overflight)
                else None
            ),
        }

    def _publish_flight_to_recorder(
        self, overflight: dict[str, Any], *, migrating: bool = False
    ) -> None:
        flight_id = str(overflight.get("id") or "")
        if not flight_id:
            return
        attrs = self._flight_attributes(overflight)
        self.set_state(
            f"{self.entity_prefix}_flight",
            state=flight_id,
            attributes=attrs,
        )
        event_payload = {
            "flight_id": flight_id,
            "callsign": overflight.get("callsign"),
            "icao24": overflight.get("icao24"),
            "closest_distance_km": overflight.get("closest_distance_km"),
            "closest_altitude_ft": overflight.get("closest_altitude_ft"),
            "aircraft_type": overflight.get("aircraft_type"),
            "departure_icao": overflight.get("departure_icao"),
            "arrival_icao": overflight.get("arrival_icao"),
            "overflight_end": overflight.get("overflight_end"),
            "local_day": attrs.get("local_day"),
            "migrating": migrating,
        }
        self.fire_event(self._event_name("overflight"), **event_payload)

    def _archive_new_completed(self, items: list[dict[str, Any]]) -> None:
        if not items:
            return
        for item in items:
            flight_id = str(item.get("id") or "")
            if not flight_id or flight_id in self._archived_ids:
                continue
            self._publish_flight_to_recorder(item)
            self._archived_ids.add(flight_id)
        self._persist_archive()

    def _sync_reopened_ids(self) -> None:
        reopened_ids = self.runner.store.pop("_reopened_ids", [])
        if not isinstance(reopened_ids, list):
            return
        for flight_id in reopened_ids:
            if flight_id:
                self._archived_ids.discard(str(flight_id))

    def _log_engine(self, msg: str) -> None:
        self.log(msg)

    def _sensor_float(self, entity_id: str) -> float | None:
        if not entity_id:
            return None
        try:
            raw = self.get_state(entity_id)
        except Exception:  # noqa: BLE001
            return None
        if raw in (None, "", "unknown", "unavailable"):
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    def _read_entity_state(self, entity_id: str) -> str | None:
        """Read a HA entity state for engine-side presence checks."""
        if not entity_id:
            return None
        try:
            raw = self.get_state(entity_id)
        except Exception as exc:  # noqa: BLE001
            self.log(f"Präsenz lesen fehlgeschlagen ({entity_id}): {exc}", level="WARNING")
            return None
        if raw in (None, "", "unknown", "unavailable"):
            return None
        return str(raw)

    def _read_weather_snapshot(self) -> dict[str, Any] | None:
        """Snapshot DWD/Finsing weather for overflight calibration archive."""
        entity = self.weather_entity
        if not entity:
            return None
        try:
            state = self.get_state(entity)
            attrs = self.get_state(entity, attribute="all")
        except Exception as exc:  # noqa: BLE001
            self.log(f"Wetter lesen fehlgeschlagen ({entity}): {exc}", level="WARNING")
            return None
        if state in (None, "unknown", "unavailable"):
            return None
        attr_map = {}
        if isinstance(attrs, dict):
            attr_map = attrs.get("attributes") or {}
            if not isinstance(attr_map, dict):
                attr_map = {}
        return {
            "condition": state,
            "cloud_cover_pct": self._sensor_float(self.weather_cloud_entity),
            "precip_mm_h": self._sensor_float(self.weather_precip_entity),
            "fog_probability_pct": self._sensor_float(self.weather_fog_entity),
            "wind_speed_kmh": attr_map.get("wind_speed"),
            "wind_bearing": attr_map.get("wind_bearing"),
            "temperature_c": attr_map.get("temperature"),
            "humidity_pct": attr_map.get("humidity"),
            "pressure_hpa": attr_map.get("pressure"),
            "visibility_km": attr_map.get("visibility"),
            "uv_index": attr_map.get("uv_index"),
            "source": entity,
            "captured_at": self.engine.utc_now_iso(),
        }

    @staticmethod
    def _altitude_color(altitude_ft: int | float | None) -> str:
        """Map altitude bands to marker colors (low=warm, high=cool)."""
        if not isinstance(altitude_ft, (int, float)):
            return "#78909c"
        if altitude_ft < 5000:
            return "#e53935"  # low / approach
        if altitude_ft < 12000:
            return "#fb8c00"  # mid-low
        if altitude_ft < 25000:
            return "#1e88e5"  # mid-high
        return "#8e24aa"  # cruise / high

    @staticmethod
    def _plane_marker_picture(color: str) -> str:
        """Colored SVG plane badge for map markers (entity_picture)."""
        from urllib.parse import quote

        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">'
            f'<circle cx="24" cy="24" r="22" fill="{color}"/>'
            '<path fill="#ffffff" d="M24 8c1.2 0 2 0.8 2 2v8.2l12 5.2c0.7 0.3 '
            "1 0.9 1 1.6 0 0.8-0.6 1.4-1.4 1.4h-11.6v5.8l4.8 3.2c0.5 0.3 0.8 "
            "0.8 0.8 1.4 0 0.9-0.7 1.6-1.6 1.6h-10.2c-0.9 0-1.6-0.7-1.6-1.6 "
            "0-0.6 0.3-1.1 0.8-1.4l4.8-3.2v-5.8H8.4C7.6 26.4 7 25.8 7 25 "
            "c0-0.7 0.3-1.3 1-1.6l12-5.2V10c0-1.2 0.8-2 2-2z\"/>"
            "</svg>"
        )
        return "data:image/svg+xml," + quote(svg)

    def _map_max_altitude_ft(self) -> int:
        override = self.args.get("map_max_altitude_ft")
        if override is not None:
            return int(override)
        # Show more than the low corridor so the map is not empty most of the time.
        return int(
            max(
                alt
                for _, alt in self.engine.calibration_pass_bands(
                    self.runner.config, "audible"
                )
            )
        )

    def _map_positions(self, active_sorted: list[dict[str, Any]]) -> list[dict[str, Any]]:
        max_alt = self._map_max_altitude_ft()
        positions: list[dict[str, Any]] = []
        for item in active_sorted:
            lat = item.get("last_latitude", item.get("closest_latitude"))
            lon = item.get("last_longitude", item.get("closest_longitude"))
            if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
                continue
            altitude_ft = item.get("last_altitude_ft", item.get("closest_altitude_ft"))
            if not isinstance(altitude_ft, (int, float)) or altitude_ft >= max_alt:
                continue
            positions.append(
                {
                    "icao24": item.get("icao24") or "unknown",
                    "callsign": (item.get("callsign") or "").strip() or None,
                    "aircraft_type": item.get("aircraft_type"),
                    "latitude": float(lat),
                    "longitude": float(lon),
                    "altitude_ft": altitude_ft,
                    "distance_km": item.get("last_distance_km", item.get("closest_distance_km")),
                    "speed_kts": item.get("last_speed_kts", item.get("closest_speed_kts")),
                    "route": self.engine.format_route(item),
                    "departure_icao": item.get("departure_icao"),
                    "arrival_icao": item.get("arrival_icao"),
                }
            )
        return positions

    def _clear_map_slot(self, slot: int) -> None:
        """Hide an unused slot from the map (no coordinates, not unavailable)."""
        dev_id = self._tracker_dev_id(slot)
        entity_id = f"device_tracker.{dev_id}"
        self.set_state(
            entity_id,
            state="home",
            attributes={
                "friendly_name": f"{self.display_name} {slot:02d}",
                "icon": "mdi:airplane-off",
                "source": self.app_slug,
                "source_type": "gps",
                "entity_picture": None,
                "latitude": None,
                "longitude": None,
                "gps_accuracy": None,
                "icao24": None,
                "callsign": None,
                "aircraft_type": None,
                "altitude_ft": None,
                "distance_km": None,
                "speed_kts": None,
                "route": None,
                "departure_icao": None,
                "arrival_icao": None,
                self._tracker_active_attr(): False,
            },
        )

    def _update_map_slot(self, slot: int, ac: dict[str, Any]) -> None:
        dev_id = self._tracker_dev_id(slot)
        entity_id = f"device_tracker.{dev_id}"
        label = ac["callsign"] or ac["icao24"].upper()
        color = self._altitude_color(ac.get("altitude_ft"))
        picture = self._plane_marker_picture(color)
        try:
            self.call_service(
                "device_tracker/see",
                dev_id=dev_id,
                gps=[ac["latitude"], ac["longitude"]],
                gps_accuracy=75,
                location_name="not_home",
            )
        except Exception as exc:  # noqa: BLE001 — keep poll loop alive
            self.log(f"device_tracker.see fehlgeschlagen ({dev_id}): {exc}")
        self.set_state(
            entity_id,
            state="not_home",
            attributes={
                "friendly_name": label,
                "icon": "mdi:airplane",
                "entity_picture": picture,
                "latitude": ac["latitude"],
                "longitude": ac["longitude"],
                "gps_accuracy": 75,
                "source": self.app_slug,
                "source_type": "gps",
                "icao24": ac["icao24"],
                "callsign": ac["callsign"],
                "aircraft_type": ac.get("aircraft_type"),
                "altitude_ft": ac.get("altitude_ft"),
                "altitude_color": color,
                "distance_km": ac.get("distance_km"),
                "speed_kts": ac.get("speed_kts"),
                "route": ac.get("route"),
                "departure_icao": ac.get("departure_icao"),
                "arrival_icao": ac.get("arrival_icao"),
                self._tracker_active_attr(): True,
            },
        )

    def _sync_map_trackers(self, positions: list[dict[str, Any]]) -> None:
        """Publish only currently active aircraft to device_tracker.<slug>_01..N."""
        current_icaos = {ac["icao24"] for ac in positions}

        for icao in list(self._map_slot_for_icao):
            if icao not in current_icaos:
                slot = self._map_slot_for_icao.pop(icao)
                self._icao_for_slot.pop(slot, None)
                self._clear_map_slot(slot)

        for ac in positions:
            icao = ac["icao24"]
            if icao not in self._map_slot_for_icao:
                free_slot = next(
                    (slot for slot in range(1, self.map_slots + 1) if slot not in self._icao_for_slot),
                    None,
                )
                if free_slot is None:
                    continue
                self._map_slot_for_icao[icao] = free_slot
                self._icao_for_slot[free_slot] = icao
            self._update_map_slot(self._map_slot_for_icao[icao], ac)

        for slot in range(1, self.map_slots + 1):
            if slot not in self._icao_for_slot:
                self._clear_map_slot(slot)

    def poll(self, kwargs: dict[str, Any]) -> None:
        stats = self.runner.poll()
        self._sync_reopened_ids()
        new_completed = self.runner.consume_new_completed()
        self._archive_new_completed(new_completed)

        store = self.runner.store
        active = self.runner.active_overflights()
        for item in active:
            self.engine.ensure_muc_classification(item, self.runner.config)
        for item in store.get("completed", []):
            self.engine.ensure_muc_classification(item, self.runner.config)
        active_sorted = sorted(
            active,
            key=lambda item: self.engine.altitude_sort_key(
                item.get("last_altitude_ft", item.get("closest_altitude_ft"))
            ),
        )
        active_traces = [self.engine.format_trace(item) for item in active_sorted]
        candidate_traces = [
            self.engine.format_trace(item) for item in store.get("candidates", {}).values()
        ]
        pending_traces = [
            self.engine.format_trace(item) for item in store.get("pending_verification", [])
        ]
        today = self.engine.local_today()
        completed_today = [
            item
            for item in store.get("completed", [])
            if self.engine.overflight_local_date(item) == today
        ]
        recent = list(completed_today[-5:])
        recent.reverse()
        recent_traces = [self.engine.format_recent_trace(item) for item in recent]
        last = self.runner.last_completed()
        period = stats.get("period") or self.engine.period_label_today()
        status_line = (
            f"aktiv={stats['active']}, prüfung={stats['candidates']}, "
            f"geloggt_heute={stats['completed_today']}, wartend={stats['pending']}"
        )

        map_positions = self._map_positions(active_sorted)
        self._sync_map_trackers(map_positions)

        attrs: dict[str, Any] = {
            "friendly_name": f"{self.display_name} Aktive Überflüge",
            "unit_of_measurement": "Flugzeuge",
            "state_class": "measurement",
            "icon": "mdi:airplane",
            "candidates": int(stats["candidates"]),
            "completed": int(stats["completed"]),
            "completed_today": int(stats["completed_today"]),
            "pending": int(stats["pending"]),
            "active_traces": active_traces,
            "candidate_traces": candidate_traces,
            "pending_traces": pending_traces,
            "recent_traces": recent_traces,
            "status_line": status_line,
            "period": period,
            "day": stats.get("day"),
            "last_run": self.engine.local_now().strftime("%H:%M:%S"),
            "map_markers": len(map_positions),
            "location": self.runner.config["location"]["name"],
            "radius_km": self.runner.config["detection"]["radius_km"],
            "archive_path": str(self.archive_path),
            "archive_count": len(store.get("completed", [])),
        }
        self.set_state(
            f"{self.entity_prefix}_active",
            state=str(stats["active"]),
            attributes=attrs,
        )

        self.set_state(
            f"{self.entity_prefix}_completed",
            state=str(stats["completed_today"]),
            attributes={
                "friendly_name": f"{self.display_name} Geloggt heute",
                "icon": "mdi:clipboard-text-clock",
                "unit_of_measurement": "Flugzeuge",
                "state_class": "measurement",
                "recent_traces": recent_traces,
                "pending": int(stats["pending"]),
                "candidates": int(stats["candidates"]),
                "completed_total": int(stats["completed"]),
                "period": period,
                "day": stats.get("day"),
            },
        )

        if last:
            self.set_state(
                f"{self.entity_prefix}_last_overflight",
                state=self.engine.format_callsign_with_time(last),
                attributes={
                    "friendly_name": f"{self.display_name} Letzter Überflug",
                    "icon": "mdi:airplane-landing",
                    "time": self.engine.format_local_hhmm(last),
                    "callsign": last.get("callsign") or last.get("icao24"),
                    "trace": self.engine.format_recent_trace(last),
                    "route": self.engine.format_route(last),
                    "closest_distance_km": last.get("closest_distance_km"),
                    "closest_altitude_ft": last.get("closest_altitude_ft"),
                    "aircraft_type": last.get("aircraft_type"),
                    "overflight_end": last.get("overflight_end"),
                    "triggered_rules": last.get("triggered_rules", []),
                },
            )

        self._ensure_last_alert()
        # Refresh last_alert time/trace each poll when we know the latest alert overflight.
        self._refresh_last_alert_from_archive()

        corridor = self.runner.corridor_statistics(day="today")
        thresholds = corridor["thresholds"]
        ref_icao = self.engine.muc_icao(self.runner.config)
        self.set_state(
            f"{self.entity_prefix}_corridor",
            state=str(corridor["corridor_total"]),
            attributes={
                "friendly_name": f"{self.display_name} Korridor heute",
                "icon": "mdi:airplane-marker",
                "unit_of_measurement": "Flugzeuge",
                "state_class": "measurement",
                "period": corridor["period"],
                "day": corridor["day"],
                "thresholds_line": thresholds.get("thresholds_line")
                or self.engine.format_calibration_thresholds_line(self.runner.config),
                "stats_line": (
                    f"gesamt={corridor['airborne_total']}, "
                    f"korridor={corridor['corridor_total']}, "
                    f"{ref_icao.lower()}={corridor['corridor_muc']}, "
                    f"laut={corridor['loud_total']}, "
                    f"hoerbar={corridor['audible_total']}"
                ),
                "airborne_total": int(corridor["airborne_total"]),
                "corridor_total": int(corridor["corridor_total"]),
                # Keep as string so HA/AppDaemon does not drop the attribute when 0.
                "reference_airport_icao": ref_icao,
                "muc_total": str(int(corridor["corridor_muc"])),
                "loud_total": int(corridor["loud_total"]),
                "audible_total": int(corridor["audible_total"]),
                "audible_altitude_ft_lt": int(thresholds["audible_altitude_ft_lt"]),
                "loud_distance_km_lt": thresholds.get("loud_distance_km_lt"),
                "loud_altitude_ft_lt": thresholds.get("loud_altitude_ft_lt"),
                "loud_far_distance_km_lt": thresholds.get("loud_far_distance_km_lt"),
                "loud_far_altitude_ft_lt": thresholds.get("loud_far_altitude_ft_lt"),
                "audible_far_distance_km_lt": thresholds.get("audible_far_distance_km_lt"),
                "audible_far_altitude_ft_lt": thresholds.get("audible_far_altitude_ft_lt"),
                "corridor_alt_min_ft": corridor["corridor_alt_min_ft"],
                "corridor_alt_median_ft": corridor["corridor_alt_median_ft"],
                "corridor_alt_max_ft": corridor["corridor_alt_max_ft"],
                "corridor_dist_min_km": corridor["corridor_dist_min_km"],
                "corridor_dist_median_km": corridor["corridor_dist_median_km"],
                "corridor_dist_max_km": corridor["corridor_dist_max_km"],
                "altitude_bands": [
                    f"{b['label']}: {b['count']}" for b in corridor["altitude_bands"]
                ],
                "sectors": [f"{s['label']}: {s['count']}" for s in corridor["sectors"]],
                "alert_rules": [
                    f"{r['name']}: {r['hits']}" for r in corridor["alert_rules"]
                ],
                "low_corridor_rows": corridor["low_corridor_rows"],
                "low_corridor_traces": corridor["low_corridor_traces"],
                "low_corridor_more": int(corridor["low_corridor_more"]),
            },
        )

        trend = self.runner.daily_trend(days=30)
        self.set_state(
            f"{self.entity_prefix}_trend",
            state=str(trend["sum_7"]["corridor"]),
            attributes={
                "friendly_name": f"{self.display_name} Trend",
                "icon": "mdi:chart-timeline-variant",
                "unit_of_measurement": "Korridor/7d",
                "state_class": "measurement",
                "sum_7_completed": trend["sum_7"]["completed"],
                "sum_7_corridor": trend["sum_7"]["corridor"],
                "sum_7_loud": trend["sum_7"]["loud"],
                "sum_7_audible": trend["sum_7"]["audible"],
                "sum_30_completed": trend["sum_30"]["completed"],
                "sum_30_corridor": trend["sum_30"]["corridor"],
                "sum_30_loud": trend["sum_30"]["loud"],
                "sum_30_audible": trend["sum_30"]["audible"],
                "lines_7": trend["lines_7"],
                "lines_30": trend["lines_30"],
                "period": "letzte 7 / 30 Kalendertage (Europe/Berlin)",
            },
        )
        self._publish_email_log()
        self._publish_feedback_log()
        # Persist heuristic MUC tags applied during this poll.
        self._persist_archive()

    def _publish_feedback_log(self) -> None:
        try:
            entries = self.engine.recent_feedback_log(self.runner.store, limit=20)
        except Exception as exc:  # noqa: BLE001
            self.log(f"Feedback-Log Update fehlgeschlagen: {exc}", level="WARNING")
            return
        latest = entries[0] if entries else None
        state = self._last_report_status
        if latest and state in (None, "none", "unknown", "unavailable"):
            state = latest.get("callsign") or "ok"
        self.set_state(
            f"{self.entity_prefix}_last_feedback",
            state=str(state or "none"),
            attributes={
                "friendly_name": f"{self.display_name} Feedback",
                "icon": "mdi:volume-vibrate",
                "count": len(entries),
                "last": (
                    f"{latest['callsign']} · {latest['when']}" if latest else "keine"
                ),
                "last_callsign": latest["callsign"] if latest else None,
                "last_when": latest["when"] if latest else None,
                "entries": entries,
                "lines": [
                    (
                        f"{e['when']}  {e['callsign']:8}  "
                        f"{e.get('distance_km') if e.get('distance_km') is not None else '?'} km / "
                        f"{e.get('altitude_ft') if e.get('altitude_ft') is not None else '?'} ft"
                        + (" · Mail" if e.get("emailed") else "")
                        + (
                            f" · {e['weather_brief']}"
                            if e.get("weather_brief")
                            else ""
                        )
                    )
                    for e in entries
                ],
            },
        )

    def _on_report_button(
        self,
        entity: str,
        attribute: str,
        old: Any,
        new: Any,
        kwargs: dict[str, Any],
    ) -> None:
        """One-tap: mark the most relevant current/recent flight as too loud."""
        del entity, attribute, old, kwargs
        if new in (None, "unknown", "unavailable", ""):
            return

        overflight = self.engine.pick_relevant_disturbance_overflight(
            self.runner.store,
            self.runner.config,
            recent_minutes=15,
        )
        if overflight is None:
            self._last_report_status = "kein Flug gefunden"
            self.log("Manuelle Meldung ohne Treffer (kein aktiver/kürzlicher Flug)")
            self._publish_feedback_log()
            return

        result = self.engine.report_overflight_too_loud(
            self.runner.config,
            overflight,
            self.runner.email_log,
            source="dashboard",
        )
        callsign = result.get("callsign") or "?"
        dist = overflight.get("closest_distance_km")
        alt = overflight.get("min_altitude_ft") or overflight.get("closest_altitude_ft")
        detail = (
            f"{callsign}"
            + (f" · {float(dist):.1f} km" if isinstance(dist, (int, float)) else "")
            + (f" / {alt} ft" if isinstance(alt, int) else "")
        )
        if result.get("ok"):
            self._last_report_status = f"gemeldet: {detail}"
            self.log(f"Manuelle Störmeldung: {detail} (E-Mail + Feedback)")
        else:
            self._last_report_status = f"Feedback {detail} (E-Mail fehlgeschlagen)"
            self.log(
                f"Manuelle Störmeldung: Feedback für {detail} gespeichert, "
                f"E-Mail fehlgeschlagen: {result.get('error')}",
                level="WARNING",
            )

        self.fire_event(
            self._event_name("feedback"),
            feedback="too_loud",
            source="dashboard",
            callsign=callsign,
            icao24=overflight.get("icao24"),
            overflight_id=overflight.get("id"),
            closest_distance_km=overflight.get("closest_distance_km"),
            closest_altitude_ft=overflight.get("closest_altitude_ft"),
            email_ok=bool(result.get("ok")),
        )
        self._persist_archive()
        self._publish_email_log()
        self._publish_feedback_log()

    def _publish_email_log(self) -> None:
        """Expose recent delivered complaint emails for the dashboard table."""
        entries = self.engine.recent_email_log(
            self.runner.store, self.runner.config, limit=30
        )
        today_count = self.engine.emails_sent_today_count(self.runner.store)
        latest = entries[0] if entries else None
        self.set_state(
            f"{self.entity_prefix}_email_log",
            state=str(today_count),
            attributes={
                "friendly_name": f"{self.display_name} E-Mail-Log",
                "icon": "mdi:email-outline",
                "unit_of_measurement": "heute",
                "state_class": "measurement",
                "count_today": today_count,
                "count_shown": len(entries),
                "last": (
                    f"{latest['callsign']} · {latest['when']}" if latest else "keine"
                ),
                "last_callsign": latest["callsign"] if latest else None,
                "last_when": latest["when"] if latest else None,
                "last_reason": latest["reason"] if latest else None,
                "entries": entries,
                "lines": [
                    f"{e['when']}  {e['callsign']:8}  {e['reason']}" for e in entries
                ],
            },
        )

    def _publish_last_alert(
        self,
        *,
        state: str,
        trace: str | None = None,
        rules: list[str] | None = None,
        overflight_end: str | None = None,
        time: str | None = None,
        callsign: str | None = None,
    ) -> None:
        self.set_state(
            f"{self.entity_prefix}_last_alert",
            state=state,
            attributes={
                "friendly_name": f"{self.display_name} Letzter Alarm",
                "icon": "mdi:bell-ring",
                "time": time,
                "callsign": callsign,
                "trace": trace,
                "rules": rules or [],
                "overflight_end": overflight_end,
            },
        )

    def _publish_alert_from_overflight(
        self,
        overflight: dict[str, Any],
        *,
        rules: list[str] | None = None,
        ac: dict[str, Any] | None = None,
    ) -> None:
        matched = list(rules if rules is not None else (overflight.get("triggered_rules") or []))
        callsign = overflight.get("callsign") or overflight.get("icao24") or "unknown"
        self._publish_last_alert(
            state=self.engine.format_callsign_with_time(overflight),
            time=self.engine.format_local_hhmm(overflight),
            callsign=callsign,
            trace=(
                self.engine.format_recent_trace(overflight)
                if ac is None
                else f"{self.engine.format_local_hhmm(overflight)}  {self.engine.format_trace(overflight, ac)}"
            ),
            rules=matched,
            overflight_end=overflight.get("overflight_end") or self.engine.utc_now_iso(),
        )

    def _latest_alert_overflight(self) -> dict[str, Any] | None:
        for item in reversed(list(self.runner.store.get("completed", []))):
            if item.get("triggered_rules"):
                return item
        return None

    def _ensure_last_alert(self) -> None:
        """Recreate sensor after AppDaemon restarts (entity only lived in HA memory)."""
        entity_id = f"{self.entity_prefix}_last_alert"
        if self.entity_exists(entity_id):
            return
        item = self._latest_alert_overflight()
        if item is not None:
            self._publish_alert_from_overflight(item)
            return
        self._publish_last_alert(state="none", trace=None, rules=[], overflight_end=None)

    def _refresh_last_alert_from_archive(self) -> None:
        """Keep hh:mm/trace in sync even if the entity already exists."""
        item = self._latest_alert_overflight()
        if item is None:
            return
        entity_id = f"{self.entity_prefix}_last_alert"
        current = self.get_state(entity_id, attribute="overflight_end")
        end = item.get("overflight_end")
        # Always refresh when missing time, or when archive tip changed.
        if self.get_state(entity_id, attribute="time") and current == end:
            return
        self._publish_alert_from_overflight(item)

    def _on_alert(
        self,
        overflight: dict[str, Any],
        ac: dict[str, Any] | None,
        rules: list[str],
    ) -> None:
        trace = self.engine.format_trace(overflight, ac)
        title = f"{self.display_name}: {rules[0]}"
        message = f"{self.engine.format_local_hhmm(overflight)}  {trace}\n{'; '.join(rules)}"

        self._publish_alert_from_overflight(overflight, rules=rules, ac=ac)

        self.fire_event(
            self._event_name("alert"),
            trace=trace,
            rules=rules,
            callsign=overflight.get("callsign"),
            icao24=overflight.get("icao24"),
            closest_distance_km=overflight.get("closest_distance_km"),
            closest_altitude_ft=overflight.get("closest_altitude_ft"),
            aircraft_type=overflight.get("aircraft_type"),
        )

        if not self.notify_service:
            return

        parts = self.notify_service.split(".", 1)
        if len(parts) != 2:
            self.log(f"Ungültiger notify_service: {self.notify_service}")
            return
        domain, service = parts
        self.call_service(f"{domain}/{service}", title=title, message=message)

    def _on_email(
        self,
        overflight: dict[str, Any],
        subject: str,
        body: str,
    ) -> None:
        """Deliver sampled complaint email via HA notify (SMTP) when configured."""
        callsign = overflight.get("callsign") or overflight.get("icao24")
        reason = overflight.get("email_reason") or ""
        target = overflight.get("email_delivery") or overflight.get("email_recipient")
        bcc = overflight.get("email_bcc")
        if isinstance(target, str):
            target = [target] if target.strip() else []
        if isinstance(bcc, str):
            bcc = [bcc] if bcc.strip() else []
        if not self.email_notify_service:
            self.log(
                f"E-Mail simuliert (kein email_notify_service): "
                f"{callsign} – {subject}"
            )
        else:
            notify_ref = self.email_notify_service.strip()
            parts = notify_ref.split(".", 1)
            if len(parts) != 2:
                self.log(f"Ungültiger email_notify_service: {notify_ref}")
                return
            domain, service = parts
            # Modern HA SMTP recipients are notify.* entities → notify.send_message.
            # Legacy notify.<service_name> still works for mobile_app_* etc.
            if domain == "notify" and self.entity_exists(notify_ref):
                payload: dict[str, Any] = {
                    "title": subject,
                    "message": body,
                }
                if target:
                    payload["target"] = target
                if bcc:
                    payload.setdefault("data", {})["bcc"] = bcc
                self.call_service("notify/send_message", entity_id=notify_ref, **payload)
            else:
                payload: dict[str, Any] = {"title": subject, "message": body}
                if target:
                    payload["target"] = target
                if bcc:
                    payload.setdefault("data", {})["bcc"] = bcc
                self.call_service(f"{domain}/{service}", **payload)
            intended = overflight.get("email_recipient")
            if isinstance(intended, list):
                intended = ", ".join(str(item) for item in intended if str(item).strip())
            delivery_label = target
            if isinstance(delivery_label, list):
                delivery_label = ", ".join(str(item) for item in delivery_label if str(item).strip())
            bcc_label = bcc
            if isinstance(bcc_label, list):
                bcc_label = ", ".join(str(item) for item in bcc_label if str(item).strip())
            self.log(
                f"E-Mail gesendet via {notify_ref} "
                f"→ {delivery_label or 'default'}"
                + (f" · BCC {bcc_label}" if bcc_label else "")
                + (f" (Inhalt an {intended})" if intended and intended != delivery_label else "")
                + f" ({callsign})"
            )

        self.fire_event(
            self._event_name("email"),
            callsign=callsign,
            icao24=overflight.get("icao24"),
            subject=subject,
            reason=reason,
            slot=overflight.get("email_slot_id"),
            tone=overflight.get("email_tone"),
            recipient=overflight.get("email_recipient"),
            delivery=overflight.get("email_delivery"),
            bcc=overflight.get("email_bcc"),
            email_sent_at=overflight.get("email_sent_at") or self.engine.utc_now_iso(),
        )
        self._publish_email_log()


# Backward-compatible alias for legacy apps.yaml entries.
PoingAir = OverflightMonitor
