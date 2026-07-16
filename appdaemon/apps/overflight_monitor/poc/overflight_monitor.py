"""
Overflight Monitor engine – aircraft overflight detection near an observer location.

Used by the AppDaemon app. Polls adsb.lol, enriches with OpenSky (lazy),
persists via HA storage. Optional email simulation until HA notify/SMTP is wired.
"""

from __future__ import annotations

import json
import math
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
DEFAULT_CONFIG = SCRIPT_DIR / "config.json"
LOCAL_TZ = ZoneInfo("Europe/Berlin")

_log_sink: Any = None
_alert_sink: Any = None


def configure_sinks(
    *,
    log_fn: Any = None,
    alert_fn: Any = None,
    project_dir: Path | None = None,
) -> None:
    """Optional logging/alert hooks for AppDaemon or other hosts."""
    global _log_sink, _alert_sink, PROJECT_DIR
    if log_fn is not None:
        _log_sink = log_fn
    if alert_fn is not None:
        _alert_sink = alert_fn
    if project_dir is not None:
        PROJECT_DIR = project_dir

AIRLINE_NAMES: dict[str, str] = {
    "AEE": "Aegean Airlines",
    "AFR": "Air France",
    "AUA": "Austrian",
    "BAW": "British Airways",
    "CFG": "Condor",
    "CES": "China Eastern",
    "DLH": "Lufthansa",
    "EJU": "easyJet Europe",
    "EWG": "Eurowings",
    "EZY": "easyJet",
    "KLM": "KLM",
    "MEA": "Middle East Airlines",
    "PGT": "Pegasus",
    "QTR": "Qatar Airways",
    "RYR": "Ryanair",
    "SIA": "Singapore Airlines",
    "SXS": "SunExpress",
    "TAP": "TAP Portugal",
    "THY": "Turkish Airlines",
    "UAE": "Emirates",
    "VLG": "Vueling",
}

# ICAO-Typ → (Hersteller, Bezeichnung)
AIRCRAFT_TYPES: dict[str, tuple[str, str]] = {
    "A306": ("Airbus", "A300-600"),
    "A310": ("Airbus", "A310"),
    "A318": ("Airbus", "A318"),
    "A319": ("Airbus", "A319"),
    "A19N": ("Airbus", "A319neo"),
    "A320": ("Airbus", "A320"),
    "A20N": ("Airbus", "A320neo"),
    "A321": ("Airbus", "A321"),
    "A21N": ("Airbus", "A321neo"),
    "A332": ("Airbus", "A330-200"),
    "A333": ("Airbus", "A330-300"),
    "A339": ("Airbus", "A330-900neo"),
    "A359": ("Airbus", "A350-900"),
    "A35K": ("Airbus", "A350-1000"),
    "A388": ("Airbus", "A380-800"),
    "BCS1": ("Airbus", "A220-100"),
    "BCS3": ("Airbus", "A220-300"),
    "B738": ("Boeing", "737-800"),
    "B739": ("Boeing", "737-900"),
    "B38M": ("Boeing", "737 MAX 8"),
    "B39M": ("Boeing", "737 MAX 9"),
    "B752": ("Boeing", "757-200"),
    "B753": ("Boeing", "757-300"),
    "B763": ("Boeing", "767-300"),
    "B764": ("Boeing", "767-400"),
    "B772": ("Boeing", "777-200"),
    "B77L": ("Boeing", "777-200LR"),
    "B77W": ("Boeing", "777-300ER"),
    "B788": ("Boeing", "787-8"),
    "B789": ("Boeing", "787-9"),
    "B78X": ("Boeing", "787-10"),
    "B744": ("Boeing", "747-400"),
    "B748": ("Boeing", "747-8"),
    "E170": ("Embraer", "E170"),
    "E175": ("Embraer", "E175"),
    "E190": ("Embraer", "E190"),
    "E195": ("Embraer", "E195"),
    "E290": ("Embraer", "E190-E2"),
    "E295": ("Embraer", "E195-E2"),
    "E55P": ("Embraer", "Phenom 300"),
    "CRJ2": ("Bombardier", "CRJ-200"),
    "CRJ7": ("Bombardier", "CRJ-700"),
    "CRJ9": ("Bombardier", "CRJ-900"),
    "DH8D": ("De Havilland Canada", "Dash 8-Q400"),
    "AT76": ("ATR", "ATR 72"),
    "AT75": ("ATR", "ATR 72-500"),
    "C25B": ("Cessna", "Citation CJ3+"),
    "C56X": ("Cessna", "Citation Excel"),
    "C68A": ("Cessna", "Citation Latitude"),
    "GLF5": ("Gulfstream", "G550"),
    "GLF6": ("Gulfstream", "G650"),
    "SR22": ("Cirrus", "SR22"),
    "EC35": ("Airbus Helicopters", "H135"),
    "EC45": ("Airbus Helicopters", "H145"),
    "A169": ("Airbus Helicopters", "H160"),
    "R44": ("Robinson", "R44"),
}

LIGHT_AIRCRAFT_CATEGORIES = frozenset({"A1", "A2", "B4", "A7"})
IGNORED_AIRCRAFT_TYPES = frozenset(
    {
        "EC35",
        "EC45",
        "EC55",
        "A169",
        "R44",
        "AS50",
        "B06",
        "SR22",
        "SF25",
        "C25B",
        "C56X",
        "C68A",
        "BE9L",
        "BE20",
        "E55P",
        "ECHO",
        "GLID",
        "DR40",
        "P28A",
        "C172",
        "DA40",
        "DA42",
    }
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(ts: str) -> datetime:
    text = (ts or "").strip()
    if text.endswith("Z"):
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    # Allow +02:00 style timestamps from Home Assistant history.
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def local_now() -> datetime:
    return datetime.now(LOCAL_TZ)


def local_today() -> date:
    return local_now().date()


def period_label_today() -> str:
    now = local_now()
    return f"Heute {now.strftime('%Y-%m-%d')} 00:00–{now.strftime('%H:%M')} (Europe/Berlin)"


def overflight_instant(overflight: dict[str, Any]) -> datetime | None:
    for key in ("overflight_end", "closest_at", "overflight_start", "updated_at", "created_at"):
        raw = overflight.get(key)
        if not raw:
            continue
        try:
            return parse_iso(str(raw))
        except ValueError:
            continue
    return None


def overflight_local_date(overflight: dict[str, Any]) -> date | None:
    instant = overflight_instant(overflight)
    if instant is None:
        return None
    return instant.astimezone(LOCAL_TZ).date()


def empty_store() -> dict[str, Any]:
    return {"active": {}, "candidates": {}, "completed": [], "pending_verification": []}


def filter_overflights_for_day(
    overflights: list[dict[str, Any]],
    day: date | None,
) -> list[dict[str, Any]]:
    if day is None:
        return list(overflights)
    return [o for o in overflights if overflight_local_date(o) == day]


def prune_completed(store: dict[str, Any], *, keep_days: int = 90) -> int:
    """Drop completed overflights older than keep_days (local calendar). Returns removed count."""
    cutoff = local_today() - timedelta(days=max(1, keep_days) - 1)
    completed = store.get("completed", [])
    kept: list[dict[str, Any]] = []
    removed = 0
    for item in completed:
        day = overflight_local_date(item)
        if day is None or day >= cutoff:
            kept.append(item)
        else:
            removed += 1
    store["completed"] = kept
    return removed


def log(msg: str) -> None:
    formatted = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    if _log_sink is not None:
        _log_sink(formatted)
    else:
        print(formatted, flush=True)


class ErrorLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, msg: str) -> None:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(f"[{utc_now_iso()}] {msg}\n")
        log(msg)


def resolve_path(config: dict[str, Any], key: str) -> Path:
    raw = config["paths"][key]
    path = Path(raw)
    if not path.is_absolute():
        path = PROJECT_DIR / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_config(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def load_store(db_path: Path) -> dict[str, Any]:
    if not db_path.exists():
        return empty_store()
    text = db_path.read_text(encoding="utf-8").strip()
    if not text:
        return empty_store()
    store = json.loads(text)
    store.setdefault("active", {})
    store.setdefault("candidates", {})
    store.setdefault("completed", [])
    store.setdefault("pending_verification", [])
    return store


def save_store(db_path: Path, store: dict[str, Any]) -> None:
    db_path.write_text(json.dumps(store, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_ha_storage(path: Path) -> list[dict[str, Any]]:
    """Load completed overflights from a Home Assistant `.storage` JSON file."""
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    data = raw.get("data", raw) if isinstance(raw, dict) else {}
    completed = data.get("completed", [])
    return completed if isinstance(completed, list) else []


def save_ha_storage(path: Path, completed: list[dict[str, Any]]) -> None:
    """Persist completed overflights in Home Assistant `.storage` format."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "minor_version": 1,
        "key": "overflight_monitor_overflights",
        "data": {"completed": completed},
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def http_get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class OpenSkyClient:
    def __init__(
        self,
        client_id: str = "",
        client_secret: str = "",
        error_log: ErrorLog | None = None,
    ) -> None:
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.error_log = error_log
        self._token: str | None = None
        self._token_expires_at = 0.0
        self._rate_limited_until = 0.0
        self.last_fetch_rate_limited = False

    def _log_error(self, msg: str) -> None:
        if self.error_log:
            self.error_log.write(msg)
        else:
            log(msg)

    def clear_fetch_status(self) -> None:
        self.last_fetch_rate_limited = False

    def _ensure_token(self) -> str | None:
        if not self.client_id or not self.client_secret:
            return None
        if self._token and time.time() < self._token_expires_at - 60:
            return self._token
        data = urllib.parse.urlencode(
            {"grant_type": "client_credentials", "client_id": self.client_id, "client_secret": self.client_secret}
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token",
            data=data,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            self._log_error(f"OpenSky OAuth fehlgeschlagen: HTTP {exc.code}")
            return None
        self._token = payload.get("access_token")
        expires_in = int(payload.get("expires_in", 1800))
        self._token_expires_at = time.time() + expires_in
        return self._token

    def get_headers(self) -> dict[str, str]:
        token = self._ensure_token()
        if token:
            return {"Authorization": f"Bearer {token}"}
        return {}

    def fetch_flights_for_aircraft(self, icao24: str, begin: int, end: int) -> list[dict[str, Any]]:
        self.clear_fetch_status()
        if time.time() < self._rate_limited_until:
            self.last_fetch_rate_limited = True
            return []
        query = urllib.parse.urlencode({"icao24": icao24.lower(), "begin": begin, "end": end})
        url = f"https://opensky-network.org/api/flights/aircraft?{query}"
        try:
            result = http_get_json(url, headers=self.get_headers())
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            if exc.code == 429:
                # OpenSky free tier is strict; back off long enough to recover.
                self._rate_limited_until = time.time() + 15 * 60
                self.last_fetch_rate_limited = True
                self._log_error("OpenSky Rate Limit – Route-Abfragen pausiert für 15 min")
                return []
            self._log_error(f"OpenSky Abfrage für {icao24} fehlgeschlagen: HTTP {exc.code}")
            return []
        except urllib.error.URLError as exc:
            self._log_error(f"OpenSky nicht erreichbar: {exc.reason}")
            return []
        return result if isinstance(result, list) else []


def fetch_adsb_aircraft(config: dict[str, Any], error_log: ErrorLog | None = None) -> list[dict[str, Any]]:
    loc = config["location"]
    radius = config["detection"]["radius_km"]
    url = (
        f"https://api.adsb.lol/v2/lat/{loc['latitude']}/lon/{loc['longitude']}/dist/{radius}"
    )
    try:
        payload = http_get_json(url)
    except urllib.error.HTTPError as exc:
        msg = f"adsb.lol Fehler: HTTP {exc.code}"
        if error_log:
            error_log.write(msg)
        else:
            log(msg)
        return []
    except urllib.error.URLError as exc:
        msg = f"adsb.lol nicht erreichbar: {exc.reason}"
        if error_log:
            error_log.write(msg)
        else:
            log(msg)
        return []
    aircraft = payload.get("ac") or payload.get("aircraft") or []
    return aircraft if isinstance(aircraft, list) else []


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    from math import asin, cos, radians, sin, sqrt

    r = 6371.0
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * r * asin(sqrt(a))


def normalize_aircraft(ac: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any] | None:
    icao24 = (ac.get("hex") or "").lower().strip()
    if not icao24:
        return None
    callsign = (ac.get("flight") or "").strip()
    alt = ac.get("alt_baro")
    altitude_ft: int | None
    if isinstance(alt, (int, float)):
        altitude_ft = int(alt)
    else:
        altitude_ft = None
    gs = ac.get("gs")
    speed_kts = float(gs) if isinstance(gs, (int, float)) else None
    dst = ac.get("dst")
    distance_km = float(dst) if isinstance(dst, (int, float)) else None
    lat = ac.get("lat")
    lon = ac.get("lon")
    if distance_km is None and config and isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        loc = config["location"]
        distance_km = haversine_km(loc["latitude"], loc["longitude"], lat, lon)
    baro_rate = ac.get("baro_rate")
    if baro_rate is None:
        baro_rate = ac.get("geom_rate")
    climb_rate_fpm = float(baro_rate) if isinstance(baro_rate, (int, float)) else None
    return {
        "icao24": icao24,
        "callsign": callsign,
        "registration": (ac.get("r") or "").strip(),
        "aircraft_type": (ac.get("t") or "").strip(),
        "category": (ac.get("category") or "").strip(),
        "latitude": lat,
        "longitude": lon,
        "altitude_ft": altitude_ft,
        "speed_kts": speed_kts,
        "distance_km": distance_km,
        "climb_rate_fpm": climb_rate_fpm,
    }


def new_overflight(ac: dict[str, Any]) -> dict[str, Any]:
    now = utc_now_iso()
    return {
        "id": f"{ac['icao24']}-{int(time.time())}",
        "icao24": ac["icao24"],
        "callsign": ac["callsign"],
        "registration": ac["registration"],
        "aircraft_type": ac["aircraft_type"],
        "category": ac["category"],
        "status": "active",
        "overflight_start": now,
        "overflight_end": None,
        "closest_distance_km": ac["distance_km"],
        "closest_altitude_ft": ac["altitude_ft"],
        "closest_speed_kts": ac["speed_kts"],
        "closest_latitude": ac["latitude"],
        "closest_longitude": ac["longitude"],
        "closest_at": now,
        "last_latitude": ac["latitude"],
        "last_longitude": ac["longitude"],
        "last_altitude_ft": ac["altitude_ft"],
        "last_distance_km": ac["distance_km"],
        "last_speed_kts": ac["speed_kts"],
        "last_climb_rate_fpm": ac.get("climb_rate_fpm"),
        "closest_climb_rate_fpm": ac.get("climb_rate_fpm"),
        "departure_icao": None,
        "arrival_icao": None,
        "muc_related": None,
        "muc_source": None,
        "enrichment_status": "pending",
        "enrichment_attempts": 0,
        "last_enrichment_at": None,
        "email_sent": False,
        "email_sent_at": None,
        "triggered_rules": [],
        "created_at": now,
        "updated_at": now,
    }


def update_closest(overflight: dict[str, Any], ac: dict[str, Any]) -> None:
    current_dist = overflight.get("closest_distance_km")
    new_dist = ac.get("distance_km")
    if new_dist is not None and (current_dist is None or new_dist < current_dist):
        overflight["closest_distance_km"] = new_dist
        overflight["closest_altitude_ft"] = ac.get("altitude_ft")
        overflight["closest_speed_kts"] = ac.get("speed_kts")
        overflight["closest_latitude"] = ac.get("latitude")
        overflight["closest_longitude"] = ac.get("longitude")
        overflight["closest_climb_rate_fpm"] = ac.get("climb_rate_fpm")
        overflight["closest_at"] = utc_now_iso()
    # Always keep live map position (separate from closest approach)
    if isinstance(ac.get("latitude"), (int, float)) and isinstance(ac.get("longitude"), (int, float)):
        overflight["last_latitude"] = ac["latitude"]
        overflight["last_longitude"] = ac["longitude"]
        overflight["last_altitude_ft"] = ac.get("altitude_ft")
        overflight["last_distance_km"] = ac.get("distance_km")
        overflight["last_speed_kts"] = ac.get("speed_kts")
        overflight["last_climb_rate_fpm"] = ac.get("climb_rate_fpm")
    overflight["callsign"] = ac.get("callsign") or overflight.get("callsign")
    overflight["registration"] = ac.get("registration") or overflight.get("registration")
    overflight["aircraft_type"] = ac.get("aircraft_type") or overflight.get("aircraft_type")
    overflight["updated_at"] = utc_now_iso()


def recently_completed(store: dict[str, Any], icao24: str, window_minutes: int) -> bool:
    cutoff = time.time() - window_minutes * 60
    for item in store["completed"]:
        if item["icao24"] != icao24:
            continue
        end = item.get("overflight_end")
        if not end:
            continue
        if parse_iso(end).timestamp() >= cutoff:
            if overflight_was_airborne(item):
                return True
    return False


def session_tracked_icaos(store: dict[str, Any]) -> set[str]:
    tracked = set(store["active"])
    tracked.update(store.get("candidates", {}))
    for key in ("completed", "pending_verification"):
        for item in store.get(key, []):
            tracked.add(item["icao24"])
    return tracked


def is_airborne(ac: dict[str, Any]) -> bool:
    alt = ac.get("altitude_ft")
    gs = ac.get("speed_kts")
    climb = ac.get("climb_rate_fpm")
    if isinstance(alt, int) and alt > 300:
        return True
    if isinstance(gs, (int, float)) and gs > 40:
        return True
    if isinstance(climb, (int, float)) and climb > 300:
        return True
    return False


def overflight_was_airborne(overflight: dict[str, Any]) -> bool:
    alt = overflight.get("closest_altitude_ft")
    gs = overflight.get("closest_speed_kts")
    if isinstance(alt, int) and alt > 300:
        return True
    if isinstance(gs, (int, float)) and gs > 40:
        return True
    return False


def overflight_in_radius_and_air(overflight: dict[str, Any], config: dict[str, Any]) -> bool:
    """Echter Überflug: nächste Annäherung im Radius und in Flughöhe."""
    if not overflight_was_airborne(overflight):
        return False
    dist = overflight.get("closest_distance_km")
    radius = config["detection"]["radius_km"]
    if not isinstance(dist, (int, float)):
        return False
    return float(dist) <= float(radius)


def register_overflight_entry(
    icao24: str,
    ac: dict[str, Any],
    store: dict[str, Any],
    config: dict[str, Any],
    opensky: OpenSkyClient,
    label: str = "NEU",
) -> None:
    record = new_overflight(ac)
    if ignore_light_aircraft_enabled(config) and is_light_aircraft(record):
        return
    if muc_filter_enabled(config):
        ensure_muc_classification(record, config)
        if record.get("muc_related") is False:
            log(f"SKIP   {format_trace(record, ac)} (kein MUC-Bezug)")
            return
        if record.get("muc_related") is True:
            store["active"][icao24] = record
            log(f"{label:<6} {format_trace(record, ac)}")
            return
        store.setdefault("candidates", {})[icao24] = record
        log(f"PRÜFE  {format_trace(record, ac)} (Route offen, Lazy-OpenSky)")
        return
    store["active"][icao24] = record
    ensure_muc_classification(record, config)
    log(f"{label:<6} {format_trace(record, ac)}")


def muc_filter_enabled(config: dict[str, Any]) -> bool:
    return bool(config.get("filters", {}).get("only_muc_related", False))


def ignore_light_aircraft_enabled(config: dict[str, Any]) -> bool:
    return bool(config.get("filters", {}).get("ignore_light_aircraft", True))


def is_light_aircraft(record: dict[str, Any]) -> bool:
    category = (record.get("category") or "").strip().upper()
    if category in LIGHT_AIRCRAFT_CATEGORIES:
        return True
    ac_type = (record.get("aircraft_type") or "").strip().upper()
    return ac_type in IGNORED_AIRCRAFT_TYPES


def reference_airport_settings(config: dict[str, Any]) -> dict[str, Any]:
    """Reference airport for route enrichment and directional heuristics."""
    ref = config.get("reference_airport") or {}
    enr = config.get("enrichment") or {}
    icao = (
        ref.get("icao")
        or enr.get("reference_airport_icao")
        or enr.get("muc_airport_icao")
        or ""
    )
    icao = str(icao).strip().upper()
    lat = ref.get("latitude")
    lon = ref.get("longitude")
    name = (ref.get("name") or icao or "Reference airport").strip()
    return {
        "icao": icao,
        "latitude": float(lat) if isinstance(lat, (int, float)) else None,
        "longitude": float(lon) if isinstance(lon, (int, float)) else None,
        "name": name,
    }


def muc_icao(config: dict[str, Any]) -> str:
    """Backward-compatible alias for reference_airport_settings()['icao']."""
    return reference_airport_settings(config)["icao"]


def ref_airport_relation_label(config: dict[str, Any]) -> str:
    ref = reference_airport_settings(config)
    if ref["icao"]:
        return f"{ref['icao']}-Bezug"
    return "Flughafenbezug"


def format_route(overflight: dict[str, Any]) -> str:
    dep = overflight.get("departure_icao") or "?"
    arr = overflight.get("arrival_icao") or "?"
    return f"{dep} → {arr}"


def low_corridor_row(
    overflight: dict[str, Any],
    config: dict[str, Any],
    observer: tuple[float, float],
) -> dict[str, Any]:
    """Structured row for dashboard tables (low corridor overflights)."""
    lat = overflight.get("closest_latitude")
    lon = overflight.get("closest_longitude")
    direction = "?"
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        direction = compass_dir(bearing_deg(*observer, lat, lon))
    rules = evaluate_rules(config, overflight)
    dist = overflight.get("closest_distance_km")
    alt = overflight.get("closest_altitude_ft")
    return {
        "time": format_local_hhmm(overflight),
        "callsign": (overflight.get("callsign") or overflight.get("icao24") or "?").strip(),
        "route": format_route(overflight),
        "distance_km": round(float(dist), 1) if isinstance(dist, (int, float)) else None,
        "altitude_ft": int(alt) if isinstance(alt, int) else None,
        "aircraft_type": overflight.get("aircraft_type") or "-",
        "direction": direction,
        "alert": rules[0] if rules else None,
    }


def format_low_corridor_trace(row: dict[str, Any]) -> str:
    dist_txt = f"{row['distance_km']} km" if row.get("distance_km") is not None else "? km"
    alt_txt = f"{row['altitude_ft']} ft" if row.get("altitude_ft") is not None else "? ft"
    alert = f"  ← {row['alert']}" if row.get("alert") else ""
    return (
        f"{row['time']}  {row['callsign']:8} {row['route']:15} "
        f"{dist_txt:8} {alt_txt:8} {row['aircraft_type']}  {row['direction']}{alert}"
    )


def format_trace(
    overflight: dict[str, Any],
    ac: dict[str, Any] | None = None,
) -> str:
    callsign = (overflight.get("callsign") or overflight.get("icao24") or "?").strip()
    route = format_route(overflight)
    ac_type = overflight.get("aircraft_type") or (ac or {}).get("aircraft_type") or "-"
    if ac is not None:
        distance = ac.get("distance_km")
        altitude = ac.get("altitude_ft")
    else:
        distance = overflight.get("closest_distance_km")
        altitude = overflight.get("closest_altitude_ft")
    dist_txt = f"{distance:.1f} km" if isinstance(distance, (int, float)) else "? km"
    alt_txt = f"{altitude} ft" if altitude is not None else "? ft"
    return f"{callsign:8} {route:15} {dist_txt:8} {alt_txt:8} {ac_type}"


def format_local_hhmm(overflight: dict[str, Any]) -> str:
    """Local clock time (Europe/Berlin) for list displays, e.g. 07:46."""
    instant = overflight_instant(overflight)
    if instant is None:
        return "--:--"
    return instant.astimezone(LOCAL_TZ).strftime("%H:%M")


def format_recent_trace(overflight: dict[str, Any]) -> str:
    """Trace line with leading hh:mm for 'Letzte 5' lists."""
    return f"{format_local_hhmm(overflight)}  {format_trace(overflight)}"


def format_callsign_with_time(overflight: dict[str, Any]) -> str:
    """Short label for tiles/badges: '07:47 DLH07W'."""
    callsign = (overflight.get("callsign") or overflight.get("icao24") or "?").strip()
    return f"{format_local_hhmm(overflight)} {callsign}"


def altitude_sort_key(altitude_ft: int | None) -> float:
    if isinstance(altitude_ft, int):
        return float(altitude_ft)
    return float("inf")


def apply_muc_classification(overflight: dict[str, Any], config: dict[str, Any]) -> None:
    dep = overflight.get("departure_icao")
    arr = overflight.get("arrival_icao")
    muc = muc_icao(config)
    if dep == muc or arr == muc:
        overflight["muc_related"] = True
        if not overflight.get("muc_source"):
            overflight["muc_source"] = "opensky"
    elif dep or arr:
        overflight["muc_related"] = False
        overflight["muc_source"] = overflight.get("muc_source") or "opensky"
    else:
        overflight["muc_related"] = None


def apply_muc_heuristic(overflight: dict[str, Any], config: dict[str, Any]) -> bool:
    """Infer reference-airport relation when OpenSky routes are missing.

    Uses configured reference-airport coordinates. Low/mid-altitude traffic on
    the southern semicircle from the airport (toward the observer) in climb or
    descent is treated as airport-related. Returns True when classification was set.
    """
    if overflight.get("muc_related") is True:
        return False
    if overflight.get("departure_icao") or overflight.get("arrival_icao"):
        apply_muc_classification(overflight, config)
        return overflight.get("muc_related") is not None

    lat = overflight.get("closest_latitude", overflight.get("last_latitude"))
    lon = overflight.get("closest_longitude", overflight.get("last_longitude"))
    alt = overflight.get("closest_altitude_ft", overflight.get("last_altitude_ft"))
    climb = overflight.get("closest_climb_rate_fpm", overflight.get("last_climb_rate_fpm"))
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return False
    if not isinstance(alt, int) or alt < 800 or alt > 16000:
        return False

    ref = reference_airport_settings(config)
    ref_lat = ref.get("latitude")
    ref_lon = ref.get("longitude")
    if not isinstance(ref_lat, (int, float)) or not isinstance(ref_lon, (int, float)):
        return False

    d_ref = haversine_km(ref_lat, ref_lon, lat, lon)
    if d_ref > 42:
        return False

    bearing_from_ref = bearing_deg(ref_lat, ref_lon, lat, lon)
    # Southern semicircle from the reference airport (toward the observer).
    south_of_ref = 100.0 <= bearing_from_ref <= 260.0
    if not south_of_ref:
        return False

    muc = muc_icao(config)
    climbing = isinstance(climb, (int, float)) and climb >= 200
    descending = isinstance(climb, (int, float)) and climb <= -200
    climb_unknown = climb is None or not isinstance(climb, (int, float))

    if climbing or (climb_unknown and alt < 12000):
        overflight["departure_icao"] = muc
        overflight["muc_related"] = True
        overflight["muc_source"] = "heuristic"
        if overflight.get("enrichment_status") not in ("complete",):
            overflight["enrichment_status"] = "heuristic"
        overflight["updated_at"] = utc_now_iso()
        return True

    if descending:
        overflight["arrival_icao"] = muc
        overflight["muc_related"] = True
        overflight["muc_source"] = "heuristic"
        if overflight.get("enrichment_status") not in ("complete",):
            overflight["enrichment_status"] = "heuristic"
        overflight["updated_at"] = utc_now_iso()
        return True

    return False


def ensure_muc_classification(overflight: dict[str, Any], config: dict[str, Any]) -> None:
    """Prefer OpenSky route classification; fall back to geometry near reference airport."""
    if overflight.get("departure_icao") or overflight.get("arrival_icao"):
        apply_muc_classification(overflight, config)
        return
    if overflight.get("muc_related") is True:
        return
    apply_muc_heuristic(overflight, config)


def is_confirmed_muc(overflight: dict[str, Any]) -> bool:
    return overflight.get("muc_related") is True


def should_keep_overflight(overflight: dict[str, Any], config: dict[str, Any]) -> bool:
    if not muc_filter_enabled(config):
        return True
    return is_confirmed_muc(overflight)


def enrich_overflight(overflight: dict[str, Any], config: dict[str, Any], opensky: OpenSkyClient) -> None:
    start = parse_iso(overflight["overflight_start"]).timestamp()
    end_ts = overflight.get("overflight_end")
    end = parse_iso(end_ts).timestamp() if end_ts else time.time()
    begin = int(start - 30 * 60)
    end_query = int(end + 30 * 60)
    flights = opensky.fetch_flights_for_aircraft(overflight["icao24"], begin, end_query)
    if opensky.last_fetch_rate_limited:
        # Still try geometry so MUC counters are not stuck at 0 during rate limits.
        apply_muc_heuristic(overflight, config)
        return

    overflight["enrichment_attempts"] = overflight.get("enrichment_attempts", 0) + 1
    overflight["last_enrichment_at"] = utc_now_iso()

    if not flights:
        overflight["enrichment_status"] = "partial"
        apply_muc_heuristic(overflight, config)
        return

    chosen = flights[0]
    for flight in flights:
        cs = (flight.get("callsign") or "").strip()
        if cs and cs == (overflight.get("callsign") or "").strip():
            chosen = flight
            break

    dep = chosen.get("estDepartureAirport")
    arr = chosen.get("estArrivalAirport")
    overflight["departure_icao"] = dep
    overflight["arrival_icao"] = arr
    apply_muc_classification(overflight, config)

    if dep or arr:
        overflight["enrichment_status"] = "complete"
    else:
        overflight["enrichment_status"] = "partial"
        apply_muc_heuristic(overflight, config)
    overflight["updated_at"] = utc_now_iso()


def rule_matches(rule: dict[str, Any], overflight: dict[str, Any]) -> bool:
    if "distance_km_lt" in rule:
        dist = overflight.get("closest_distance_km")
        if dist is None or dist >= rule["distance_km_lt"]:
            return False
    if "altitude_ft_lt" in rule:
        alt = overflight.get("closest_altitude_ft")
        if alt is None or alt >= rule["altitude_ft_lt"]:
            return False
    if "altitude_ft_gt" in rule:
        alt = overflight.get("closest_altitude_ft")
        if alt is None or alt <= rule["altitude_ft_gt"]:
            return False
    if "speed_kts_lt" in rule:
        speed = overflight.get("closest_speed_kts")
        if speed is None or speed >= rule["speed_kts_lt"]:
            return False
    if "speed_kts_gt" in rule:
        speed = overflight.get("closest_speed_kts")
        if speed is None or speed <= rule["speed_kts_gt"]:
            return False
    if "aircraft_type_in" in rule:
        ac_type = overflight.get("aircraft_type") or ""
        if ac_type not in rule["aircraft_type_in"]:
            return False
    if rule.get("muc_related") is True:
        if overflight.get("muc_related") is not True:
            return False
    return True


def evaluate_rules(config: dict[str, Any], overflight: dict[str, Any]) -> list[str]:
    matched: list[str] = []
    for rule in config.get("alert_rules", []):
        if rule_matches(rule, overflight):
            matched.append(rule.get("name", "Unbenannte Regel"))
    return matched


def format_email(config: dict[str, Any], overflight: dict[str, Any], rules: list[str]) -> str:
    muc = overflight.get("muc_related")
    if muc is True:
        muc_text = "Ja"
    elif muc is False:
        muc_text = "Nein"
    else:
        muc_text = "Unbekannt"
    dep = overflight.get("departure_icao") or "unbekannt"
    arr = overflight.get("arrival_icao") or "unbekannt"
    lines = [
        f"An: {config['email']['recipient']}",
        f"Betreff: Overflight Monitor – Überflug {overflight.get('callsign') or overflight['icao24']}",
        "",
        f"Überflug:        {overflight.get('overflight_start')} – {overflight.get('overflight_end')}",
        f"Nächster Punkt:  {overflight.get('closest_distance_km')} km · "
        f"{overflight.get('closest_altitude_ft')} ft · {overflight.get('closest_speed_kts')} kn",
        f"Zeitpunkt nah:   {overflight.get('closest_at')}",
        f"ICAO24:          {overflight.get('icao24')}",
        f"Callsign:        {overflight.get('callsign') or '-'}",
        f"Typ:             {overflight.get('aircraft_type') or '-'}",
        f"Registration:    {overflight.get('registration') or '-'}",
        f"Abflug:          {dep}",
        f"Ziel:            {arr}",
        f"MUC-bezogen:     {muc_text}",
        f"Anreicherung:    {overflight.get('enrichment_status')}",
        "",
        "Ausgelöste Regeln:",
    ]
    if rules:
        lines.extend(f"  - {name}" for name in rules)
    else:
        lines.append("  - (keine)")
    return "\n".join(lines)


def send_email_poc(config: dict[str, Any], overflight: dict[str, Any], rules: list[str], email_log: Path) -> None:
    body = format_email(config, overflight, rules)
    entry = f"\n{'=' * 72}\n{utc_now_iso()}\n{body}\n"
    with email_log.open("a", encoding="utf-8") as fh:
        fh.write(entry)
    log("E-Mail simuliert → siehe emails.log")
    print(body)
    print("=" * 72, flush=True)


def complete_overflight(overflight: dict[str, Any]) -> dict[str, Any]:
    finished = deepcopy(overflight)
    finished["status"] = "completed"
    finished["overflight_end"] = utc_now_iso()
    finished["updated_at"] = utc_now_iso()
    return finished


def log_alert_rules(config: dict[str, Any], overflight: dict[str, Any], ac: dict[str, Any] | None) -> None:
    rules = evaluate_rules(config, overflight)
    overflight["triggered_rules"] = rules
    if rules:
        log(f"ALERT  {format_trace(overflight, ac)} ({'; '.join(rules)})")
        if _alert_sink is not None:
            _alert_sink(overflight, ac, rules)


def finalize_overflight(
    overflight: dict[str, Any],
    store: dict[str, Any],
    config: dict[str, Any],
    opensky: OpenSkyClient,
    ac: dict[str, Any] | None = None,
    label: str = "ENDE",
) -> None:
    finished = overflight if overflight.get("overflight_end") else complete_overflight(overflight)
    ensure_muc_classification(finished, config)
    if not overflight_was_airborne(finished):
        log(f"SKIP   {format_trace(finished, ac)} (nur Boden, verworfen)")
        return
    if should_keep_overflight(finished, config):
        store["completed"].append(finished)
        log(f"{label:<6} {format_trace(finished, ac)}")
        log_alert_rules(config, finished, ac)
        return
    if muc_filter_enabled(config):
        if finished.get("muc_related") is False:
            log(f"SKIP   {format_trace(finished, ac)} (kein MUC-Bezug)")
            return
        store.setdefault("pending_verification", []).append(finished)
        log(f"WARTE  {format_trace(finished, ac)} (Route offen, Lazy-OpenSky)")
        return
    store["completed"].append(finished)
    log(f"{label:<6} {format_trace(finished, ac)}")
    log_alert_rules(config, finished, ac)


def maybe_enrich_active(
    overflight: dict[str, Any],
    config: dict[str, Any],
    opensky: OpenSkyClient,
) -> bool:
    """Returns True if enrichment was attempted."""
    if overflight.get("enrichment_status") == "complete":
        return False
    last = overflight.get("last_enrichment_at")
    if last:
        elapsed = time.time() - parse_iso(last).timestamp()
        if elapsed < 60:
            return False
    enrich_overflight(overflight, config, opensky)
    return True


def promote_or_discard_candidate(
    icao24: str,
    record: dict[str, Any],
    ac: dict[str, Any],
    store: dict[str, Any],
    config: dict[str, Any],
) -> None:
    muc = record.get("muc_related")
    if muc is True:
        store["active"][icao24] = record
        del store["candidates"][icao24]
        log(f"NEU    {format_trace(record, ac)}")
    elif muc is False:
        del store["candidates"][icao24]
        log(f"SKIP   {format_trace(record, ac)} (kein MUC-Bezug)")
    else:
        update_closest(record, ac)


def process_candidates(
    config: dict[str, Any],
    store: dict[str, Any],
    seen: dict[str, dict[str, Any]],
    opensky: OpenSkyClient,
) -> None:
    gone: list[str] = []
    for icao24, record in list(store.get("candidates", {}).items()):
        if icao24 not in seen:
            gone.append(icao24)
            continue
        ac = seen[icao24]
        update_closest(record, ac)
        ensure_muc_classification(record, config)
        if record.get("muc_related") is True:
            promote_or_discard_candidate(icao24, record, ac, store, config)
            continue
        if record.get("muc_related") is False:
            del store["candidates"][icao24]
            log(f"SKIP   {format_trace(record, ac)} (kein MUC-Bezug)")
            continue
    for icao24 in gone:
        record = store["candidates"].pop(icao24)
        finalize_overflight(record, store, config, opensky, label="ENDE")


def process_detection(
    config: dict[str, Any],
    store: dict[str, Any],
    aircraft: list[dict[str, Any]],
    previous_icaos: set[str] | None,
    opensky: OpenSkyClient,
) -> set[str]:
    dedup_window = config["detection"]["dedup_window_minutes"]
    seen: dict[str, dict[str, Any]] = {}
    for raw in aircraft:
        ac = normalize_aircraft(raw, config)
        if ac is None or ac.get("distance_km") is None:
            continue
        seen[ac["icao24"]] = ac

    current_icaos = set(seen)
    if previous_icaos is None:
        muc_hint = f" · nur {muc_icao(config)}" if muc_filter_enabled(config) else ""
        light_hint = " · ohne Heli/GA" if ignore_light_aircraft_enabled(config) else ""
        log(f"INIT   {len(current_icaos)} Flugzeuge im Radius – warte auf Eintritte{muc_hint}{light_hint}")
        return current_icaos

    active_logs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for icao24, ac in seen.items():
        if ignore_light_aircraft_enabled(config) and is_light_aircraft(ac):
            if icao24 in store["active"]:
                del store["active"][icao24]
            continue
        if icao24 in store["active"]:
            overflight = store["active"][icao24]
            update_closest(overflight, ac)
            active_logs.append((overflight, ac))
            continue
        if icao24 in store.get("candidates", {}):
            continue
        is_new_entry = icao24 not in previous_icaos and is_airborne(ac)
        is_init_catchup = (
            icao24 in previous_icaos
            and icao24 not in session_tracked_icaos(store)
            and is_airborne(ac)
        )
        if is_new_entry or is_init_catchup:
            if recently_completed(store, icao24, dedup_window):
                continue
            label = "NEU+" if is_init_catchup else "NEU"
            register_overflight_entry(icao24, ac, store, config, opensky, label=label)

    for overflight, ac in sorted(active_logs, key=lambda item: altitude_sort_key(item[1].get("altitude_ft"))):
        log(f"AKTIV  {format_trace(overflight, ac)}")

    process_candidates(config, store, seen, opensky)

    finished_ids: list[str] = []
    for icao24, overflight in list(store["active"].items()):
        if icao24 not in seen:
            finalize_overflight(overflight, store, config, opensky, label="ENDE")
            finished_ids.append(icao24)

    for icao24 in finished_ids:
        del store["active"][icao24]

    return current_icaos


def process_enrichment(config: dict[str, Any], store: dict[str, Any], opensky: OpenSkyClient) -> None:
    process_pending_verification(config, store)
    process_lazy_enrichment(config, store, opensky)


def emails_enabled(config: dict[str, Any]) -> bool:
    return bool(config.get("email", {}).get("enabled", False))


def process_emails(config: dict[str, Any], store: dict[str, Any], email_log: Path) -> None:
    if not emails_enabled(config):
        return
    delay_minutes = config["email"]["delay_after_overflight_minutes"]
    now = time.time()
    for overflight in store["completed"]:
        if overflight.get("email_sent"):
            continue
        end = overflight.get("overflight_end")
        if not end:
            continue
        if now < parse_iso(end).timestamp() + delay_minutes * 60:
            continue
        rules = evaluate_rules(config, overflight)
        overflight["triggered_rules"] = rules
        if rules:
            send_email_poc(config, overflight, rules, email_log)
        else:
            log(
                f"KEIN MAIL {overflight.get('callsign') or overflight['icao24']:8} "
                f"(keine Regel ausgelöst)"
            )
        overflight["email_sent"] = True
        overflight["email_sent_at"] = utc_now_iso()
        overflight["updated_at"] = utc_now_iso()


def print_status(config: dict[str, Any], store: dict[str, Any]) -> None:
    stats = collect_statistics(config, store)
    log(
        f"Status: aktiv={stats['active']}, prüfung={stats['candidates']}, "
        f"geloggt_heute={stats['completed_today']}, wartend={stats['pending']}"
    )


def collect_statistics(config: dict[str, Any], store: dict[str, Any]) -> dict[str, Any]:
    completed = store.get("completed", [])
    today = local_today()
    completed_today = [o for o in completed if overflight_local_date(o) == today]
    return {
        "active": len(store.get("active", {})),
        "candidates": len(store.get("candidates", {})),
        "completed": len(completed),
        "completed_today": len(completed_today),
        "pending": len(store.get("pending_verification", [])),
        "muc_filter": muc_filter_enabled(config),
        "muc_icao": muc_icao(config),
        "period": period_label_today(),
        "day": today.isoformat(),
    }


def calibration_settings(config: dict[str, Any]) -> dict[str, float | int]:
    cal = config.get("calibration", {})
    return {
        "corridor_distance_km_lt": cal.get("corridor_distance_km_lt", 8),
        "corridor_altitude_ft_lt": cal.get("corridor_altitude_ft_lt", 10000),
        "loud_distance_km_lt": cal.get("loud_distance_km_lt", 6),
        "loud_altitude_ft_lt": cal.get("loud_altitude_ft_lt", 8000),
        "audible_distance_km_lt": cal.get("audible_distance_km_lt", 6),
        "audible_altitude_ft_lt": cal.get("audible_altitude_ft_lt", 12000),
    }


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    x = math.sin(dlon) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def compass_dir(deg: float) -> str:
    dirs = ["N", "NNO", "NO", "ONO", "O", "OSO", "SO", "SSO", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return dirs[int((deg + 11.25) / 22.5) % 16]


def corridor_sector(deg: float, config: dict[str, Any] | None = None) -> str:
    ref_label = "Ref"
    if config is not None:
        ref = reference_airport_settings(config)
        if ref.get("icao"):
            ref_label = str(ref["icao"])
    if 22.5 <= deg < 67.5:
        return f"NO ({ref_label} / Nordost)"
    if 67.5 <= deg < 112.5:
        return "O (Ost)"
    if 112.5 <= deg < 157.5:
        return "SO (Südost)"
    if 157.5 <= deg < 202.5:
        return "S (Süd)"
    if 202.5 <= deg < 247.5:
        return "SW (Transit)"
    if 247.5 <= deg < 292.5:
        return "W (Transit)"
    if 292.5 <= deg < 337.5:
        return "NW (Transit)"
    return "N (Nord / lokal)"


def near_corridor_distance(overflight: dict[str, Any], config: dict[str, Any]) -> bool:
    """True if airborne/in-radius and within corridor distance (any altitude)."""
    cal = calibration_settings(config)
    if not overflight_in_radius_and_air(overflight, config):
        return False
    dist = overflight.get("closest_distance_km")
    return isinstance(dist, (int, float)) and dist <= cal["corridor_distance_km_lt"]


def in_corridor(overflight: dict[str, Any], config: dict[str, Any]) -> bool:
    cal = calibration_settings(config)
    if not near_corridor_distance(overflight, config):
        return False
    alt = overflight.get("closest_altitude_ft")
    return isinstance(alt, int) and alt < cal["corridor_altitude_ft_lt"]


_LAZY_ENRICHMENT_LAST_RUN: float = 0.0


def enrichment_settings(config: dict[str, Any]) -> dict[str, Any]:
    enr = config.get("enrichment", {})
    return {
        "lazy_interval_minutes": int(enr.get("lazy_interval_minutes", 10)),
        "max_per_cycle": int(enr.get("max_per_cycle", 6)),
        "only_corridor": bool(enr.get("only_corridor", True)),
        "max_attempts": int(enr.get("max_attempts", 4)),
        "retry_after_minutes": int(enr.get("retry_after_minutes", 5)),
        "muc_airport_icao": enr.get("muc_airport_icao", "EDDM"),
    }


def corridor_enrichment_target(overflight: dict[str, Any], config: dict[str, Any]) -> bool:
    """Whether this flight may consume OpenSky credits (corridor-only by default)."""
    settings = enrichment_settings(config)
    if not settings["only_corridor"]:
        return True
    if in_corridor(overflight, config):
        return True
    cal = calibration_settings(config)
    dist = overflight.get("last_distance_km", overflight.get("closest_distance_km"))
    alt = overflight.get("last_altitude_ft", overflight.get("closest_altitude_ft"))
    return (
        isinstance(dist, (int, float))
        and dist <= cal["corridor_distance_km_lt"]
        and isinstance(alt, int)
        and alt < cal["corridor_altitude_ft_lt"]
    )


def needs_opensky_route(overflight: dict[str, Any], config: dict[str, Any]) -> bool:
    if overflight.get("enrichment_status") == "complete":
        return False
    if overflight.get("enrichment_attempts", 0) >= enrichment_settings(config)["max_attempts"]:
        return False
    return True


def process_pending_verification(config: dict[str, Any], store: dict[str, Any]) -> None:
    still_pending: list[dict[str, Any]] = []
    max_attempts = enrichment_settings(config)["max_attempts"]
    for overflight in store.get("pending_verification", []):
        ensure_muc_classification(overflight, config)
        if should_keep_overflight(overflight, config):
            store["completed"].append(overflight)
            log(f"LOG    {format_trace(overflight)} (Route nachgetragen)")
        elif overflight.get("muc_related") is False:
            log(f"SKIP   {format_trace(overflight)} (kein MUC-Bezug)")
        elif overflight.get("enrichment_attempts", 0) < max_attempts:
            still_pending.append(overflight)
        else:
            attempts = overflight.get("enrichment_attempts", 0)
            log(f"SKIP   {format_trace(overflight)} (Route unklar nach {attempts} Versuchen, verworfen)")
    store["pending_verification"] = still_pending


def process_lazy_enrichment(
    config: dict[str, Any],
    store: dict[str, Any],
    opensky: OpenSkyClient,
) -> None:
    """Batch OpenSky route lookup for corridor flights on a fixed interval."""
    global _LAZY_ENRICHMENT_LAST_RUN

    settings = enrichment_settings(config)
    interval = settings["lazy_interval_minutes"] * 60
    now = time.time()
    if _LAZY_ENRICHMENT_LAST_RUN > 0 and now - _LAZY_ENRICHMENT_LAST_RUN < interval:
        return
    if now < opensky._rate_limited_until:
        return

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()

    def consider(overflight: dict[str, Any]) -> None:
        flight_id = str(overflight.get("id") or "")
        if not flight_id or flight_id in seen:
            return
        if not corridor_enrichment_target(overflight, config):
            return
        if not needs_opensky_route(overflight, config):
            return
        seen.add(flight_id)
        candidates.append(overflight)

    for overflight in store.get("active", {}).values():
        consider(overflight)
    for overflight in store.get("candidates", {}).values():
        consider(overflight)
    for overflight in store.get("pending_verification", []):
        consider(overflight)
    for overflight in store.get("completed", []):
        consider(overflight)

    _LAZY_ENRICHMENT_LAST_RUN = now
    if not candidates:
        return

    def sort_key(overflight: dict[str, Any]) -> tuple[float, int]:
        instant = overflight.get("overflight_end") or overflight.get("overflight_start")
        try:
            ts = parse_iso(instant).timestamp() if instant else 0.0
        except (TypeError, ValueError):
            ts = 0.0
        return (-ts, overflight.get("enrichment_attempts", 0))

    candidates.sort(key=sort_key)
    enriched = 0
    for overflight in candidates[: settings["max_per_cycle"]]:
        if time.time() < opensky._rate_limited_until:
            break
        enrich_overflight(overflight, config, opensky)
        enriched += 1
        if overflight.get("departure_icao") or overflight.get("arrival_icao"):
            log(f"ROUTE  {format_trace(overflight)} ({overflight.get('enrichment_status')})")

    if enriched:
        log(
            f"LAZY   OpenSky: {enriched}/{len(candidates)} Korridor-Flüge "
            f"(alle {settings['lazy_interval_minutes']} min, max {settings['max_per_cycle']}/Zyklus)"
        )


def collect_corridor_statistics(
    config: dict[str, Any],
    store: dict[str, Any],
    *,
    day: date | None | str = "today",
) -> dict[str, Any]:
    """Structured corridor/calibration stats (PoC key K / HA dashboard).

    day:
      - \"today\" (default): local calendar day Europe/Berlin 00:00–now
      - date: that local calendar day
      - None / \"all\": entire store
    """
    cal = calibration_settings(config)
    loc = config["location"]
    observer = (loc["latitude"], loc["longitude"])

    period_day: date | None
    if day == "today":
        period_day = local_today()
        period = period_label_today()
    elif day in (None, "all"):
        period_day = None
        period = "Gesamtes Archiv"
    elif isinstance(day, date):
        period_day = day
        if day == local_today():
            period = period_label_today()
        else:
            period = f"{day.isoformat()} 00:00–24:00 (Europe/Berlin)"
    else:
        raise TypeError(f"Unsupported day filter: {day!r}")

    overflights = filter_overflights_for_day(
        [o for o in iter_store_overflights(store) if overflight_was_airborne(o)],
        period_day,
    )
    for overflight in overflights:
        ensure_muc_classification(overflight, config)
    near = [o for o in overflights if near_corridor_distance(o, config)]
    corridor = [o for o in near if in_corridor(o, config)]
    loud = [
        o
        for o in overflights
        if isinstance(o.get("closest_distance_km"), (int, float))
        and isinstance(o.get("closest_altitude_ft"), int)
        and o["closest_distance_km"] <= cal["loud_distance_km_lt"]
        and o["closest_altitude_ft"] < cal["loud_altitude_ft_lt"]
    ]
    audible = [
        o
        for o in overflights
        if isinstance(o.get("closest_distance_km"), (int, float))
        and isinstance(o.get("closest_altitude_ft"), int)
        and o["closest_distance_km"] <= cal["audible_distance_km_lt"]
        and o["closest_altitude_ft"] < cal["audible_altitude_ft_lt"]
    ]
    muc_corridor = [
        o
        for o in corridor
        if o.get("departure_icao") == muc_icao(config) or o.get("muc_related") is True
    ]

    alts = [o["closest_altitude_ft"] for o in corridor if isinstance(o.get("closest_altitude_ft"), int)]
    dists = [
        float(o["closest_distance_km"])
        for o in corridor
        if isinstance(o.get("closest_distance_km"), (int, float))
    ]

    corridor_alt = int(cal["corridor_altitude_ft_lt"])
    bands = [
        (0, 5000, "0–5.000 ft"),
        (5000, 8000, "5–8.000 ft"),
        (8000, corridor_alt, f"8–{corridor_alt} ft"),
        (corridor_alt, None, f"> {corridor_alt} ft"),
    ]
    # Bands use near-distance flights so "> 10.000 ft" is visible alongside low corridor.
    altitude_bands: list[dict[str, Any]] = []
    for lo, hi, label in bands:
        count = 0
        for o in near:
            alt = o.get("closest_altitude_ft")
            if not isinstance(alt, int):
                continue
            if hi is None:
                if alt >= lo:
                    count += 1
            elif lo <= alt < hi:
                count += 1
        altitude_bands.append({"label": label, "count": count})

    sectors: Counter[str] = Counter()
    for overflight in corridor:
        lat = overflight.get("closest_latitude")
        lon = overflight.get("closest_longitude")
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
            sectors[corridor_sector(bearing_deg(*observer, lat, lon), config)] += 1
    sector_rows = [{"label": name, "count": count} for name, count in sectors.most_common()]

    alert_rules = []
    for rule in config.get("alert_rules", []):
        matched = sum(1 for o in overflights if rule_matches(rule, o))
        alert_rules.append({"name": rule.get("name", "?"), "hits": matched})

    low_list: list[str] = []
    low_rows: list[dict[str, Any]] = []
    for overflight in sorted(
        corridor,
        key=lambda o: (
            o.get("closest_altitude_ft") if isinstance(o.get("closest_altitude_ft"), int) else 99999,
            o.get("closest_distance_km") if isinstance(o.get("closest_distance_km"), (int, float)) else 99,
        ),
    ):
        row = low_corridor_row(overflight, config, observer)
        low_rows.append(row)
        low_list.append(format_low_corridor_trace(row))

    return {
        "period": period,
        "day": period_day.isoformat() if period_day else None,
        "thresholds": {
            "corridor_distance_km_lt": cal["corridor_distance_km_lt"],
            "corridor_altitude_ft_lt": cal["corridor_altitude_ft_lt"],
            "loud_distance_km_lt": cal["loud_distance_km_lt"],
            "loud_altitude_ft_lt": cal["loud_altitude_ft_lt"],
            "audible_distance_km_lt": cal["audible_distance_km_lt"],
            "audible_altitude_ft_lt": cal["audible_altitude_ft_lt"],
        },
        "airborne_total": len(overflights),
        "corridor_total": len(corridor),
        "corridor_muc": len(muc_corridor),
        "loud_total": len(loud),
        "audible_total": len(audible),
        "corridor_alt_min_ft": min(alts) if alts else None,
        "corridor_alt_median_ft": int(statistics.median(alts)) if alts else None,
        "corridor_alt_max_ft": max(alts) if alts else None,
        "corridor_dist_min_km": round(min(dists), 1) if dists else None,
        "corridor_dist_median_km": round(float(statistics.median(dists)), 1) if dists else None,
        "corridor_dist_max_km": round(max(dists), 1) if dists else None,
        "altitude_bands": altitude_bands,
        "sectors": sector_rows,
        "alert_rules": alert_rules,
        "low_corridor_rows": low_rows,
        "low_corridor_traces": low_list,
        "low_corridor_more": max(0, len(corridor) - len(low_rows)),
    }


def collect_daily_trend(
    config: dict[str, Any],
    store: dict[str, Any],
    *,
    days: int = 30,
) -> dict[str, Any]:
    """Per-day corridor counts for the last N local calendar days."""
    days = max(1, min(int(days), 90))
    today = local_today()
    rows: list[dict[str, Any]] = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        stats = collect_corridor_statistics(config, store, day=day)
        completed = sum(1 for o in store.get("completed", []) if overflight_local_date(o) == day)
        rows.append(
            {
                "day": day.isoformat(),
                "label": day.strftime("%a %d.%m."),
                "completed": completed,
                "corridor": stats["corridor_total"],
                "loud": stats["loud_total"],
                "audible": stats["audible_total"],
                "muc": stats["corridor_muc"],
            }
        )

    def _sum(key: str, window: int) -> int:
        return sum(int(r[key]) for r in rows[-window:])

    return {
        "days": rows,
        "days_7": rows[-7:],
        "days_30": rows,
        "sum_7": {
            "completed": _sum("completed", 7),
            "corridor": _sum("corridor", 7),
            "loud": _sum("loud", 7),
            "audible": _sum("audible", 7),
        },
        "sum_30": {
            "completed": _sum("completed", 30),
            "corridor": _sum("corridor", 30),
            "loud": _sum("loud", 30),
            "audible": _sum("audible", 30),
        },
        "lines_7": [
            f"{r['label']}: korridor={r['corridor']} laut={r['loud']} geloggt={r['completed']}"
            for r in rows[-7:]
        ],
        "lines_30": [
            f"{r['day']}: korridor={r['corridor']} laut={r['loud']} geloggt={r['completed']}"
            for r in rows
        ],
    }


def run_once(
    config: dict[str, Any],
    store: dict[str, Any],
    opensky: OpenSkyClient,
    email_log: Path,
    error_log: ErrorLog,
    previous_icaos: set[str] | None,
) -> set[str]:
    aircraft = fetch_adsb_aircraft(config, error_log)
    log(f"POLL   adsb.lol → {len(aircraft)} Flugzeuge im Radius")
    current_icaos = process_detection(config, store, aircraft, previous_icaos, opensky)
    process_enrichment(config, store, opensky)
    process_emails(config, store, email_log)
    print_status(config, store)
    return current_icaos


def merge_config(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(value)
        else:
            merged[key] = value
    return merged


class OverflightMonitorRunner:
    """Headless poll loop for AppDaemon and other non-interactive hosts."""

    def __init__(
        self,
        config_path: Path,
        *,
        project_dir: Path | None = None,
        config_overrides: dict[str, Any] | None = None,
        persist: str = "file",
    ) -> None:
        if project_dir is not None:
            configure_sinks(project_dir=project_dir)
        self.config_path = config_path
        self.config = load_config(config_path)
        if config_overrides:
            self.config = merge_config(self.config, config_overrides)
        self.persist = persist  # file | ha
        self.db_path = resolve_path(self.config, "database")
        self.email_log = resolve_path(self.config, "email_log")
        self.error_log_path = resolve_path(self.config, "error_log")
        self.error_log = ErrorLog(self.error_log_path)
        self.store = load_store(self.db_path) if self.persist == "file" else empty_store()
        self._new_completed: list[dict[str, Any]] = []
        opensky_cfg = self.config.get("opensky", {})
        self.opensky = OpenSkyClient(
            opensky_cfg.get("client_id", ""),
            opensky_cfg.get("client_secret", ""),
            error_log=self.error_log,
        )
        self.previous_icaos: set[str] | None = None

    def load_completed(self, completed: list[dict[str, Any]]) -> None:
        """Hydrate completed overflights (HA archive / migration)."""
        self.store["completed"] = list(completed)
        prune_completed(self.store, keep_days=90)

    def poll(self) -> dict[str, Any]:
        before_ids = {item.get("id") for item in self.store.get("completed", [])}
        try:
            self.previous_icaos = run_once(
                self.config,
                self.store,
                self.opensky,
                self.email_log,
                self.error_log,
                self.previous_icaos,
            )
        except Exception as exc:
            self.error_log.write(f"Unerwarteter Fehler im Poll-Zyklus: {exc}")
        self._new_completed = [
            item
            for item in self.store.get("completed", [])
            if item.get("id") not in before_ids
        ]
        if self.persist == "file":
            save_store(self.db_path, self.store)
        return collect_statistics(self.config, self.store)

    def consume_new_completed(self) -> list[dict[str, Any]]:
        items = self._new_completed
        self._new_completed = []
        return items

    def active_overflights(self) -> list[dict[str, Any]]:
        return list(self.store.get("active", {}).values())

    def last_completed(self) -> dict[str, Any] | None:
        completed = self.store.get("completed", [])
        return completed[-1] if completed else None

    def corridor_statistics(self, *, day: date | None | str = "today") -> dict[str, Any]:
        return collect_corridor_statistics(self.config, self.store, day=day)

    def daily_trend(self, *, days: int = 30) -> dict[str, Any]:
        return collect_daily_trend(self.config, self.store, days=days)


# Backward-compatible alias for existing AppDaemon deployments.
PoingAirRunner = OverflightMonitorRunner


