"""
Overflight Monitor engine – aircraft overflight detection near an observer location.

Used by the AppDaemon app. Polls adsb.lol, enriches with OpenSky (lazy),
persists via HA storage. Optional email delivery supports a dry-run mode.
"""

from __future__ import annotations

import importlib.util
import hashlib
import json
import math
import os
import random
import re
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
DEFAULT_CONFIG = SCRIPT_DIR / "config.site.json"
LOCAL_TZ = ZoneInfo("Europe/Berlin")

_log_sink: Any = None
_alert_sink: Any = None
_state_sink: Any = None

EmailPolicyCode = Literal[
    "allow",
    "disabled",
    "switch_off",
    "switch_unavailable",
    "misconfigured",
]

ExternalEmailPolicyCode = Literal[
    "external_allow",
    "dry_run",
    "external_switch_off",
    "external_switch_unavailable",
    "external_misconfigured",
]


@dataclass(frozen=True)
class EmailPolicyDecision:
    allowed: bool
    code: EmailPolicyCode
    terminal: bool
    detail: str = ""


@dataclass(frozen=True)
class ExternalEmailPolicyDecision:
    external_allowed: bool
    code: ExternalEmailPolicyCode
    detail: str = ""


PresencePolicyCode = Literal[
    "allow",
    "not_home",
    "not_away",
    "unavailable",
    "misconfigured",
]


@dataclass(frozen=True)
class PresencePolicyDecision:
    """home_only / away_only gate. ``terminal`` means do not retry."""

    allowed: bool
    code: PresencePolicyCode
    terminal: bool
    detail: str = ""


@dataclass(frozen=True)
class EmailSlotDecision:
    """Outcome of slot / quota / text selection for one overflight."""

    action: Literal["send", "skip", "defer"]
    reason: str = ""
    slot_id: str | None = None
    tone: str | None = None
    template_id: str | None = None
    subject: str | None = None
    body: str | None = None
    altitude_tier: str | None = None


AircraftClassificationCode = Literal[
    "allowed_airliner",
    "allowed_business_jet",
    "excluded_light_aircraft",
    "excluded_helicopter",
    "excluded_glider",
    "excluded_military",
    "unknown",
]


@dataclass(frozen=True)
class AircraftClassificationDecision:
    code: AircraftClassificationCode
    email_allowed: bool
    reason: str
    rule_version: str


AdsbFetchStatus = Literal["success", "error"]


@dataclass(frozen=True)
class AdsbFetchResult:
    status: AdsbFetchStatus
    aircraft: list[dict[str, Any]]
    error_code: str | None = None
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "success"


def _load_app_class() -> type[Any]:
    """Expose the AppDaemon app class from the package entry point."""
    root_path = Path(__file__).resolve().parents[1] / "overflight_monitor.py"
    spec = importlib.util.spec_from_file_location("overflight_monitor_app", root_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Overflight Monitor app konnte nicht geladen werden: {root_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    if not hasattr(module, "OverflightMonitor"):
        raise ImportError(f"Overflight Monitor app exportiert keine Klasse: {root_path}")
    return module.OverflightMonitor


OverflightMonitor = _load_app_class()


def configure_sinks(
    *,
    log_fn: Any = None,
    alert_fn: Any = None,
    state_fn: Any = None,
    project_dir: Path | None = None,
) -> None:
    """Optional host hooks for logging, alerts and Home Assistant state."""
    global _log_sink, _alert_sink, _state_sink, PROJECT_DIR
    if log_fn is not None:
        _log_sink = log_fn
    if alert_fn is not None:
        _alert_sink = alert_fn
    if state_fn is not None:
        _state_sink = state_fn
    if project_dir is not None:
        PROJECT_DIR = project_dir


def evaluate_email_policy(
    config: dict[str, Any],
    *,
    state_getter: Any = None,
) -> EmailPolicyDecision:
    """Master/kill gate: only an explicit ``on`` on the kill-switch helper allows mail."""
    email_cfg = config.get("email")
    if not isinstance(email_cfg, dict):
        return EmailPolicyDecision(False, "misconfigured", True, "email config missing")
    if email_cfg.get("enabled") is not True:
        return EmailPolicyDecision(False, "disabled", True)

    entity_id = str(email_cfg.get("kill_switch_entity") or "").strip()
    if not entity_id:
        return EmailPolicyDecision(
            False,
            "misconfigured",
            True,
            "email.kill_switch_entity missing",
        )
    if not entity_id.startswith("input_boolean."):
        return EmailPolicyDecision(
            False,
            "misconfigured",
            True,
            "email.kill_switch_entity must be an input_boolean",
        )

    getter = state_getter if state_getter is not None else _state_sink
    if getter is None:
        return EmailPolicyDecision(
            False,
            "switch_unavailable",
            False,
            "state getter missing",
        )
    try:
        raw_state = getter(entity_id)
    except Exception as exc:  # noqa: BLE001
        return EmailPolicyDecision(
            False,
            "switch_unavailable",
            False,
            f"state read failed:{type(exc).__name__}",
        )

    state = str(raw_state or "").strip().lower()
    if state == "on":
        return EmailPolicyDecision(True, "allow", False)
    if state == "off":
        return EmailPolicyDecision(False, "switch_off", True)
    return EmailPolicyDecision(
        False,
        "switch_unavailable",
        False,
        f"unexpected state:{state or 'empty'}",
    )


InternalEmailPolicyCode = Literal[
    "internal_allow",
    "internal_switch_off",
    "internal_switch_unavailable",
    "internal_misconfigured",
]


@dataclass(frozen=True)
class InternalEmailPolicyDecision:
    internal_allowed: bool
    code: InternalEmailPolicyCode
    detail: str = ""


def _internal_helper_entity(config: dict[str, Any]) -> str:
    email_cfg = _email_cfg(config)
    internal_cfg = _email_internal_config(config)
    return str(
        email_cfg.get("internal_communication_entity")
        or internal_cfg.get("entity")
        or email_cfg.get("dry_run_entity")
        or ""
    ).strip()


def _email_internal_config(config: dict[str, Any]) -> dict[str, Any]:
    """Internal recipient block. Prefers ``email.internal``, falls back to legacy ``dry_run``."""
    email_cfg = _email_cfg(config)
    internal = email_cfg.get("internal")
    if isinstance(internal, dict):
        return internal
    return _email_dry_run_config(config)


def evaluate_internal_email_policy(
    config: dict[str, Any],
    *,
    state_getter: Any = None,
) -> InternalEmailPolicyDecision:
    """Independent internal channel: helper ``on`` enables mail to internal recipients."""
    email_cfg = config.get("email")
    if not isinstance(email_cfg, dict):
        return InternalEmailPolicyDecision(
            False,
            "internal_misconfigured",
            "email config missing",
        )

    entity_id = _internal_helper_entity(config)
    if not entity_id or not entity_id.startswith("input_boolean."):
        return InternalEmailPolicyDecision(
            False,
            "internal_misconfigured",
            "email.internal_communication_entity / dry_run.entity must be an input_boolean",
        )

    getter = state_getter if state_getter is not None else _state_sink
    if getter is None:
        return InternalEmailPolicyDecision(
            False,
            "internal_switch_unavailable",
            "state getter missing",
        )
    try:
        raw_state = getter(entity_id)
    except Exception as exc:  # noqa: BLE001
        return InternalEmailPolicyDecision(
            False,
            "internal_switch_unavailable",
            f"state read failed:{type(exc).__name__}",
        )

    state = str(raw_state or "").strip().lower()
    if state == "on":
        return InternalEmailPolicyDecision(True, "internal_allow")
    if state == "off":
        return InternalEmailPolicyDecision(False, "internal_switch_off")
    return InternalEmailPolicyDecision(
        False,
        "internal_switch_unavailable",
        f"unexpected state:{state or 'empty'}",
    )


def evaluate_dry_run_helper(
    config: dict[str, Any],
    *,
    state_getter: Any = None,
) -> tuple[bool, str]:
    """Legacy helper: True means the internal channel is active (not a dry-run floor).

    Kept for older call sites / dashboard attributes. Prefer
    ``evaluate_internal_email_policy``.
    """
    decision = evaluate_internal_email_policy(config, state_getter=state_getter)
    if decision.internal_allowed:
        return True, "on"
    if decision.code == "internal_switch_off":
        return False, "off"
    return False, decision.detail or decision.code


def evaluate_external_email_policy(
    config: dict[str, Any],
    *,
    state_getter: Any = None,
) -> ExternalEmailPolicyDecision:
    """Independent external channel: helper ``on`` enables mail to authority recipients."""
    email_cfg = config.get("email")
    if not isinstance(email_cfg, dict):
        return ExternalEmailPolicyDecision(
            False,
            "external_misconfigured",
            "email config missing",
        )

    entity_id = str(
        email_cfg.get("external_communication_entity") or ""
    ).strip()
    if not entity_id or not entity_id.startswith("input_boolean."):
        return ExternalEmailPolicyDecision(
            False,
            "external_misconfigured",
            "email.external_communication_entity must be an input_boolean",
        )

    getter = state_getter if state_getter is not None else _state_sink
    if getter is None:
        return ExternalEmailPolicyDecision(
            False,
            "external_switch_unavailable",
            "state getter missing",
        )
    try:
        raw_state = getter(entity_id)
    except Exception as exc:  # noqa: BLE001
        return ExternalEmailPolicyDecision(
            False,
            "external_switch_unavailable",
            f"state read failed:{type(exc).__name__}",
        )

    state = str(raw_state or "").strip().lower()
    if state == "on":
        return ExternalEmailPolicyDecision(True, "external_allow")
    if state == "off":
        return ExternalEmailPolicyDecision(False, "external_switch_off")
    return ExternalEmailPolicyDecision(
        False,
        "external_switch_unavailable",
        f"unexpected state:{state or 'empty'}",
    )


_email_texts_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _email_cfg(config: dict[str, Any]) -> dict[str, Any]:
    email_cfg = config.get("email")
    return email_cfg if isinstance(email_cfg, dict) else {}


def _email_presence_config(config: dict[str, Any]) -> dict[str, Any]:
    presence = _email_cfg(config).get("presence")
    return presence if isinstance(presence, dict) else {}


def _email_sampling_config(config: dict[str, Any]) -> dict[str, Any]:
    sampling = _email_cfg(config).get("sampling")
    return sampling if isinstance(sampling, dict) else {}


def _email_altitude_policy(config: dict[str, Any]) -> dict[str, Any]:
    """Legacy altitude-tier block; kept for sample-quota fallback keys."""
    policy = _email_cfg(config).get("altitude_policy")
    return policy if isinstance(policy, dict) else {}


def sample_quota_settings(config: dict[str, Any]) -> dict[str, Any]:
    """Hourly distributed quota for ``email_action: sample`` rules."""
    sampling = _email_sampling_config(config)
    policy = _email_altitude_policy(config)
    try:
        max_per_hour = int(
            sampling.get("max_per_hour", policy.get("max_per_hour", 4))
        )
    except (TypeError, ValueError):
        max_per_hour = 4
    try:
        distribute_minutes = int(
            sampling.get(
                "distribute_minutes",
                policy.get("distribute_minutes", 15),
            )
        )
    except (TypeError, ValueError):
        distribute_minutes = 15
    if distribute_minutes <= 0:
        distribute_minutes = 15
    try:
        probability = float(
            sampling.get("probability", policy.get("probability", 1.0))
        )
    except (TypeError, ValueError):
        probability = 1.0
    return {
        "max_per_hour": max(0, max_per_hour),
        "distribute_minutes": distribute_minutes,
        "probability": max(0.0, min(1.0, probability)),
    }


# Backward-compatible aliases used by older tests / call sites.
def altitude_policy_settings(config: dict[str, Any]) -> dict[str, Any]:
    settings = sample_quota_settings(config)
    policy = _email_altitude_policy(config)
    try:
        always_below = int(policy.get("always_below_ft", 7000))
    except (TypeError, ValueError):
        always_below = 7000
    try:
        sample_max = int(policy.get("sample_max_ft", 9000))
    except (TypeError, ValueError):
        sample_max = 9000
    always_below = max(0, always_below)
    sample_max = max(0, sample_max)
    # Misconfig: empty sample band (always_below > sample_max) — clamp so
    # sample_max >= always_below (band may shrink to a single foot).
    if always_below > sample_max:
        log(
            "email.altitude_policy: always_below_ft "
            f"({always_below}) > sample_max_ft ({sample_max}) — "
            f"sample_max_ft auf {always_below} angehoben"
        )
        sample_max = always_below
    return {
        **settings,
        "always_below_ft": always_below,
        "sample_max_ft": sample_max,
    }


def altitude_policy_enabled(config: dict[str, Any]) -> bool:
    """True when rule email_action policy or legacy altitude_policy is active."""
    for rule in config.get("alert_rules", []):
        if isinstance(rule, dict) and rule.get("email_action"):
            return True
    policy = _email_altitude_policy(config)
    if "enabled" in policy:
        return bool(policy.get("enabled"))
    return policy.get("always_below_ft") is not None or policy.get("sample_max_ft") is not None


def _normalize_email_action(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip().lower()
    if text in {"always", "immer", "force"}:
        return "always"
    if text in {"sample", "random", "zufall", "sampling"}:
        return "sample"
    if text in {"never", "none", "keine", "off", "skip"}:
        return "never"
    return None


def rule_email_action(rule: dict[str, Any]) -> str | None:
    return _normalize_email_action(
        rule.get("email_action") or rule.get("email_policy")
    )


def resolve_email_disposition(
    config: dict[str, Any],
    rules: list[str],
) -> str:
    """Combine matched rules into ``always`` | ``sample`` | ``never``.

    Priority: always > never > sample. Rules without ``email_action`` are
    ignored for disposition (alerts still fire). If no rule carries an action,
    fall back to legacy altitude_policy when enabled, else ``sample``.
    """
    rule_defs = {
        rule.get("name"): rule
        for rule in config.get("alert_rules", [])
        if isinstance(rule, dict) and rule.get("name")
    }
    actions: list[str] = []
    for name in rules:
        rule = rule_defs.get(name)
        if not isinstance(rule, dict):
            continue
        action = rule_email_action(rule)
        if action:
            actions.append(action)
    if "always" in actions:
        return "always"
    if "never" in actions:
        return "never"
    if "sample" in actions:
        return "sample"

    # Legacy altitude band fallback when no rule actions configured.
    policy = _email_altitude_policy(config)
    if policy.get("enabled") is False:
        return "sample"
    if policy.get("enabled") or policy.get("always_below_ft") is not None:
        return "sample"
    return "sample"


def classify_email_altitude_tier(
    overflight: dict[str, Any],
    config: dict[str, Any],
) -> str:
    """Legacy helper: map altitude bands when rule actions are absent."""
    settings = altitude_policy_settings(config)
    alt = overflight.get("closest_altitude_ft")
    if isinstance(alt, bool) or not isinstance(alt, (int, float)):
        return "unknown"
    alt_i = int(alt)
    if alt_i < settings["always_below_ft"]:
        return "always"
    if alt_i <= settings["sample_max_ft"]:
        return "sample"
    return "high"


def _email_slots(config: dict[str, Any]) -> list[dict[str, Any]]:
    slots = _email_cfg(config).get("slots")
    if not isinstance(slots, list):
        return []
    return [slot for slot in slots if isinstance(slot, dict)]


def evaluate_presence_policy(
    config: dict[str, Any],
    *,
    state_getter: Any = None,
) -> PresencePolicyDecision:
    """Gate mail on observer presence. ``always`` (default) never blocks."""
    presence = _email_presence_config(config)
    mode = str(presence.get("mode") or "always").strip().lower()
    if mode in ("", "always", "off", "disabled"):
        return PresencePolicyDecision(True, "allow", False, "mode=always")

    if mode not in ("home_only", "away_only"):
        return PresencePolicyDecision(
            False,
            "misconfigured",
            True,
            f"unknown presence mode:{mode}",
        )

    entity_id = str(presence.get("entity") or "").strip()
    if not entity_id:
        return PresencePolicyDecision(
            False,
            "misconfigured",
            True,
            "email.presence.entity missing",
        )

    home_states_raw = presence.get("home_states") or ["home"]
    if isinstance(home_states_raw, str):
        home_states = {home_states_raw.strip().lower()}
    else:
        home_states = {
            str(item).strip().lower()
            for item in home_states_raw
            if str(item).strip()
        }
    if not home_states:
        home_states = {"home"}

    getter = state_getter if state_getter is not None else _state_sink
    if getter is None:
        return PresencePolicyDecision(
            False,
            "unavailable",
            False,
            "state getter missing",
        )
    try:
        raw_state = getter(entity_id)
    except Exception as exc:  # noqa: BLE001
        return PresencePolicyDecision(
            False,
            "unavailable",
            False,
            f"state read failed:{type(exc).__name__}",
        )

    state = str(raw_state or "").strip().lower()
    if not state or state in ("unknown", "unavailable", "none"):
        return PresencePolicyDecision(
            False,
            "unavailable",
            False,
            f"unexpected state:{state or 'empty'}",
        )

    is_home = state in home_states
    if mode == "home_only":
        if is_home:
            return PresencePolicyDecision(True, "allow", False, state)
        return PresencePolicyDecision(False, "not_home", False, state)
    # away_only
    if not is_home:
        return PresencePolicyDecision(True, "allow", False, state)
    return PresencePolicyDecision(False, "not_away", False, state)


def resolve_email_texts_path(config: dict[str, Any]) -> Path | None:
    raw = str(_email_cfg(config).get("texts_file") or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if path.is_absolute():
        return path if path.is_file() else None
    candidates = (
        SCRIPT_DIR / path,
        PROJECT_DIR / path,
        PROJECT_DIR / "engine" / path,
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def load_email_texts(config: dict[str, Any]) -> dict[str, Any]:
    path = resolve_email_texts_path(config)
    if path is None:
        return {}
    key = str(path)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    cached = _email_texts_cache.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    _email_texts_cache[key] = (mtime, payload)
    return payload


def find_email_slot(
    config: dict[str, Any],
    when: datetime,
) -> dict[str, Any] | None:
    hour = when.astimezone(LOCAL_TZ).hour
    for slot in _email_slots(config):
        try:
            start = int(slot.get("start_hour", 0))
            end = int(slot.get("end_hour", 24))
        except (TypeError, ValueError):
            continue
        if start == end:
            continue
        if start < end:
            if start <= hour < end:
                return slot
        else:
            # overnight window, e.g. 21–6
            if hour >= start or hour < end:
                return slot
    return None


def slot_max_emails_per_day(slot: dict[str, Any], config: dict[str, Any]) -> int:
    if slot.get("max_emails_per_day") is not None:
        try:
            return max(0, int(slot["max_emails_per_day"]))
        except (TypeError, ValueError):
            pass
    sampling = _email_sampling_config(config)
    try:
        return max(0, int(sampling.get("max_per_slot_per_day", 3)))
    except (TypeError, ValueError):
        return 3


def emails_sent_in_slot_today(
    store: dict[str, Any],
    slot_id: str,
    day: date | None = None,
) -> int:
    """Count successfully selected mails for ``slot_id`` on the local day."""
    target_day = day or local_today()
    count = 0
    for item in store.get("completed", []):
        if not _is_successful_auto_mail(item):
            continue
        if str(item.get("email_slot_id") or "") != slot_id:
            continue
        if overflight_local_date(item) == target_day:
            count += 1
    return count


def _stable_bounded_int(material: str, minimum: int, maximum: int) -> int:
    if maximum <= minimum:
        return minimum
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    return minimum + int.from_bytes(digest[:8], "big") % (maximum - minimum + 1)


def slot_daily_target(slot: dict[str, Any], config: dict[str, Any], day: date) -> int:
    """Stable pseudo-random daily target for one slot.

    Stability across restarts is important: a restart must not redraw a quota
    after mails have already been selected for the day.
    """
    maximum = slot_max_emails_per_day(slot, config)
    try:
        minimum = int(slot.get("min_emails_per_day", maximum))
    except (TypeError, ValueError):
        minimum = maximum
    minimum = max(0, min(minimum, maximum))
    sampling = _email_sampling_config(config)
    seed = str(sampling.get("selection_seed") or "overflight-monitor")
    slot_id = str(slot.get("id") or "default")
    return _stable_bounded_int(f"{seed}|target|{day.isoformat()}|{slot_id}", minimum, maximum)


def resolve_sample_probability(
    config: dict[str, Any],
    rules: list[str],
) -> float:
    """Return the strongest matching sample-rule probability."""
    settings = sample_quota_settings(config)
    probabilities: list[float] = []
    matched = set(rules)
    for rule in config.get("alert_rules", []):
        if not isinstance(rule, dict) or rule.get("name") not in matched:
            continue
        if rule_email_action(rule) != "sample":
            continue
        raw = rule.get("email_probability")
        if raw is None:
            continue
        try:
            probabilities.append(max(0.0, min(1.0, float(raw))))
        except (TypeError, ValueError):
            continue
    return max(probabilities, default=float(settings["probability"]))


def sample_minimum_gap_minutes(
    config: dict[str, Any],
    overflight: dict[str, Any],
    slot_id: str,
) -> int:
    sampling = _email_sampling_config(config)
    try:
        minimum = max(0, int(sampling.get("minimum_gap_minutes_min", 20)))
        maximum = max(minimum, int(sampling.get("minimum_gap_minutes_max", 45)))
    except (TypeError, ValueError):
        minimum, maximum = 20, 45
    seed = str(sampling.get("selection_seed") or "overflight-monitor")
    flight_id = str(overflight.get("id") or overflight.get("icao24") or "unknown")
    return _stable_bounded_int(f"{seed}|gap|{slot_id}|{flight_id}", minimum, maximum)


def minutes_since_latest_sample_in_slot(
    store: dict[str, Any],
    config: dict[str, Any],
    slot_id: str,
    when: datetime,
) -> float | None:
    latest: datetime | None = None
    for item in store.get("completed", []):
        if not _is_successful_auto_mail(item) or not _sample_band_mail(item, config):
            continue
        if str(item.get("email_slot_id") or "") != slot_id:
            continue
        item_when = overflight_email_when(item)
        if item_when is None or item_when > when:
            continue
        if latest is None or item_when > latest:
            latest = item_when
    if latest is None:
        return None
    return max(0.0, (when - latest).total_seconds() / 60.0)


def _is_successful_auto_mail(item: dict[str, Any]) -> bool:
    if not item.get("email_sent"):
        return False
    status = str(item.get("email_status") or "").strip().lower()
    if status in _EMAIL_STATUS_SKIP:
        return False
    if status.startswith("presence_"):
        return False
    return True


def _sample_band_mail(item: dict[str, Any], config: dict[str, Any]) -> bool:
    """Only count mails explicitly marked as sample-disposition sends.

    Legacy ``submitted`` rows without ``email_disposition`` /
    ``email_altitude_tier`` must not consume the hourly sample quota.
    """
    del config  # quota marking is explicit; no legacy altitude inference
    tier = str(
        item.get("email_disposition")
        or item.get("email_altitude_tier")
        or ""
    ).strip().lower()
    return tier == "sample"


def local_hour_bucket(when: datetime, distribute_minutes: int) -> tuple[str, int]:
    """Return (local_hour_key, bucket_index) for distributed hourly caps."""
    local = when.astimezone(LOCAL_TZ)
    hour_key = local.strftime("%Y-%m-%dT%H")
    bucket = int(local.minute // max(1, distribute_minutes))
    return hour_key, bucket


def emails_sent_sample_in_local_hour(
    store: dict[str, Any],
    config: dict[str, Any],
    when: datetime,
) -> int:
    """Count mid-band (sampled) mails already sent in the local clock hour of ``when``."""
    local = when.astimezone(LOCAL_TZ)
    count = 0
    for item in store.get("completed", []):
        if not _is_successful_auto_mail(item):
            continue
        if not _sample_band_mail(item, config):
            continue
        item_when = overflight_email_when(item)
        if item_when is None:
            continue
        item_local = item_when.astimezone(LOCAL_TZ)
        if (
            item_local.year == local.year
            and item_local.month == local.month
            and item_local.day == local.day
            and item_local.hour == local.hour
        ):
            count += 1
    return count


def emails_sent_sample_in_distribute_bucket(
    store: dict[str, Any],
    config: dict[str, Any],
    when: datetime,
    distribute_minutes: int,
) -> int:
    """Count mid-band mails already sent in the same distribute window as ``when``."""
    hour_key, bucket = local_hour_bucket(when, distribute_minutes)
    count = 0
    for item in store.get("completed", []):
        if not _is_successful_auto_mail(item):
            continue
        if not _sample_band_mail(item, config):
            continue
        item_when = overflight_email_when(item)
        if item_when is None:
            continue
        item_key, item_bucket = local_hour_bucket(item_when, distribute_minutes)
        if item_key == hour_key and item_bucket == bucket:
            count += 1
    return count


def _slot_templates(
    config: dict[str, Any],
    slot_id: str,
) -> list[dict[str, Any]]:
    texts = load_email_texts(config)
    slots = texts.get("slots") if isinstance(texts, dict) else None
    if not isinstance(slots, dict):
        return []
    entry = slots.get(slot_id)
    if isinstance(entry, list):
        return [item for item in entry if isinstance(item, dict)]
    if isinstance(entry, dict):
        templates = entry.get("templates")
        if isinstance(templates, list):
            return [item for item in templates if isinstance(item, dict)]
    return []


def _template_body_stem(body: str) -> str:
    """Normalize opening text so near-identical corpus lines can be excluded.

    Uses greeting + first content *sentence*. Many variants share the same lead-in
    (``Im Tagesverlauf am … deutlich hörbar.``) and only diverge afterwards —
    those must not follow each other either.
    """
    text = str(body or "").strip()
    if not text:
        return ""
    parts = [part.strip() for part in text.split("\n\n") if part.strip()]
    if len(parts) >= 2 and len(parts[0]) < 80:
        greeting = parts[0]
        content = parts[1]
    else:
        greeting = ""
        content = parts[0] if parts else text
    match = re.match(r"(.+?[.!?])(?:\s|$)", content, flags=re.DOTALL)
    first_sentence = match.group(1).strip() if match else content
    chunk = f"{greeting} {first_sentence}".strip() if greeting else first_sentence
    chunk = re.sub(r"\{[^}]+\}", "{}", chunk)
    chunk = re.sub(r"\s+", " ", chunk).strip().lower()
    return chunk


def recent_email_text_exclusions(
    store: dict[str, Any] | None,
    *,
    limit: int = 1,
) -> tuple[list[str], list[str]]:
    """Return recently used template ids and body stems (newest last).

    Prefers the in-memory ``email_text_memory``; otherwise seeds from the newest
    successfully sent overflights in ``store["completed"]``.
    """
    limit = max(1, int(limit))
    if not isinstance(store, dict):
        return [], []

    memory = store.get("email_text_memory")
    if isinstance(memory, dict):
        ids = [
            str(item).strip()
            for item in (memory.get("last_template_ids") or [])
            if str(item).strip()
        ]
        stems = [
            str(item).strip()
            for item in (memory.get("last_body_stems") or [])
            if str(item).strip()
        ]
        if ids or stems:
            return ids[-limit:], stems[-limit:]

    ids: list[str] = []
    stems: list[str] = []
    for item in reversed(list(store.get("completed") or [])):
        if not isinstance(item, dict) or not _is_successful_auto_mail(item):
            continue
        tid = str(item.get("email_template_id") or "").strip()
        if tid:
            ids.append(tid)
        # Body is not persisted on the overflight after consume; id is enough
        # for archive seeding. Stem exclusion relies on live memory.
        if len(ids) >= limit:
            break
    ids.reverse()
    return ids[-limit:], stems[-limit:]


def remember_sent_email_text(
    store: dict[str, Any] | None,
    *,
    template_id: str | None,
    body: str | None,
    limit: int = 3,
) -> None:
    """Record the last chosen slot text so the next pick can avoid it."""
    if not isinstance(store, dict):
        return
    limit = max(1, int(limit))
    memory = store.setdefault("email_text_memory", {})
    if not isinstance(memory, dict):
        memory = {}
        store["email_text_memory"] = memory

    tid = str(template_id or "").strip()
    stem = _template_body_stem(str(body or ""))
    ids = [
        str(item).strip()
        for item in (memory.get("last_template_ids") or [])
        if str(item).strip()
    ]
    stems = [
        str(item).strip()
        for item in (memory.get("last_body_stems") or [])
        if str(item).strip()
    ]
    if tid:
        ids.append(tid)
    if stem:
        stems.append(stem)
    memory["last_template_ids"] = ids[-limit:]
    memory["last_body_stems"] = stems[-limit:]


def pick_slot_template(
    config: dict[str, Any],
    slot_id: str,
    *,
    rng: random.Random | None = None,
    exclude_template_ids: list[str] | tuple[str, ...] | None = None,
    exclude_body_stems: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any] | None:
    templates = _slot_templates(config, slot_id)
    if not templates:
        return None
    exclude_ids = {
        str(item).strip()
        for item in (exclude_template_ids or [])
        if str(item).strip()
    }
    exclude_stems = {
        str(item).strip()
        for item in (exclude_body_stems or [])
        if str(item).strip()
    }
    filtered: list[dict[str, Any]] = []
    for template in templates:
        tid = str(template.get("id") or "").strip()
        stem = _template_body_stem(str(template.get("body") or ""))
        if tid and tid in exclude_ids:
            continue
        if stem and stem in exclude_stems:
            continue
        filtered.append(template)
    # If every variant is excluded, allow a repeat rather than failing the mail.
    pool = filtered or list(templates)
    chooser = rng.choice if rng is not None else random.choice
    return chooser(pool)


def overflight_email_when(overflight: dict[str, Any]) -> datetime | None:
    for key in ("closest_at", "overflight_end", "overflight_start"):
        raw = overflight.get(key)
        if not raw:
            continue
        try:
            return parse_iso(str(raw))
        except Exception:  # noqa: BLE001
            continue
    return None


def prepare_slot_email(
    config: dict[str, Any],
    store: dict[str, Any],
    overflight: dict[str, Any],
    *,
    state_getter: Any = None,
    rng: random.Random | None = None,
    now_day: date | None = None,
    rules: list[str] | None = None,
    enforce_disposition: bool = True,
) -> EmailSlotDecision:
    """Select slot text / enforce presence + quota.

    When alert rules carry ``email_action`` (always|sample|never):
    - always → send (bypass hourly sample quota)
    - sample → randomized, max N/hour distributed
    - never → skip
    Priority across matched rules: always > never > sample.

    ``enforce_disposition=False`` (Mail-Button) skips never/sample gates and
    only picks a random slot tone/text.
    Daypart slots remain for template/tone selection.

    Empty ``email.slots`` still enforces rule/altitude disposition (never must
    not slip through as ``slots_disabled``).
    """
    if email_aircraft_classification_enabled(config):
        aircraft = ensure_aircraft_classification(overflight, config)
        if not aircraft.email_allowed:
            reason = (
                "aircraft_unknown"
                if aircraft.code == "unknown"
                else f"aircraft_{aircraft.code}"
            )
            return EmailSlotDecision(action="skip", reason=reason)

    presence = evaluate_presence_policy(config, state_getter=state_getter)
    if not presence.allowed:
        if presence.terminal:
            return EmailSlotDecision(action="skip", reason=f"presence_{presence.code}")
        return EmailSlotDecision(action="defer", reason=f"presence_{presence.code}")

    when = overflight_email_when(overflight)
    if when is None:
        return EmailSlotDecision(action="skip", reason="no_slot_time")

    picker = rng if rng is not None else random
    matched_rules = list(rules) if rules is not None else evaluate_rules(config, overflight)
    disposition: str | None = None
    use_rule_actions = any(
        isinstance(rule, dict) and rule_email_action(rule)
        for rule in config.get("alert_rules", [])
    )

    if enforce_disposition and use_rule_actions:
        disposition = resolve_email_disposition(config, matched_rules)
        settings = sample_quota_settings(config)
        if disposition == "never":
            return EmailSlotDecision(
                action="skip",
                reason="rule_never",
                altitude_tier=disposition,
            )
        if disposition == "sample":
            if emails_sent_sample_in_local_hour(store, config, when) >= settings["max_per_hour"]:
                return EmailSlotDecision(
                    action="skip",
                    reason="hour_quota",
                    altitude_tier=disposition,
                )
        # disposition == "always": fall through
    elif enforce_disposition and altitude_policy_enabled(config) and not use_rule_actions:
        # Legacy altitude-band policy
        disposition = classify_email_altitude_tier(overflight, config)
        settings = sample_quota_settings(config)
        if disposition == "unknown":
            return EmailSlotDecision(
                action="skip",
                reason="no_altitude",
                altitude_tier=disposition,
            )
        if disposition == "high":
            return EmailSlotDecision(
                action="skip",
                reason="altitude_high",
                altitude_tier=disposition,
            )
        if disposition == "sample":
            if emails_sent_sample_in_local_hour(store, config, when) >= settings["max_per_hour"]:
                return EmailSlotDecision(
                    action="skip",
                    reason="hour_quota",
                    altitude_tier=disposition,
                )

    if not _email_slots(config):
        return EmailSlotDecision(
            action="send",
            reason="slots_disabled",
            altitude_tier=disposition,
        )

    slot = find_email_slot(config, when)
    if slot is None:
        return EmailSlotDecision(action="skip", reason="no_slot")

    slot_id = str(slot.get("id") or "").strip() or "default"

    if enforce_disposition and disposition == "sample":
        target_day = now_day or when.astimezone(LOCAL_TZ).date()
        target = slot_daily_target(slot, config, target_day)
        if emails_sent_in_slot_today(store, slot_id, target_day) >= target:
            return EmailSlotDecision(
                action="skip",
                reason="slot_quota",
                slot_id=slot_id,
                altitude_tier=disposition,
            )
        sampling = _email_sampling_config(config)
        if "minimum_gap_minutes_min" in sampling or "minimum_gap_minutes_max" in sampling:
            required_gap = sample_minimum_gap_minutes(config, overflight, slot_id)
            elapsed = minutes_since_latest_sample_in_slot(store, config, slot_id, when)
            if elapsed is not None and elapsed < required_gap:
                return EmailSlotDecision(
                    action="skip",
                    reason="minimum_gap",
                    slot_id=slot_id,
                    altitude_tier=disposition,
                )
        elif (
            emails_sent_sample_in_distribute_bucket(
                store,
                config,
                when,
                sample_quota_settings(config)["distribute_minutes"],
            )
            >= 1
        ):
            # Compatibility for older site configs until they opt into jittered gaps.
            return EmailSlotDecision(
                action="skip",
                reason="distribute_bucket",
                slot_id=slot_id,
                altitude_tier=disposition,
            )
        probability = resolve_sample_probability(config, matched_rules)
        if picker.random() >= probability:
            return EmailSlotDecision(
                action="skip",
                reason="sample_miss",
                slot_id=slot_id,
                altitude_tier=disposition,
            )

    if (
        enforce_disposition
        and not use_rule_actions
        and not altitude_policy_enabled(config)
    ):
        max_per = slot_max_emails_per_day(slot, config)
        if emails_sent_in_slot_today(store, slot_id, now_day) >= max_per:
            return EmailSlotDecision(
                action="skip",
                reason="slot_quota",
                slot_id=slot_id,
            )
        sampling = _email_sampling_config(config)
        try:
            probability = float(sampling.get("probability", 1.0))
        except (TypeError, ValueError):
            probability = 1.0
        probability = max(0.0, min(1.0, probability))
        if picker.random() >= probability:
            return EmailSlotDecision(
                action="skip",
                reason="sample_miss",
                slot_id=slot_id,
            )
    elif not enforce_disposition:
        # Button / non-enforced path
        disposition = "always"

    exclude_ids, exclude_stems = recent_email_text_exclusions(store, limit=1)
    template = pick_slot_template(
        config,
        slot_id,
        rng=rng,
        exclude_template_ids=exclude_ids,
        exclude_body_stems=exclude_stems,
    )
    if template is None:
        return EmailSlotDecision(
            action="skip",
            reason="no_template",
            slot_id=slot_id,
            altitude_tier=disposition,
        )

    subject = str(template.get("subject") or "").strip()
    body = str(template.get("body") or "").strip()
    if not subject or not body:
        return EmailSlotDecision(
            action="skip",
            reason="no_template",
            slot_id=slot_id,
            altitude_tier=disposition,
        )

    remember_sent_email_text(
        store,
        template_id=str(template.get("id") or "") or None,
        body=body,
    )

    reason = "selected"
    if disposition == "always":
        reason = "always_rule" if use_rule_actions else "always_low"
    return EmailSlotDecision(
        action="send",
        reason=reason,
        slot_id=slot_id,
        tone=str(template.get("tone") or "") or None,
        template_id=str(template.get("id") or "") or None,
        subject=subject,
        body=body,
        altitude_tier=disposition,
    )


def apply_email_pick(overflight: dict[str, Any], decision: EmailSlotDecision) -> None:
    """Attach a selected slot template to the overflight for ``build_email_message``."""
    if decision.action != "send" or not decision.subject or not decision.body:
        overflight.pop("email_pick", None)
        return
    overflight["email_pick"] = {
        "slot_id": decision.slot_id,
        "tone": decision.tone,
        "template_id": decision.template_id,
        "subject": decision.subject,
        "body": decision.body,
        "altitude_tier": decision.altitude_tier,
        "disposition": decision.altitude_tier,
    }
    if decision.altitude_tier:
        overflight["email_altitude_tier"] = decision.altitude_tier
        overflight["email_disposition"] = decision.altitude_tier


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

AIRCRAFT_CLASSIFICATION_RULE_VERSION = "260814.01"
MILITARY_DB_FLAG = 1
AIRLINER_CATEGORIES = frozenset({"A3", "A4", "A5"})
LIGHT_AIRCRAFT_CATEGORIES = frozenset({"A1", "A2", "B2", "B3", "B4", "B6", "B7"})
HELICOPTER_CATEGORIES = frozenset({"A7"})
GLIDER_CATEGORIES = frozenset({"B1"})

HELICOPTER_AIRCRAFT_TYPES = frozenset(
    {
        "EC35",
        "EC45",
        "EC55",
        "A169",
        "R44",
        "AS50",
        "B06",
    }
)
GLIDER_AIRCRAFT_TYPES = frozenset({"DIMO", "ECHO", "GLID", "SF25"})
BUSINESS_AIRCRAFT_TYPES = frozenset(
    {
        "BE20",
        "BE30",
        "BE9L",
        "B350",
        "C25A",
        "C25B",
        "C25C",
        "C510",
        "C525",
        "C550",
        "C560",
        "C56X",
        "C650",
        "C680",
        "C68A",
        "C700",
        "C750",
        "CL30",
        "CL35",
        "CL60",
        "E50P",
        "E55P",
        "E35L",
        "E45X",
        "E545",
        "E550",
        "F2TH",
        "F900",
        "FA50",
        "FA7X",
        "FA8X",
        "G150",
        "G280",
        "GL5T",
        "GL6T",
        "GL7T",
        "GLF2",
        "GLF3",
        "GLF4",
        "GLF5",
        "GLF6",
        "GLEX",
        "H25B",
        "HDJT",
        "LJ31",
        "LJ35",
        "LJ40",
        "LJ45",
        "LJ55",
        "LJ60",
        "P180",
        "PC12",
        "PC24",
    }
)
LIGHT_AIRCRAFT_TYPES = frozenset(
    {
        "A210",
        "AA5",
        "BREZ",
        "C152",
        "C172",
        "C182",
        "C210",
        "DA40",
        "DA42",
        "DR40",
        "DV20",
        "FDCT",
        "G3",
        "GX",
        "LNC2",
        "P28A",
        "P28R",
        "SR22",
        "SIRA",
        "TOBA",
    }
)
MILITARY_AIRCRAFT_TYPES = frozenset({"A400", "C130", "C30J", "EUFI", "F16", "F18", "TOR"})

# Known commercial types are only needed when the ADS-B category is absent.
# Category A3-A5 remains the primary, broader airliner signal.
COMMERCIAL_AIRCRAFT_TYPES = frozenset(
    set(AIRCRAFT_TYPES)
    - set(BUSINESS_AIRCRAFT_TYPES)
    - set(LIGHT_AIRCRAFT_TYPES)
    - set(HELICOPTER_AIRCRAFT_TYPES)
    - set(GLIDER_AIRCRAFT_TYPES)
)

# Backward-compatible name for callers that only need the old yes/no filter.
IGNORED_AIRCRAFT_TYPES = frozenset(
    set(LIGHT_AIRCRAFT_TYPES)
    | set(HELICOPTER_AIRCRAFT_TYPES)
    | set(GLIDER_AIRCRAFT_TYPES)
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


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


def overflight_local_datetime(overflight: dict[str, Any]) -> datetime | None:
    instant = overflight_instant(overflight)
    if instant is None:
        return None
    return instant.astimezone(LOCAL_TZ)


def empty_store() -> dict[str, Any]:
    return {"active": {}, "candidates": {}, "completed": [], "pending_verification": []}


def filter_overflights_for_day(
    overflights: list[dict[str, Any]],
    day: date | None,
) -> list[dict[str, Any]]:
    if day is None:
        return list(overflights)
    return [o for o in overflights if overflight_local_date(o) == day]


def log(msg: str) -> None:
    formatted = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    if _log_sink is not None:
        _log_sink(formatted)
    else:
        print(formatted, flush=True)


class ErrorLog:
    """Rotating / aggregating technical diagnose log (not the mail audit)."""

    def __init__(
        self,
        path: Path,
        *,
        max_bytes: int = 1_000_000,
        keep_archives: int = 8,
        aggregate_window_seconds: float = 300.0,
    ) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max(10_000, int(max_bytes))
        self.keep_archives = max(1, int(keep_archives))
        self.aggregate_window_seconds = float(aggregate_window_seconds)
        self._last_key: str | None = None
        self._last_count = 0
        self._last_written_monotonic = 0.0

    def _rotate_if_needed(self) -> None:
        try:
            if not self.path.is_file() or self.path.stat().st_size < self.max_bytes:
                return
        except OSError:
            return
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        archive = self.path.with_name(f"{self.path.name}.{stamp}")
        try:
            self.path.replace(archive)
        except OSError:
            return
        # Best-effort gzip via stdlib when available; leave plain archive otherwise.
        try:
            import gzip

            gz_path = Path(str(archive) + ".gz")
            with archive.open("rb") as src, gzip.open(gz_path, "wb") as dst:
                while True:
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    dst.write(chunk)
            archive.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass
        archives = sorted(
            self.path.parent.glob(f"{self.path.name}.*"),
            key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
            reverse=True,
        )
        for old in archives[self.keep_archives :]:
            try:
                old.unlink()
            except OSError:
                pass

    def write(self, msg: str) -> None:
        text = str(msg).strip()
        if not text:
            return
        key = text.split(":", 1)[0].strip()[:160] if text else ""
        now = time.monotonic()
        try:
            if (
                key
                and key == self._last_key
                and (now - self._last_written_monotonic) < self.aggregate_window_seconds
            ):
                self._last_count += 1
                # Suppress burst; a summary is flushed when the key changes or window ends.
                log(text)
                return
            if self._last_key and self._last_count > 1:
                summary = (
                    f"[{utc_now_iso()}] repeated:{self._last_count} key={self._last_key!r}\n"
                )
                self._rotate_if_needed()
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(summary)
            self._last_key = key or None
            self._last_count = 1
            self._last_written_monotonic = now
            self._rotate_if_needed()
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(f"[{utc_now_iso()}] {text}\n")
        except OSError as exc:
            # Never abort the poll cycle because diagnose logging failed.
            log(f"ErrorLog write failed: {exc}")
            return
        log(text)


def resolve_path(config: dict[str, Any], key: str) -> Path:
    raw = config["paths"][key]
    path = Path(raw)
    if not path.is_absolute():
        path = PROJECT_DIR / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


class PollCoverageTracker:
    """Small persisted daily ADS-B availability ledger."""

    VERSION = 1

    def __init__(self, path: Path, poll_interval_seconds: int, *, source: str = "adsb.lol") -> None:
        self.path = Path(path)
        self.poll_interval_seconds = max(1, int(poll_interval_seconds))
        self.source = source
        self.data = self._load()

    def _empty(self) -> dict[str, Any]:
        return {
            "version": self.VERSION,
            "source": self.source,
            "poll_interval_seconds": self.poll_interval_seconds,
            "last_poll_at": None,
            "last_success_at": None,
            "days": {},
        }

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return self._empty()
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return self._empty()
        if not isinstance(payload, dict) or payload.get("version") != self.VERSION:
            return self._empty()
        payload.setdefault("days", {})
        payload["source"] = self.source
        payload["poll_interval_seconds"] = self.poll_interval_seconds
        return payload

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(self.data, indent=2, ensure_ascii=False) + "\n"
        temp_path: Path | None = None
        try:
            fd, raw_temp = tempfile.mkstemp(
                prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent
            )
            temp_path = Path(raw_temp)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(serialized)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.path)
            temp_path = None
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    @staticmethod
    def _day_entry(days: dict[str, Any], day_key: str) -> dict[str, Any]:
        entry = days.setdefault(
            day_key,
            {
                "expected_polls": 0,
                "observed_polls": 0,
                "successful_polls": 0,
                "failed_polls": 0,
                "longest_gap_seconds": 0,
                "error_codes": {},
            },
        )
        return entry

    def record(self, result: AdsbFetchResult, *, at: datetime | None = None) -> dict[str, Any]:
        instant = (at or utc_now()).astimezone(timezone.utc)
        day_key = instant.astimezone(LOCAL_TZ).date().isoformat()
        days = self.data.setdefault("days", {})
        entry = self._day_entry(days, day_key)

        expected_increment = 1
        previous_raw = self.data.get("last_poll_at")
        if previous_raw:
            try:
                previous = parse_iso(str(previous_raw))
                if previous.astimezone(LOCAL_TZ).date().isoformat() == day_key:
                    elapsed = max(0.0, (instant - previous).total_seconds())
                    expected_increment = max(1, int(round(elapsed / self.poll_interval_seconds)))
            except (TypeError, ValueError):
                pass
        entry["expected_polls"] = int(entry.get("expected_polls", 0)) + expected_increment
        entry["observed_polls"] = int(entry.get("observed_polls", 0)) + 1

        previous_success_raw = self.data.get("last_success_at")
        if previous_success_raw:
            try:
                gap = max(0, int((instant - parse_iso(str(previous_success_raw))).total_seconds()))
                entry["longest_gap_seconds"] = max(
                    int(entry.get("longest_gap_seconds", 0)), gap
                )
            except (TypeError, ValueError):
                pass

        if result.ok:
            entry["successful_polls"] = int(entry.get("successful_polls", 0)) + 1
            self.data["last_success_at"] = instant.strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            entry["failed_polls"] = int(entry.get("failed_polls", 0)) + 1
            code = str(result.error_code or "unknown")
            codes = entry.setdefault("error_codes", {})
            codes[code] = int(codes.get(code, 0)) + 1

        self.data["last_poll_at"] = instant.strftime("%Y-%m-%dT%H:%M:%SZ")
        for old_day in sorted(days)[:-90]:
            days.pop(old_day, None)
        self._save()
        return self.summary(day_key)

    def summary(self, day: date | str | None = None) -> dict[str, Any]:
        day_key = day.isoformat() if isinstance(day, date) else str(day or local_today().isoformat())
        entry = dict(self.data.get("days", {}).get(day_key, {}))
        expected = int(entry.get("expected_polls", 0))
        successful = int(entry.get("successful_polls", 0))
        entry.update(
            {
                "day": day_key,
                "source": self.source,
                "poll_interval_seconds": self.poll_interval_seconds,
                "coverage_percent": round(100.0 * successful / expected, 1) if expected else None,
                "last_poll_at": self.data.get("last_poll_at"),
                "last_success_at": self.data.get("last_success_at"),
            }
        )
        return entry


def load_config(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


# Example coordinates from config.base.json / config.json.example.
# Silently seeding these as a live observer was the 2026-07-27 cutover root cause.
PLACEHOLDER_LATITUDE = 48.0
PLACEHOLDER_LONGITUDE = 11.0
CONFIG_BASE_NAME = "config.base.json"
CONFIG_SITE_NAME = "config.site.json"
CONFIG_LEGACY_NAME = "config.json"
CONFIG_EXAMPLE_NAME = "config.json.example"
SITE_TEXTS_EXAMPLE_SUFFIX = ".example"


@dataclass(frozen=True)
class ConfigBundle:
    """Resolved base+site (or legacy monolith) configuration."""

    config: dict[str, Any]
    mode: str
    base_path: Path | None
    site_path: Path | None
    legacy_path: Path | None


SiteConfigCode = Literal[
    "ok",
    "missing_site",
    "placeholder_location",
    "placeholder_airport",
    "placeholder_identity",
    "texts_are_example",
    "texts_missing",
    "misconfigured",
]


@dataclass(frozen=True)
class SiteConfigDecision:
    """Runtime readiness of observer / identity / site texts."""

    ok: bool
    code: SiteConfigCode
    detail: str
    issues: tuple[str, ...] = ()
    location_name: str = ""
    latitude: float | None = None
    longitude: float | None = None
    texts_file: str = ""
    config_mode: str = ""
    reference_airport: str = ""


def deep_merge_config(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge overrides into a copy of base (dicts deep, lists replace)."""
    merged = deepcopy(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge_config(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def is_placeholder_location(location: Any) -> bool:
    if not isinstance(location, dict):
        return True
    try:
        lat = float(location.get("latitude"))
        lon = float(location.get("longitude"))
    except (TypeError, ValueError):
        return True
    # Coords are authoritative; a leftover `_placeholder` flag from base+site
    # deep-merge must not override real site coordinates.
    return (
        abs(lat - PLACEHOLDER_LATITUDE) < 1e-9
        and abs(lon - PLACEHOLDER_LONGITUDE) < 1e-9
    )


def _is_placeholder_airport(airport: Any) -> bool:
    if not isinstance(airport, dict):
        return True
    icao = str(airport.get("icao") or "").strip().upper()
    if icao in ("", "ICAO", "EDXX"):
        return True
    try:
        lat = float(airport.get("latitude"))
        lon = float(airport.get("longitude"))
    except (TypeError, ValueError):
        return True
    return abs(lat) < 1e-9 and abs(lon) < 1e-9


def _looks_like_example_email(value: Any) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return True
    return "example.com" in text


def _looks_like_example_identity(email_cfg: dict[str, Any]) -> bool:
    from_email = email_cfg.get("from_email")
    to_values = email_cfg.get("to")
    recipients: list[Any]
    if isinstance(to_values, list):
        recipients = list(to_values)
    elif to_values:
        recipients = [to_values]
    else:
        recipients = []
    if _looks_like_example_email(from_email):
        return True
    if not recipients or all(_looks_like_example_email(item) for item in recipients):
        return True
    footer = str(email_cfg.get("footer") or "").strip()
    if footer in ("", "Name\nAddress", "Vorname Nachname\nStrasse 1\n12345 Ort"):
        return True
    return False


def resolve_config_paths(engine_dir: Path) -> tuple[Path | None, Path | None, Path | None]:
    base = engine_dir / CONFIG_BASE_NAME
    if not base.is_file():
        example = engine_dir / CONFIG_EXAMPLE_NAME
        base = example if example.is_file() else None
    site = engine_dir / CONFIG_SITE_NAME
    legacy = engine_dir / CONFIG_LEGACY_NAME
    return (
        base if base and base.is_file() else None,
        site if site.is_file() else None,
        legacy if legacy.is_file() else None,
    )


def load_config_bundle(
    engine_dir: Path,
    *,
    preferred_path: Path | None = None,
) -> ConfigBundle:
    """Load generische Basis + Site, oder Legacy-Monolith ``config.json``."""
    engine_dir = Path(engine_dir)
    base_path, site_path, legacy_path = resolve_config_paths(engine_dir)

    if preferred_path is not None:
        preferred = Path(preferred_path)
        # Explicit path to a non-standard file: treat as full config (tests/CLI).
        if preferred.is_file() and preferred.name not in {
            CONFIG_BASE_NAME,
            CONFIG_SITE_NAME,
            CONFIG_LEGACY_NAME,
            CONFIG_EXAMPLE_NAME,
        }:
            return ConfigBundle(
                config=load_config(preferred),
                mode="explicit",
                base_path=None,
                site_path=None,
                legacy_path=preferred,
            )

    if base_path is not None and site_path is not None:
        return ConfigBundle(
            config=deep_merge_config(load_config(base_path), load_config(site_path)),
            mode="base+site",
            base_path=base_path,
            site_path=site_path,
            legacy_path=legacy_path,
        )

    if legacy_path is not None:
        return ConfigBundle(
            config=load_config(legacy_path),
            mode="legacy_monolith",
            base_path=base_path,
            site_path=site_path,
            legacy_path=legacy_path,
        )

    if base_path is not None:
        return ConfigBundle(
            config=load_config(base_path),
            mode="base_only",
            base_path=base_path,
            site_path=None,
            legacy_path=None,
        )

    raise FileNotFoundError(
        f"Keine Config gefunden unter {engine_dir} "
        f"(erwartet {CONFIG_BASE_NAME}+{CONFIG_SITE_NAME} oder {CONFIG_LEGACY_NAME})"
    )


def evaluate_site_config(
    config: dict[str, Any],
    *,
    engine_dir: Path | None = None,
    config_mode: str = "",
) -> SiteConfigDecision:
    """Fail-closed check: no ADS-B / no live site with example observer."""
    issues: list[str] = []
    location = config.get("location") if isinstance(config.get("location"), dict) else {}
    airport = (
        config.get("reference_airport")
        if isinstance(config.get("reference_airport"), dict)
        else {}
    )
    email_cfg = _email_cfg(config)
    texts_file = str(email_cfg.get("texts_file") or "").strip()

    location_name = str(location.get("name") or "").strip()
    latitude: float | None
    longitude: float | None
    try:
        latitude = float(location.get("latitude"))
        longitude = float(location.get("longitude"))
    except (TypeError, ValueError):
        latitude = None
        longitude = None
        issues.append("location_invalid")

    airport_name = str(airport.get("name") or airport.get("icao") or "").strip()

    if config_mode == "base_only" or (
        config_mode == "" and engine_dir is not None and not (Path(engine_dir) / CONFIG_SITE_NAME).is_file()
        and not (Path(engine_dir) / CONFIG_LEGACY_NAME).is_file()
    ):
        issues.append("missing_site")

    if is_placeholder_location(location):
        issues.append("placeholder_location")

    if _is_placeholder_airport(airport):
        issues.append("placeholder_airport")

    if _looks_like_example_identity(email_cfg):
        issues.append("placeholder_identity")

    texts_name = Path(texts_file).name if texts_file else ""
    if not texts_file or texts_name.endswith(SITE_TEXTS_EXAMPLE_SUFFIX) or ".example." in texts_name:
        issues.append("texts_are_example")

    texts_path = resolve_email_texts_path(config)
    if texts_path is None:
        issues.append("texts_missing")

    code: SiteConfigCode = "ok"
    detail = "site config ready"
    if "missing_site" in issues:
        code = "missing_site"
        detail = "config.site.json fehlt – bitte aus config.site.json.example anlegen"
    elif "placeholder_location" in issues:
        code = "placeholder_location"
        detail = (
            "Observer-Koordinaten sind Placeholder (48.0/11.0) – "
            "ADS-B bleibt gesperrt, bis config.site.json echte Koordinaten hat"
        )
    elif "location_invalid" in issues:
        code = "misconfigured"
        detail = "location.latitude/longitude ungültig"
    elif "placeholder_airport" in issues:
        code = "placeholder_airport"
        detail = "reference_airport ist Placeholder – in config.site.json setzen"
    elif "placeholder_identity" in issues:
        code = "placeholder_identity"
        detail = "Absender/Empfänger/Footer wirken wie Beispielwerte"
    elif "texts_missing" in issues:
        code = "texts_missing"
        detail = f"texts_file nicht gefunden: {texts_file or '(leer)'}"
    elif "texts_are_example" in issues:
        code = "texts_are_example"
        detail = "texts_file zeigt auf Example – bitte email_texts.site.json setzen"
    elif issues:
        code = "misconfigured"
        detail = ", ".join(issues)

    return SiteConfigDecision(
        ok=(code == "ok"),
        code=code,
        detail=detail,
        issues=tuple(issues),
        location_name=location_name,
        latitude=latitude,
        longitude=longitude,
        texts_file=texts_file,
        config_mode=config_mode,
        reference_airport=airport_name,
    )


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
    if not isinstance(raw, dict):
        raise ValueError(f"Archive root must be an object: {path}")
    version = raw.get("version")
    if version is not None and version != 1:
        raise ValueError(f"Unsupported archive version {version!r}: {path}")
    data = raw.get("data", raw)
    if not isinstance(data, dict):
        raise ValueError(f"Archive data must be an object: {path}")
    if "completed" not in data:
        raise ValueError(f"Archive completed list is missing: {path}")
    completed = data["completed"]
    if not isinstance(completed, list):
        raise ValueError(f"Archive completed must be a list: {path}")
    if any(not isinstance(item, dict) for item in completed):
        raise ValueError(f"Archive completed entries must be objects: {path}")
    return completed


def archive_fingerprint(completed: list[dict[str, Any]]) -> str:
    """Stable content fingerprint used to suppress no-op archive writes."""
    serialized = json.dumps(
        completed,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def save_ha_storage(path: Path, completed: list[dict[str, Any]]) -> None:
    """Persist completed overflights atomically in the existing archive format."""
    if not isinstance(completed, list) or any(
        not isinstance(item, dict) for item in completed
    ):
        raise ValueError("completed must be a list of objects")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "minor_version": 1,
        "key": "overflight_monitor_overflights",
        "data": {"completed": completed},
    }
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    temp_path: Path | None = None
    try:
        fd, raw_temp_path = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
        )
        temp_path = Path(raw_temp_path)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        temp_path = None
        try:
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            # Some filesystems do not support directory fsync. The file itself
            # is already flushed and atomically replaced.
            pass
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass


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


KM_PER_NAUTICAL_MILE = 1.852
ADSB_MAX_RADIUS_NM = 250


def adsb_query_radius_nm(config: dict[str, Any]) -> int:
    """Convert the configured kilometre radius to a covering integer NM radius."""
    raw_radius = config["detection"]["radius_km"]
    if isinstance(raw_radius, bool) or not isinstance(raw_radius, (int, float)):
        raise ValueError("detection.radius_km must be a number")
    radius_km = float(raw_radius)
    if not math.isfinite(radius_km) or radius_km <= 0:
        raise ValueError("detection.radius_km must be greater than zero")
    radius_nm = math.ceil(radius_km / KM_PER_NAUTICAL_MILE)
    if radius_nm > ADSB_MAX_RADIUS_NM:
        raise ValueError(
            f"detection.radius_km exceeds adsb.lol maximum of "
            f"{ADSB_MAX_RADIUS_NM * KM_PER_NAUTICAL_MILE:g} km"
        )
    return radius_nm


def fetch_adsb_aircraft(
    config: dict[str, Any],
    error_log: ErrorLog | None = None,
) -> AdsbFetchResult:
    loc = config["location"]
    try:
        radius_nm = adsb_query_radius_nm(config)
    except (KeyError, TypeError, ValueError) as exc:
        msg = f"adsb.lol ungültige Radius-Config: {exc}"
        if error_log:
            error_log.write(msg)
        else:
            log(msg)
        return AdsbFetchResult("error", [], "invalid_config", str(exc))
    url = (
        f"https://api.adsb.lol/v2/lat/{loc['latitude']}/lon/{loc['longitude']}/dist/{radius_nm}"
    )
    try:
        payload = http_get_json(url)
    except urllib.error.HTTPError as exc:
        msg = f"adsb.lol Fehler: HTTP {exc.code}"
        if error_log:
            error_log.write(msg)
        else:
            log(msg)
        return AdsbFetchResult("error", [], "http_error", f"HTTP {exc.code}")
    except (urllib.error.URLError, TimeoutError) as exc:
        if isinstance(exc, TimeoutError):
            msg = "adsb.lol nicht erreichbar: timeout"
        else:
            msg = f"adsb.lol nicht erreichbar: {exc.reason}"
        if error_log:
            error_log.write(msg)
        else:
            log(msg)
        return AdsbFetchResult("error", [], "network_error", type(exc).__name__)
    except (TypeError, ValueError) as exc:
        msg = f"adsb.lol ungültige Antwort: {type(exc).__name__}"
        if error_log:
            error_log.write(msg)
        else:
            log(msg)
        return AdsbFetchResult("error", [], "invalid_payload", type(exc).__name__)
    except Exception as exc:  # noqa: BLE001
        msg = f"adsb.lol unerwarteter Fehler: {type(exc).__name__}"
        if error_log:
            error_log.write(msg)
        else:
            log(msg)
        return AdsbFetchResult("error", [], "unexpected_error", type(exc).__name__)

    if not isinstance(payload, dict):
        msg = "adsb.lol ungültige Antwort: root_not_object"
        if error_log:
            error_log.write(msg)
        else:
            log(msg)
        return AdsbFetchResult("error", [], "invalid_payload", "root_not_object")

    if "ac" in payload:
        aircraft = payload["ac"]
    elif "aircraft" in payload:
        aircraft = payload["aircraft"]
    else:
        msg = "adsb.lol ungültige Antwort: aircraft_field_missing"
        if error_log:
            error_log.write(msg)
        else:
            log(msg)
        return AdsbFetchResult(
            "error",
            [],
            "invalid_payload",
            "aircraft_field_missing",
        )
    if not isinstance(aircraft, list):
        msg = "adsb.lol ungültige Antwort: aircraft_not_list"
        if error_log:
            error_log.write(msg)
        else:
            log(msg)
        return AdsbFetchResult("error", [], "invalid_payload", "aircraft_not_list")
    return AdsbFetchResult("success", aircraft)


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
    lat = ac.get("lat")
    lon = ac.get("lon")
    distance_km: float | None = None
    if config and isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        loc = config["location"]
        distance_km = haversine_km(loc["latitude"], loc["longitude"], lat, lon)
    baro_rate = ac.get("baro_rate")
    if baro_rate is None:
        baro_rate = ac.get("geom_rate")
    climb_rate_fpm = float(baro_rate) if isinstance(baro_rate, (int, float)) else None
    raw_db_flags = ac.get("dbFlags")
    try:
        db_flags = int(raw_db_flags) if raw_db_flags is not None else None
    except (TypeError, ValueError):
        db_flags = None
    return {
        "icao24": icao24,
        "callsign": callsign,
        "registration": (ac.get("r") or "").strip(),
        "aircraft_type": (ac.get("t") or "").strip(),
        "category": (ac.get("category") or "").strip(),
        "db_flags": db_flags,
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
        "db_flags": ac.get("db_flags"),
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
        "last_seen_at": now,
        "missed_polls": 0,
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
    overflight["category"] = ac.get("category") or overflight.get("category")
    if ac.get("db_flags") is not None:
        overflight["db_flags"] = ac["db_flags"]
    now = utc_now_iso()
    overflight["updated_at"] = now
    # Credible sighting: reset miss streak (legacy records may lack the fields).
    overflight["last_seen_at"] = now
    overflight["missed_polls"] = 0


def missed_polls_value(record: dict[str, Any]) -> int:
    """Safe miss counter for legacy records without ``missed_polls``."""
    raw = record.get("missed_polls", 0)
    if isinstance(raw, bool):
        return 0
    if isinstance(raw, int):
        return max(0, raw)
    try:
        value = int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    return max(0, value)


def register_adsb_miss(record: dict[str, Any]) -> int:
    """Increment miss counter after a successful snapshot without this aircraft."""
    next_miss = missed_polls_value(record) + 1
    record["missed_polls"] = next_miss
    record["updated_at"] = utc_now_iso()
    return next_miss


def exit_miss_polls(config: dict[str, Any]) -> int:
    """Consecutive successful empty sightings before closing active/candidate.

    Default ``3``. Bool, float, string, ``0`` and negatives fall back to the
    default so site configs without a valid value keep working.
    """
    detection = config.get("detection") if isinstance(config.get("detection"), dict) else {}
    raw = detection.get("exit_miss_polls", 3)
    if isinstance(raw, bool) or not isinstance(raw, int):
        return 3
    if raw < 1:
        return 3
    return raw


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


def iter_store_overflights(store: dict[str, Any]) -> list[dict[str, Any]]:
    """Iterate over every overflight record kept in the store."""
    overflights: list[dict[str, Any]] = []
    overflights.extend(store.get("active", {}).values())
    overflights.extend(store.get("candidates", {}).values())
    overflights.extend(store.get("pending_verification", []))
    overflights.extend(store.get("completed", []))
    return overflights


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
    if (
        ignore_light_aircraft_enabled(config)
        and not archive_excluded_aircraft_enabled(config)
        and is_light_aircraft(record)
    ):
        return
    ensure_aircraft_classification(record, config)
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


def archive_excluded_aircraft_enabled(config: dict[str, Any]) -> bool:
    """Keep excluded aircraft for analysis while suppressing their emails."""
    return bool(config.get("filters", {}).get("archive_excluded_aircraft", False))


def email_aircraft_classification_enabled(config: dict[str, Any]) -> bool:
    return bool(config.get("filters", {}).get("require_known_civil_for_email", False))


def _configured_aircraft_types(config: dict[str, Any], key: str) -> set[str]:
    raw = config.get("filters", {}).get(key, [])
    if isinstance(raw, str):
        raw = re.split(r"[,;\s]+", raw)
    if not isinstance(raw, (list, tuple, set)):
        return set()
    return {str(value).strip().upper() for value in raw if str(value).strip()}


def classify_aircraft(
    record: dict[str, Any],
    config: dict[str, Any] | None = None,
) -> AircraftClassificationDecision:
    """Classify an aircraft for automatic email eligibility.

    The order is deliberately fail-closed: military/rotor/glider exclusions
    win, explicit business types win over the broad A2 light category, and
    incomplete metadata remains ``unknown``.
    """
    config = config or {}
    ac_type = str(record.get("aircraft_type") or "").strip().upper()
    category = str(record.get("category") or "").strip().upper()
    callsign = str(record.get("callsign") or "").strip().upper()
    try:
        db_flags = int(record.get("db_flags") or 0)
    except (TypeError, ValueError):
        db_flags = 0

    military_types = set(MILITARY_AIRCRAFT_TYPES) | _configured_aircraft_types(
        config, "military_aircraft_types"
    )
    helicopter_types = set(HELICOPTER_AIRCRAFT_TYPES) | _configured_aircraft_types(
        config, "helicopter_aircraft_types"
    )
    glider_types = set(GLIDER_AIRCRAFT_TYPES) | _configured_aircraft_types(
        config, "glider_aircraft_types"
    )
    business_types = set(BUSINESS_AIRCRAFT_TYPES) | _configured_aircraft_types(
        config, "business_aircraft_types"
    )
    light_types = set(LIGHT_AIRCRAFT_TYPES) | _configured_aircraft_types(
        config, "light_aircraft_types"
    )
    airliner_types = set(COMMERCIAL_AIRCRAFT_TYPES) | _configured_aircraft_types(
        config, "commercial_aircraft_types"
    )

    def result(code: AircraftClassificationCode, reason: str) -> AircraftClassificationDecision:
        return AircraftClassificationDecision(
            code=code,
            email_allowed=code in {"allowed_airliner", "allowed_business_jet"},
            reason=reason,
            rule_version=AIRCRAFT_CLASSIFICATION_RULE_VERSION,
        )

    if db_flags & MILITARY_DB_FLAG:
        return result("excluded_military", "db_flags_military")
    if ac_type and ac_type in military_types:
        return result("excluded_military", f"military_type:{ac_type}")
    if category in HELICOPTER_CATEGORIES or ac_type in helicopter_types:
        return result("excluded_helicopter", f"rotor:{category or ac_type}")
    if category in GLIDER_CATEGORIES or ac_type in glider_types:
        return result("excluded_glider", f"glider:{category or ac_type}")
    if ac_type and ac_type in business_types:
        return result("allowed_business_jet", f"business_type:{ac_type}")
    if category in LIGHT_AIRCRAFT_CATEGORIES or ac_type in light_types:
        return result("excluded_light_aircraft", f"light:{category or ac_type}")
    if category in AIRLINER_CATEGORIES:
        return result("allowed_airliner", f"airliner_category:{category}")
    if ac_type and ac_type in airliner_types:
        return result("allowed_airliner", f"commercial_type:{ac_type}")
    if len(callsign) >= 3 and callsign[:3] in AIRLINE_NAMES:
        return result("allowed_airliner", f"airline_callsign:{callsign[:3]}")
    return result("unknown", "insufficient_metadata")


def ensure_aircraft_classification(
    record: dict[str, Any],
    config: dict[str, Any],
) -> AircraftClassificationDecision:
    decision = classify_aircraft(record, config)
    record["aircraft_classification"] = decision.code
    record["aircraft_classification_reason"] = decision.reason
    record["aircraft_classification_rule_version"] = decision.rule_version
    record["automatic_email_eligible"] = decision.email_allowed
    return decision


def is_light_aircraft(record: dict[str, Any]) -> bool:
    return classify_aircraft(record).code in {
        "excluded_light_aircraft",
        "excluded_helicopter",
        "excluded_glider",
    }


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
    alt = row.get("altitude_ft")
    alt_txt = (
        f"{format_altitude_ft_label(alt)} ft"
        if isinstance(alt, (int, float))
        else "? ft"
    )
    alert = f"  ← {row['alert']}" if row.get("alert") else ""
    return (
        f"{row['time']}  {row['callsign']:8} {row['route']:15} "
        f"{dist_txt:8} {alt_txt:8} {row['aircraft_type']}  {row['direction']}{alert}"
    )


_EMAIL_STATUS_SENT = frozenset(
    {
        "submitted",
        "submitted_both",
        "sent",
        "sent_external",
        "external",
        "internal",
        "internal_dry_run",
        "legacy_cli",
    }
)
_EMAIL_STATUS_SKIP = frozenset(
    {
        "slot_quota",
        "not_selected",
        "sample_miss",
        "suppressed_before_auto_mail",
        "suppressed_before_channel_on",
        "suppressed_channel_off",
        "suppressed_mail_off",
        "no_slot",
        "no_slot_time",
        "no_template",
        "slots_disabled",
        "altitude_high",
        "hour_quota",
        "distribute_bucket",
        "minimum_gap",
        "no_altitude",
        "rule_never",
        "aircraft_unknown",
        "aircraft_excluded_light_aircraft",
        "aircraft_excluded_helicopter",
        "aircraft_excluded_glider",
        "aircraft_excluded_military",
    }
)
_EMAIL_STATUS_AWAITING = frozenset({"queued", "pending", "selected"})


# Admin/gate suppressions: show plain "nicht gemeldet" (no technical suffix).
_EMAIL_STATUS_SILENT_SKIP = frozenset(
    {
        "suppressed_before_auto_mail",
        "suppressed_before_channel_on",
        "suppressed_channel_off",
        "suppressed_mail_off",
    }
)


def alert_unreported_reason(overflight: dict[str, Any]) -> str:
    """Short German reason why an alert was not reported / auto-mail skipped.

    Gate suppressions (mail/channel off, startup backlog clear) return empty so
    the UI shows only ``nicht gemeldet`` — not internal backlog jargon.
    """
    status = str(overflight.get("email_status") or "").strip().lower()
    if not status or status in _EMAIL_STATUS_SILENT_SKIP:
        return ""
    if status.startswith("presence_"):
        return "außer Haus"
    labels = {
        "slot_quota": "Slot-Quote",
        "not_selected": "keine Regel",
        "sample_miss": "Stichprobe",
        "no_slot": "kein Slot",
        "no_slot_time": "kein Slot",
        "no_template": "kein Text",
        "slots_disabled": "Slots aus",
        "altitude_high": "zu hoch",
        "hour_quota": "Stunden-Quote",
        "distribute_bucket": "Stunden-Verteilung",
        "minimum_gap": "Zufallsabstand",
        "no_altitude": "keine Höhe",
        "rule_never": "Regel ohne Mail",
        "aircraft_unknown": "Flugzeugtyp unbekannt",
        "aircraft_excluded_light_aircraft": "Kleinflugzeug",
        "aircraft_excluded_helicopter": "Hubschrauber",
        "aircraft_excluded_glider": "Segelflugzeug",
        "aircraft_excluded_military": "Militärflugzeug",
    }
    return labels.get(status, status.replace("_", " "))


def email_awaiting_auto_mail(overflight: dict[str, Any]) -> bool:
    """True while auto-mail delay/selection is still open (not yet sent or skipped)."""
    if overflight.get("manual_feedback_status") == "recorded":
        return False
    if overflight.get("email_sent"):
        return False
    status = str(overflight.get("email_status") or "").strip().lower()
    if status in _EMAIL_STATUS_SENT or status in _EMAIL_STATUS_SKIP:
        return False
    if status.startswith("presence_"):
        return False
    if status in _EMAIL_STATUS_AWAITING:
        return True
    if overflight.get("email_due_at") and not status:
        return True
    if isinstance(overflight.get("email_pick"), dict) and not status:
        return True
    return False


def alert_report_label(overflight: dict[str, Any]) -> str:
    """Dashboard label: Button vs System vs pending auto-mail vs skip reason."""
    if overflight.get("manual_feedback_status") == "recorded":
        return "gemeldet (Button)"
    status = str(overflight.get("email_status") or "").strip().lower()
    if status in _EMAIL_STATUS_SENT or (
        overflight.get("email_sent") and status not in _EMAIL_STATUS_SKIP
    ):
        return "gemeldet (System)"
    if email_awaiting_auto_mail(overflight):
        return "Wird gemeldet"
    reason = alert_unreported_reason(overflight)
    if reason:
        return f"nicht gemeldet · {reason}"
    return "nicht gemeldet"


def recent_alert_row(overflight: dict[str, Any]) -> dict[str, Any]:
    """Structured row for recent alert lists on the dashboard."""
    dist = overflight.get("closest_distance_km")
    alt = overflight.get("closest_altitude_ft")
    reported = overflight.get("manual_feedback_status") == "recorded"
    return {
        "time": format_local_hhmm(overflight),
        "callsign": (overflight.get("callsign") or overflight.get("icao24") or "?").strip(),
        "aircraft_type": overflight.get("aircraft_type") or "-",
        "distance_km": round(float(dist), 1) if isinstance(dist, (int, float)) else None,
        "altitude_ft": int(alt) if isinstance(alt, (int, float)) else None,
        "reported": reported,
        "report_label": alert_report_label(overflight),
        "unreported_reason": alert_unreported_reason(overflight),
        "email_status": overflight.get("email_status"),
        "flight_id": overflight.get("id"),
        "overflight_end": overflight.get("overflight_end"),
        "rules": list(overflight.get("triggered_rules") or []),
    }


def format_recent_alert_trace(row: dict[str, Any]) -> str:
    dist_txt = f"{row['distance_km']} km" if row.get("distance_km") is not None else "? km"
    alt = row.get("altitude_ft")
    alt_txt = (
        f"{format_altitude_ft_label(alt)} ft"
        if isinstance(alt, (int, float))
        else "? ft"
    )
    return (
        f"{row.get('time') or '--:--'}  "
        f"{(row.get('callsign') or '?'):8} "
        f"{(row.get('aircraft_type') or '-'):4}  "
        f"{alt_txt:>10}  {dist_txt:>7}  "
        f"· {row.get('report_label') or 'nicht gemeldet'}"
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
    alt_txt = (
        f"{format_altitude_ft_label(altitude)} ft"
        if isinstance(altitude, (int, float))
        else "? ft"
    )
    return f"{callsign:8} {route:15} {dist_txt:8} {alt_txt:8} {ac_type}"


def format_altitude_ft_label(value: int | float) -> str:
    """Format altitude for UI/email with German thousands separator (e.g. 10.000)."""
    return f"{int(value):,}".replace(",", ".")


def round_altitude_ft_approx(value: int | float, step: int = 250) -> int:
    """Round altitude up to the next step for approximate email display."""
    numeric = float(value)
    if numeric <= 0:
        return 0
    return int(math.ceil(numeric / step) * step)


def format_altitude_ft_approx_label(value: int | float, step: int = 250) -> str:
    """Approximate altitude label with German thousands separator."""
    return format_altitude_ft_label(round_altitude_ft_approx(value, step=step))


def format_local_hhmm(overflight: dict[str, Any]) -> str:
    """Local clock time (Europe/Berlin) for list displays, e.g. 07:46."""
    instant = overflight_instant(overflight)
    if instant is None:
        return "--:--"
    return instant.astimezone(LOCAL_TZ).strftime("%H:%M")


_GERMAN_MONTHS = (
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
)


def _email_local_instant(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, datetime):
            instant = value
            if instant.tzinfo is None:
                instant = instant.replace(tzinfo=timezone.utc)
        else:
            instant = parse_iso(str(value))
    except (TypeError, ValueError):
        return None
    return instant.astimezone(LOCAL_TZ)


def _email_approx_local(value: Any) -> tuple[datetime, str] | None:
    """Return (local day after 5-min rounding, HH:MM clock)."""
    local = _email_local_instant(value)
    if local is None:
        return None
    total_minutes = local.hour * 60 + local.minute + (1 if local.second >= 30 else 0)
    rounded = int(round(total_minutes / 5) * 5)
    if rounded >= 24 * 60:
        local = local + timedelta(days=1)
        rounded = 0
    hour, minute = divmod(rounded, 60)
    clock = f"{hour}:00" if minute == 0 else f"{hour}:{minute:02d}"
    return local, clock


def format_human_local_datetime(value: Any) -> str:
    """Human German local time for emails, e.g. 'um 8:00 Uhr am 29. Juli 2026'."""
    approx = _email_approx_local(value)
    if approx is None:
        return "" if value is None or value == "" else str(value)
    local, clock = approx
    month = _GERMAN_MONTHS[local.month - 1]
    return f"um {clock} Uhr am {local.day}. {month} {local.year}"


def format_email_local_date(value: Any) -> str:
    """Numeric German date for complaint mails, e.g. '29.07.2026'."""
    approx = _email_approx_local(value)
    if approx is None:
        return ""
    local, _clock = approx
    return f"{local.day:02d}.{local.month:02d}.{local.year}"


def format_email_local_time(value: Any) -> str:
    """Approximate local clock for complaint mails, e.g. '18:05'."""
    approx = _email_approx_local(value)
    if approx is None:
        return ""
    _local, clock = approx
    return clock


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


def _normalize_email_addresses(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw = re.split(r"[,\n;]", value)
    elif isinstance(value, (list, tuple, set)):
        raw = [str(item) for item in value]
    else:
        raw = [str(value)]
    return [item.strip() for item in raw if item and item.strip()]


def _find_matching_rule(config: dict[str, Any], rules: list[str]) -> dict[str, Any] | None:
    rule_defs = {
        rule.get("name"): rule
        for rule in config.get("alert_rules", [])
        if isinstance(rule, dict) and rule.get("name")
    }
    for name in rules:
        rule = rule_defs.get(name)
        if rule is not None:
            return rule
    return None


def _email_variant(
    config: dict[str, Any],
    rules: list[str],
    *,
    rng: random.Random | None = None,
) -> str:
    email_cfg = config.get("email", {})
    templates = _email_templates(config)
    random_tone = email_cfg.get("random_tone")
    if random_tone is None:
        random_tone = _email_sampling_config(config).get("random_tone", True)
    if random_tone:
        keys = [
            key
            for key, value in templates.items()
            if isinstance(key, str) and key.strip() and isinstance(value, dict)
        ]
        if keys:
            chooser = rng.choice if rng is not None else random.choice
            return str(chooser(keys))
    matched_rule = _find_matching_rule(config, rules)
    if matched_rule:
        variant = matched_rule.get("email_template") or matched_rule.get("email_variant")
        if isinstance(variant, str) and variant.strip():
            return variant.strip()
    variant = email_cfg.get("default_template")
    if isinstance(variant, str) and variant.strip():
        return variant.strip()
    return "default"


def _email_templates(config: dict[str, Any]) -> dict[str, Any]:
    email_cfg = config.get("email", {})
    templates = email_cfg.get("templates")
    return templates if isinstance(templates, dict) else {}


def _email_dry_run_config(config: dict[str, Any]) -> dict[str, Any]:
    email_cfg = config.get("email", {})
    dry_run = email_cfg.get("dry_run")
    if isinstance(dry_run, dict):
        return dry_run
    if dry_run is True:
        return {"enabled": True}
    return {}


class _SafeFormatDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return ""


def _email_context(config: dict[str, Any], overflight: dict[str, Any], rules: list[str]) -> dict[str, Any]:
    callsign = overflight.get("callsign") or overflight.get("icao24") or "unbekannt"
    primary_rule = rules[0] if rules else ""
    email_cfg = config.get("email", {})
    altitude = overflight.get("closest_altitude_ft")
    closest_raw = overflight.get("closest_at")
    return {
        "callsign": callsign,
        "icao24": overflight.get("icao24") or "",
        "aircraft_type": overflight.get("aircraft_type") or "",
        "distance_km": overflight.get("closest_distance_km"),
        "altitude_ft": (
            format_altitude_ft_approx_label(altitude)
            if isinstance(altitude, (int, float))
            else (altitude or "")
        ),
        "speed_kts": overflight.get("closest_speed_kts"),
        "date": format_email_local_date(closest_raw),
        "time": format_email_local_time(closest_raw),
        "closest_at": format_human_local_datetime(closest_raw),
        "overflight_start": format_human_local_datetime(overflight.get("overflight_start")),
        "overflight_end": format_human_local_datetime(overflight.get("overflight_end")),
        "rule_primary": primary_rule,
        "rules_joined": "; ".join(rules),
        "rules_count": len(rules),
        "footer": str(email_cfg.get("footer") or email_cfg.get("signature") or "").strip(),
    }


def _format_template_text(template: str, context: dict[str, Any]) -> str:
    return template.format_map(_SafeFormatDict(context))


def _default_email_subject(overflight: dict[str, Any], rules: list[str]) -> str:
    return "Fluglärmmeldung"


def _default_email_body(overflight: dict[str, Any], rules: list[str]) -> str:
    muc = overflight.get("muc_related")
    if muc is True:
        muc_text = "Ja"
    elif muc is False:
        muc_text = "Nein"
    else:
        muc_text = "Unbekannt"
    dep = overflight.get("departure_icao") or "unbekannt"
    arr = overflight.get("arrival_icao") or "unbekannt"
    altitude = overflight.get("closest_altitude_ft")
    alt_txt = (
        format_altitude_ft_approx_label(altitude)
        if isinstance(altitude, (int, float))
        else altitude
    )
    lines = [
        f"Überflug:        {overflight.get('overflight_start')} – {overflight.get('overflight_end')}",
        f"Nächster Punkt:  {overflight.get('closest_distance_km')} km · "
        f"ca. {alt_txt} ft · {overflight.get('closest_speed_kts')} kn",
        f"Zeitpunkt nah:   {overflight.get('closest_at')}",
        f"ICAO24:          {overflight.get('icao24')}",
        f"Rufzeichen:      {overflight.get('callsign') or '-'}",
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


def build_email_message(
    config: dict[str, Any],
    overflight: dict[str, Any],
    rules: list[str],
    *,
    allow_external_recipients: bool = False,
    channel: Literal["internal", "external"] | None = None,
) -> dict[str, Any]:
    email_cfg = config.get("email", {})
    internal_cfg = _email_internal_config(config)
    templates = _email_templates(config)
    variant = _email_variant(config, rules)
    template = templates.get(variant) if isinstance(templates.get(variant), dict) else {}
    context = _email_context(config, overflight, rules)
    pick = overflight.get("email_pick") if isinstance(overflight.get("email_pick"), dict) else None

    sender_name = str(email_cfg.get("from_name") or "Overflight Monitor").strip()
    sender_email = str(email_cfg.get("from_email") or email_cfg.get("sender_email") or "no-reply@example.com").strip()
    reply_to_name = str(email_cfg.get("reply_to_name") or sender_name).strip()
    reply_to_email = str(email_cfg.get("reply_to_email") or sender_email).strip()

    delivery_channel = channel
    if delivery_channel is None:
        delivery_channel = "external" if allow_external_recipients else "internal"

    if delivery_channel == "external":
        recipients = _normalize_email_addresses(email_cfg.get("to") or email_cfg.get("recipient"))
        bcc = _normalize_email_addresses(email_cfg.get("bcc"))
    else:
        recipients = _normalize_email_addresses(
            internal_cfg.get("to")
            or internal_cfg.get("recipient")
            or email_cfg.get("dry_run_to")
            or email_cfg.get("dry_run_recipient")
        )
        bcc = _normalize_email_addresses(
            internal_cfg.get("bcc") or email_cfg.get("dry_run_bcc")
        )

    if pick and pick.get("subject") and pick.get("body"):
        body_template = str(pick["body"])
        subject_template = str(pick["subject"])
        variant = str(pick.get("tone") or pick.get("slot_id") or variant)
    else:
        body_template = str(
            template.get("body") or email_cfg.get("default_body") or _default_email_body(overflight, rules)
        )
        subject_template = str(
            template.get("subject")
            or email_cfg.get("default_subject")
            or _default_email_subject(overflight, rules)
        )
    body = _format_template_text(body_template, context)
    footer = str(context.get("footer") or "").strip()
    if footer and "{footer}" not in body_template:
        body = body.rstrip() + "\n\n" + footer
    subject = _format_template_text(subject_template, context)

    return {
        "from": f"{sender_name} <{sender_email}>",
        "reply_to": f"{reply_to_name} <{reply_to_email}>",
        "to": recipients,
        "bcc": bcc,
        "subject": subject,
        "body": body,
        "variant": variant,
        "dry_run": delivery_channel == "internal",
        "delivery_mode": delivery_channel,
        "channel": delivery_channel,
        "slot_id": (pick or {}).get("slot_id"),
        "tone": (pick or {}).get("tone"),
        "template_id": (pick or {}).get("template_id"),
    }


def append_email_log(
    email_log: Path,
    *,
    origin: str,
    channel: str,
    status: str,
    overflight: dict[str, Any],
    message: dict[str, Any],
    notify_path: str = "",
    detail: str = "",
) -> None:
    """Append one structured delivery line to emails.log (always, success or failure)."""
    email_log.parent.mkdir(parents=True, exist_ok=True)
    stamp = utc_now_iso()
    callsign = overflight.get("callsign") or overflight.get("icao24") or "-"
    flight_id = overflight.get("id") or "-"
    to_addrs = ", ".join(_normalize_email_addresses(message.get("to"))) or "-"
    bcc_addrs = ", ".join(_normalize_email_addresses(message.get("bcc"))) or "-"
    subject = str(message.get("subject") or "").replace("\n", " ").strip()
    line = (
        f"[{stamp}] origin={origin} channel={channel} status={status} "
        f"flight={flight_id} callsign={callsign} "
        f"to={to_addrs} bcc={bcc_addrs} "
        f"notify={notify_path or '-'} "
        f"subject={subject!r}"
    )
    if detail:
        line += f" detail={detail!r}"
    with email_log.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def read_email_log_tail(email_log: Path, *, limit: int = 40) -> dict[str, Any]:
    """Legacy helper: bounded read from EOF (no full-file ``read_text``).

    Not used on the HA poll path any more. Kept for offline tooling / tests.
    """
    limit = max(1, min(int(limit), 200))
    if not email_log.is_file():
        return {
            "count": 0,
            "shown": 0,
            "lines": [],
            "text": "_Noch keine Einträge in emails.log._",
            "path": str(email_log),
            "updated_at": utc_now_iso(),
        }
    try:
        lines = _read_text_file_tail_lines(email_log, limit=limit)
        count = _count_nonempty_lines_streaming(email_log)
    except OSError as exc:
        return {
            "count": 0,
            "shown": 0,
            "lines": [],
            "text": f"_emails.log nicht lesbar: {exc}_",
            "path": str(email_log),
            "updated_at": utc_now_iso(),
        }
    return {
        "count": count,
        "shown": len(lines),
        "lines": lines,
        "text": "\n".join(lines) if lines else "_Noch keine Einträge in emails.log._",
        "path": str(email_log),
        "updated_at": utc_now_iso(),
    }


def _count_nonempty_lines_streaming(path: Path) -> int:
    count = 0
    with path.open("rb") as fh:
        for raw in fh:
            if raw.strip():
                count += 1
    return count


def _read_text_file_tail_lines(path: Path, *, limit: int, block_size: int = 8192) -> list[str]:
    """Read up to ``limit`` nonempty text lines from the end without loading the whole file."""
    limit = max(1, int(limit))
    size = path.stat().st_size
    if size <= 0:
        return []
    collected = bytearray()
    with path.open("rb") as fh:
        pos = size
        while pos > 0 and collected.count(b"\n") <= limit + 2:
            read_size = min(block_size, pos)
            pos -= read_size
            fh.seek(pos)
            collected[:0] = fh.read(read_size)
            if pos == 0:
                break
    text = collected.decode("utf-8", errors="replace")
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-limit:]


def format_email(
    config: dict[str, Any],
    overflight: dict[str, Any],
    rules: list[str],
    message: dict[str, Any] | None = None,
) -> str:
    if message is None:
        message = build_email_message(config, overflight, rules)
    lines = [
        f"From: {message['from']}",
        f"To: {', '.join(message['to']) if message['to'] else '-'}",
    ]
    if message["bcc"]:
        lines.append(f"Bcc: {', '.join(message['bcc'])}")
    lines.extend(
        [
            f"Reply-To: {message['reply_to']}",
            f"Subject: {message['subject']}",
            f"X-Email-Variant: {message['variant']}",
            f"X-Email-Mode: {'dry-run' if message.get('dry_run') else 'normal'}",
            "",
            message["body"],
        ]
    )
    return "\n".join(lines)


def send_email_complaint(config: dict[str, Any], overflight: dict[str, Any], rules: list[str], email_log: Path) -> None:
    message = build_email_message(config, overflight, rules)
    body = format_email(config, overflight, rules, message=message)
    if not message.get("dry_run"):
        entry = f"\n{'=' * 72}\n{utc_now_iso()}\n{body}\n"
        with email_log.open("a", encoding="utf-8") as fh:
            fh.write(entry)
        log("E-Mail simuliert → siehe emails.log")
    else:
        log("E-Mail Dry-Run → nicht protokolliert")
    print(body)
    print("=" * 72, flush=True)


def complete_overflight(overflight: dict[str, Any]) -> dict[str, Any]:
    finished = deepcopy(overflight)
    finished["status"] = "completed"
    # End at the last credible sighting, not the final miss-poll wall clock.
    last_seen = finished.get("last_seen_at")
    if isinstance(last_seen, str) and last_seen.strip():
        finished["overflight_end"] = last_seen.strip()
    else:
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
    ensure_aircraft_classification(finished, config)
    finished["corridor"] = classify_corridor(finished, config)
    ensure_muc_classification(finished, config)
    if not overflight_was_airborne(finished):
        log(f"SKIP   {format_trace(finished, ac)} (nur Boden, verworfen)")
        return
    if should_keep_overflight(finished, config):
        store["completed"].append(finished)
        ensure_email_due_at(finished, config)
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
    miss_limit = exit_miss_polls(config)
    gone: list[str] = []
    for icao24, record in list(store.get("candidates", {}).items()):
        if icao24 not in seen:
            if register_adsb_miss(record) >= miss_limit:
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
    configured_radius_km = float(config["detection"]["radius_km"])
    seen: dict[str, dict[str, Any]] = {}
    for raw in aircraft:
        ac = normalize_aircraft(raw, config)
        if ac is None or ac.get("distance_km") is None:
            continue
        if float(ac["distance_km"]) > configured_radius_km:
            continue
        seen[ac["icao24"]] = ac

    current_icaos = set(seen)
    if previous_icaos is None:
        # First successful snapshot after start: baseline only — no new entries,
        # no miss counting. Still refresh any already-present legacy records so
        # last_seen_at / missed_polls are initialized on a real sighting.
        for icao24, ac in seen.items():
            if (
                ignore_light_aircraft_enabled(config)
                and not archive_excluded_aircraft_enabled(config)
                and is_light_aircraft(ac)
            ):
                continue
            if icao24 in store.get("active", {}):
                update_closest(store["active"][icao24], ac)
            elif icao24 in store.get("candidates", {}):
                update_closest(store["candidates"][icao24], ac)
        muc_hint = f" · nur {muc_icao(config)}" if muc_filter_enabled(config) else ""
        light_hint = (
            " · Heli/GA nur Archiv"
            if archive_excluded_aircraft_enabled(config)
            else " · ohne Heli/GA"
        ) if ignore_light_aircraft_enabled(config) else ""
        log(f"INIT   {len(current_icaos)} Flugzeuge im Radius – warte auf Eintritte{muc_hint}{light_hint}")
        return current_icaos

    active_logs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for icao24, ac in seen.items():
        if (
            ignore_light_aircraft_enabled(config)
            and not archive_excluded_aircraft_enabled(config)
            and is_light_aircraft(ac)
        ):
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

    miss_limit = exit_miss_polls(config)
    finished_ids: list[str] = []
    for icao24, overflight in list(store["active"].items()):
        if icao24 not in seen:
            if register_adsb_miss(overflight) >= miss_limit:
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


def email_delay_bounds(config: dict[str, Any]) -> tuple[float, float]:
    """Return (min, max) auto-mail delay in minutes.

    Prefer ``delay_after_overflight_minutes_min`` / ``_max``. If only
    ``delay_after_overflight_minutes`` is set, both bounds equal that fixed
    value (tests and legacy configs). Default range is 3–10 minutes.
    """
    email_cfg = config.get("email") if isinstance(config.get("email"), dict) else {}
    raw_min = email_cfg.get("delay_after_overflight_minutes_min")
    raw_max = email_cfg.get("delay_after_overflight_minutes_max")
    raw_fixed = email_cfg.get("delay_after_overflight_minutes")

    if raw_min is not None or raw_max is not None:
        fixed = float(raw_fixed) if raw_fixed is not None else 5.0
        lo = float(raw_min) if raw_min is not None else fixed
        hi = float(raw_max) if raw_max is not None else fixed
    elif raw_fixed is not None:
        lo = hi = float(raw_fixed)
    else:
        lo, hi = 3.0, 10.0

    if lo < 0:
        lo = 0.0
    if hi < 0:
        hi = 0.0
    if lo > hi:
        lo, hi = hi, lo
    return lo, hi


def ensure_email_due_at(
    overflight: dict[str, Any],
    config: dict[str, Any],
    *,
    rng: random.Random | None = None,
) -> str | None:
    """Assign a one-shot due timestamp after overflight end (random within bounds)."""
    existing = overflight.get("email_due_at")
    if existing:
        return str(existing)

    end = overflight.get("overflight_end")
    if not end:
        return None

    lo, hi = email_delay_bounds(config)
    picker = rng if rng is not None else random
    delay_minutes = float(lo if lo == hi else picker.uniform(lo, hi))
    try:
        end_ts = parse_iso(str(end)).timestamp()
    except Exception:  # noqa: BLE001
        return None

    due_at = datetime.fromtimestamp(end_ts + delay_minutes * 60.0, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    overflight["email_delay_minutes"] = round(delay_minutes, 2)
    overflight["email_due_at"] = due_at
    overflight["updated_at"] = utc_now_iso()
    return due_at


def mark_email_processed(
    overflight: dict[str, Any],
    *,
    status: str,
    sent: bool = True,
) -> None:
    """Persist email outcome on the overflight record."""
    overflight["email_sent"] = bool(sent)
    overflight["email_status"] = status
    overflight["email_sent_at"] = utc_now_iso() if sent else overflight.get("email_sent_at")
    overflight["updated_at"] = utc_now_iso()
    pick = overflight.pop("email_pick", None)
    if sent and isinstance(pick, dict):
        if pick.get("slot_id"):
            overflight["email_slot_id"] = pick["slot_id"]
        if pick.get("tone"):
            overflight["email_tone"] = pick["tone"]
        if pick.get("template_id"):
            overflight["email_template_id"] = pick["template_id"]
        if pick.get("altitude_tier"):
            overflight["email_altitude_tier"] = pick["altitude_tier"]
        if pick.get("disposition") or pick.get("altitude_tier"):
            overflight["email_disposition"] = pick.get("disposition") or pick.get(
                "altitude_tier"
            )


def record_manual_feedback(
    overflight: dict[str, Any],
    *,
    feedback_type: str = "disturbed",
    source: str,
    at: str | None = None,
) -> dict[str, Any]:
    """Persist subjective feedback on the flight, independent of mail delivery.

    Repeated presses overwrite type/source/timestamp and increment
    ``manual_feedback_count`` (documented overwrite rule for pattern analysis).
    """
    when = at or utc_now_iso()
    feedback_type = str(feedback_type or "disturbed").strip() or "disturbed"
    source = str(source or "").strip() or "unknown"
    previous = overflight.get("manual_feedback_status")
    try:
        count = int(overflight.get("manual_feedback_count") or 0)
    except (TypeError, ValueError):
        count = 0
    if previous == "recorded" or count > 0:
        count = max(count, 1) + 1
    else:
        count = 1
    overflight["manual_feedback_status"] = "recorded"
    overflight["manual_feedback_type"] = feedback_type
    overflight["manual_feedback_at"] = when
    overflight["manual_feedback_source"] = source
    overflight["manual_feedback_count"] = count
    overflight["updated_at"] = when
    return {
        "status": "recorded",
        "type": feedback_type,
        "at": when,
        "source": source,
        "count": count,
        "flight_id": overflight.get("id"),
        "callsign": overflight.get("callsign") or overflight.get("icao24"),
    }


MANUAL_TRIGGER_MAX_AGE_MINUTES = 15
MANUAL_TRIGGER_COOLDOWN_SECONDS = 30


def overflight_reference_instant(overflight: dict[str, Any]) -> datetime | None:
    """Best timestamp for manual-button freshness (closest, else end, else start)."""
    for key in ("closest_at", "overflight_end", "overflight_start", "updated_at"):
        raw = overflight.get(key)
        if not raw:
            continue
        try:
            return parse_iso(str(raw))
        except Exception:  # noqa: BLE001
            continue
    return None


def overflight_within_manual_window(
    overflight: dict[str, Any],
    *,
    now: datetime | None = None,
    max_age_minutes: float = MANUAL_TRIGGER_MAX_AGE_MINUTES,
) -> bool:
    """True when the flight is recent enough for full button trigger (feedback+mail)."""
    when = overflight_reference_instant(overflight)
    if when is None:
        return False
    clock = now if now is not None else utc_now()
    age_minutes = (clock - when).total_seconds() / 60.0
    return 0.0 <= age_minutes <= float(max_age_minutes)


def manual_overflight_selection_key(item: dict[str, Any]) -> tuple[float, float, float]:
    """Sort key for button fallback: lower, closer, then newer."""
    altitude = item.get("last_altitude_ft", item.get("closest_altitude_ft"))
    distance = item.get("last_distance_km", item.get("closest_distance_km"))
    updated = item.get("updated_at") or item.get("overflight_end") or item.get("closest_at")
    try:
        ts = float(parse_iso(str(updated)).timestamp()) if updated else 0.0
    except Exception:  # noqa: BLE001
        ts = 0.0
    alt_sort = float(altitude) if isinstance(altitude, (int, float)) else 999999.0
    dist_sort = float(distance) if isinstance(distance, (int, float)) else 999999.0
    return (alt_sort, dist_sort, -ts)


def pick_manual_feedback_overflight(
    candidates: list[dict[str, Any]],
    *,
    last_alert: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Prefer last alert (dashboard button), else rule hits, else lowest/closest."""
    if last_alert is not None:
        return last_alert
    if not candidates:
        return None
    unique: dict[str, dict[str, Any]] = {}
    for item in candidates:
        key = str(item.get("id") or id(item))
        unique.setdefault(key, item)
    pool = list(unique.values())
    alerted = [item for item in pool if item.get("triggered_rules")]
    return sorted(alerted or pool, key=manual_overflight_selection_key)[0]


def manual_trigger_in_cooldown(
    overflight: dict[str, Any],
    *,
    now: datetime | None = None,
    cooldown_seconds: float = MANUAL_TRIGGER_COOLDOWN_SECONDS,
) -> bool:
    """True when this flight was already button-triggered within the debounce window."""
    raw = overflight.get("manual_feedback_at")
    if not raw:
        return False
    try:
        when = parse_iso(str(raw))
    except Exception:  # noqa: BLE001
        return False
    clock = now if now is not None else utc_now()
    return (clock - when).total_seconds() < float(cooldown_seconds)


def suppress_pending_emails(
    store: dict[str, Any],
    *,
    reason: str = "suppressed_before_auto_mail",
) -> int:
    """Mark unfinished email debt so re-enabling mail does not flood backlog.

    Used at startup and when Master/Extern (or Intern) flips back to on: only
    overflights that complete after that moment remain eligible for auto-mail.
    """
    count = 0
    for overflight in store.get("completed", []):
        if overflight.get("email_sent"):
            continue
        mark_email_processed(overflight, status=reason, sent=True)
        count += 1
    return count


def due_email_overflights(
    config: dict[str, Any],
    store: dict[str, Any],
    *,
    now: float | None = None,
    rng: random.Random | None = None,
    on_decision: Any | None = None,
) -> list[dict[str, Any]]:
    """Completed overflights whose delay window has elapsed and mail is pending."""
    if not emails_enabled(config):
        return []
    clock = time.time() if now is None else now
    due: list[dict[str, Any]] = []

    def _decide(overflight: dict[str, Any], status: str, code: str) -> None:
        if on_decision is None:
            return
        try:
            on_decision(overflight, status=status, result_code=code)
        except Exception:  # noqa: BLE001
            pass

    for overflight in store.get("completed", []):
        if overflight.get("email_sent"):
            continue
        # Persist retry backoff across polls / restarts.
        retry_at = overflight.get("email_next_retry_at")
        if retry_at:
            try:
                if clock < parse_iso(str(retry_at)).timestamp():
                    continue
            except Exception:  # noqa: BLE001
                mark_email_processed(
                    overflight,
                    status="failed_terminal",
                    sent=True,
                )
                overflight["email_error_code"] = "invalid_next_retry_at"
                _decide(overflight, "failed_terminal", "invalid_next_retry_at")
                continue
        due_at = ensure_email_due_at(overflight, config, rng=rng)
        if not due_at:
            # Existing sticky but unparsable due stamp.
            sticky = overflight.get("email_due_at")
            if sticky:
                mark_email_processed(
                    overflight,
                    status="failed_terminal",
                    sent=True,
                )
                overflight["email_error_code"] = "invalid_email_due_at"
                _decide(overflight, "failed_terminal", "invalid_email_due_at")
            continue
        try:
            due_ts = parse_iso(due_at).timestamp()
        except Exception:  # noqa: BLE001
            mark_email_processed(
                overflight,
                status="failed_terminal",
                sent=True,
            )
            overflight["email_error_code"] = "invalid_email_due_at"
            _decide(overflight, "failed_terminal", "invalid_email_due_at")
            continue
        if clock < due_ts:
            continue
        due.append(overflight)
    return due


def process_emails(
    config: dict[str, Any],
    store: dict[str, Any],
    email_log: Path,
    *,
    deliver: Any | None = None,
    state_getter: Any = None,
    rng: random.Random | None = None,
    on_decision: Any | None = None,
) -> int:
    """Process due complaint mails.

    ``deliver(overflight, rules) -> bool`` is optional. When provided (HA path),
    True marks the flight processed; False leaves it pending for retry.
    Without ``deliver``, the CLI dry-run printer is used.
    ``on_decision(overflight, status=..., result_code=...)`` records terminal
    selection/suppression outcomes for the structured audit.
    """
    if not emails_enabled(config):
        return 0
    processed = 0
    getter = state_getter if state_getter is not None else _state_sink

    def _decide(overflight: dict[str, Any], status: str, code: str) -> None:
        if on_decision is None:
            return
        try:
            on_decision(overflight, status=status, result_code=code)
        except Exception:  # noqa: BLE001
            pass

    for overflight in due_email_overflights(
        config, store, rng=rng, on_decision=on_decision
    ):
        rules = evaluate_rules(config, overflight)
        overflight["triggered_rules"] = rules
        if not rules:
            log(
                f"KEIN MAIL {overflight.get('callsign') or overflight['icao24']:8} "
                f"(keine Regel ausgelöst)"
            )
            mark_email_processed(overflight, status="not_selected", sent=True)
            _decide(overflight, "not_selected", "no_rules")
            processed += 1
            continue

        slot_decision = prepare_slot_email(
            config,
            store,
            overflight,
            state_getter=getter,
            rng=rng,
            rules=rules,
        )
        if slot_decision.action == "defer":
            expires_raw = overflight.get("email_defer_expires_at")
            if not expires_raw:
                presence_cfg = _email_presence_config(config)
                try:
                    ttl_hours = float(presence_cfg.get("defer_expires_hours") or 12)
                except (TypeError, ValueError):
                    ttl_hours = 12.0
                ttl_hours = max(0.25, min(ttl_hours, 72.0))
                expires = datetime.now(timezone.utc) + timedelta(hours=ttl_hours)
                overflight["email_defer_expires_at"] = expires.strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                )
                overflight["updated_at"] = utc_now_iso()
                expires_raw = overflight["email_defer_expires_at"]
            try:
                expires_ts = parse_iso(str(expires_raw)).timestamp()
            except Exception:  # noqa: BLE001
                mark_email_processed(
                    overflight,
                    status="failed_terminal",
                    sent=True,
                )
                overflight["email_error_code"] = "invalid_defer_expires_at"
                _decide(overflight, "failed_terminal", "invalid_defer_expires_at")
                processed += 1
                continue
            if time.time() >= expires_ts:
                mark_email_processed(overflight, status="expired", sent=True)
                overflight["email_error_code"] = "defer_expired"
                _decide(overflight, "expired", "defer_expired")
                processed += 1
                log(
                    f"MAIL EXPIRED {overflight.get('callsign') or overflight.get('icao24')} "
                    f"({slot_decision.reason})"
                )
                continue
            log(
                f"MAIL WAIT {overflight.get('callsign') or overflight.get('icao24')} "
                f"({slot_decision.reason})"
            )
            continue
        if slot_decision.action == "skip" and slot_decision.reason != "slots_disabled":
            mark_email_processed(overflight, status=slot_decision.reason, sent=True)
            _decide(overflight, "not_selected", str(slot_decision.reason or "skipped"))
            processed += 1
            log(
                f"MAIL SKIP {overflight.get('callsign') or overflight.get('icao24')} "
                f"({slot_decision.reason})"
            )
            continue

        if slot_decision.action == "send":
            apply_email_pick(overflight, slot_decision)

        if deliver is not None:
            try:
                ok = bool(deliver(overflight, rules))
            except Exception as exc:  # noqa: BLE001
                log(f"MAIL FAIL {overflight.get('callsign') or overflight.get('icao24')}: {exc}")
                ok = False
            if not ok:
                overflight.pop("email_pick", None)
                overflight.pop("email_altitude_tier", None)
                overflight.pop("email_disposition", None)
            if ok:
                processed += 1
            continue

        send_email_complaint(config, overflight, rules, email_log)
        mark_email_processed(
            overflight,
            status="internal_dry_run" if _email_dry_run_config(config).get("enabled") else "legacy_cli",
            sent=True,
        )
        processed += 1
    return processed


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
        "observation_distance_km_lt": cal.get(
            "observation_distance_km_lt",
            cal.get("audible_far_distance_km_lt", 12),
        ),
        "observation_altitude_ft_lt": cal.get(
            "observation_altitude_ft_lt",
            cal.get("audible_far_altitude_ft_lt", 5000),
        ),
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


def classify_corridor(overflight: dict[str, Any], config: dict[str, Any]) -> str:
    """Return core, outer-low observation, or outside.

    ``outer_low_observation`` is intentionally analytics-only. Email
    eligibility is still determined exclusively by alert rules.
    """
    if in_corridor(overflight, config):
        return "core"
    cal = calibration_settings(config)
    dist = overflight.get("closest_distance_km")
    alt = overflight.get("closest_altitude_ft")
    if (
        overflight_was_airborne(overflight)
        and isinstance(dist, (int, float))
        and float(dist) <= float(cal["observation_distance_km_lt"])
        and isinstance(alt, int)
        and alt < int(cal["observation_altitude_ft_lt"])
    ):
        return "outer_low_observation"
    return "outside"


def evaluate_overflight_decision(
    config: dict[str, Any],
    store: dict[str, Any],
    overflight: dict[str, Any],
    *,
    seed: Any = 0,
    state_getter: Any = None,
) -> dict[str, Any]:
    """Pure replay of classification, corridor, rules and mail selection.

    The input record and store are never modified. No delivery, audit write or
    archive persistence is reachable from this function.
    """
    candidate = deepcopy(overflight)
    classification = ensure_aircraft_classification(candidate, config)
    corridor = classify_corridor(candidate, config)
    candidate["corridor"] = corridor
    rules = evaluate_rules(config, candidate)
    if rules:
        decision = prepare_slot_email(
            config,
            store,
            candidate,
            state_getter=state_getter,
            rng=random.Random(seed),
            rules=rules,
        )
    else:
        decision = EmailSlotDecision(action="skip", reason="no_rules")
    disposition = resolve_email_disposition(config, rules) if rules else "never"
    return {
        "flight_id": candidate.get("id"),
        "icao24": candidate.get("icao24"),
        "callsign": candidate.get("callsign"),
        "aircraft_type": candidate.get("aircraft_type"),
        "category": candidate.get("category"),
        "aircraft_classification": classification.code,
        "classification_reason": classification.reason,
        "classification_rule_version": classification.rule_version,
        "automatic_email_eligible": classification.email_allowed,
        "corridor": corridor,
        "matched_rules": rules,
        "email_disposition": disposition,
        "decision": decision.action,
        "decision_reason": decision.reason,
        "slot_id": decision.slot_id,
        "tone": decision.tone,
        "template_id": decision.template_id,
    }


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
    """Structured corridor/calibration stats (K-Block / HA dashboard).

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
        ensure_aircraft_classification(overflight, config)
        overflight["corridor"] = classify_corridor(overflight, config)
        ensure_muc_classification(overflight, config)
    near = [o for o in overflights if near_corridor_distance(o, config)]
    corridor = [o for o in near if in_corridor(o, config)]
    eligible_corridor = [o for o in corridor if o.get("automatic_email_eligible") is True]
    unknown_corridor = [o for o in corridor if o.get("aircraft_classification") == "unknown"]
    excluded_corridor = [
        o
        for o in corridor
        if str(o.get("aircraft_classification") or "").startswith("excluded_")
    ]
    outer_low = [o for o in overflights if o.get("corridor") == "outer_low_observation"]
    outer_low_eligible = [o for o in outer_low if o.get("automatic_email_eligible") is True]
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
    corridor_alt_label = format_altitude_ft_label(corridor_alt)
    bands = [
        (0, 5000, "0–5.000 ft"),
        (5000, 8000, "5–8.000 ft"),
        (8000, corridor_alt, f"8–{corridor_alt_label} ft"),
        (corridor_alt, None, f"> {corridor_alt_label} ft"),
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

    classification_counts = Counter(
        str(o.get("aircraft_classification") or "unknown") for o in overflights
    )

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
            "observation_distance_km_lt": cal["observation_distance_km_lt"],
            "observation_altitude_ft_lt": cal["observation_altitude_ft_lt"],
        },
        "airborne_total": len(overflights),
        "corridor_total": len(corridor),
        "corridor_eligible_total": len(eligible_corridor),
        "corridor_excluded_total": len(excluded_corridor),
        "corridor_unknown_total": len(unknown_corridor),
        "outer_low_total": len(outer_low),
        "outer_low_eligible_total": len(outer_low_eligible),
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
        "aircraft_classifications": [
            {"name": name, "count": count}
            for name, count in sorted(classification_counts.items())
        ],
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


WEEKDAY_LABELS_DE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def statistics_settings(config: dict[str, Any]) -> dict[str, int]:
    raw = config.get("statistics")
    if not isinstance(raw, dict):
        raw = {}
    lookback = int(raw.get("lookback_days", 30) or 30)
    weeks = int(raw.get("week_count", 12) or 12)
    return {
        "lookback_days": max(7, min(lookback, 366)),
        "week_count": max(4, min(weeks, 52)),
    }


def _altitude_bucket_stats(flights: list[dict[str, Any]]) -> dict[str, Any]:
    alts = [
        int(o["closest_altitude_ft"])
        for o in flights
        if isinstance(o.get("closest_altitude_ft"), int)
    ]
    if not alts:
        return {
            "count": len(flights),
            "alt_min_ft": None,
            "alt_avg_ft": None,
            "alt_max_ft": None,
        }
    return {
        "count": len(flights),
        "alt_min_ft": min(alts),
        "alt_avg_ft": int(round(sum(alts) / len(alts))),
        "alt_max_ft": max(alts),
    }


def _ha_safe_count(value: int) -> str:
    """HA/AppDaemon drops numeric 0 in nested state attributes; keep as string."""
    return str(int(value))


def _iso_week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def collect_corridor_breakdown(
    config: dict[str, Any],
    store: dict[str, Any],
    *,
    lookback_days: int | None = None,
    week_count: int | None = None,
) -> dict[str, Any]:
    """Aggregate corridor flights by hour, weekday and ISO week for HA charts.

    Uses Europe/Berlin local time of each overflight instant. Altitude stats are
    arithmetic mean / min / max of ``closest_altitude_ft`` within each bucket.

    Hour profile extras for Tagesgang charts:
    - ``avg_per_day``: mean flights per clock-hour over the last ``days`` full
      calendar days (excluding today)
    - ``today_count``: flights in that clock-hour on ``today``
    """
    settings = statistics_settings(config)
    days = int(lookback_days) if lookback_days is not None else settings["lookback_days"]
    weeks = int(week_count) if week_count is not None else settings["week_count"]
    days = max(7, min(days, 366))
    weeks = max(4, min(weeks, 52))

    today = local_today()
    start_day = today - timedelta(days=days - 1)
    # Hour-profile bars: mean over the last ``days`` full days (excluding today).
    baseline_start = today - timedelta(days=days)
    baseline_end = today - timedelta(days=1)
    baseline_day_count = days
    cal = calibration_settings(config)

    corridor: list[dict[str, Any]] = []
    near: list[dict[str, Any]] = []
    for overflight in iter_store_overflights(store):
        if not overflight_was_airborne(overflight):
            continue
        local_day = overflight_local_date(overflight)
        # Include one extra day before ``start_day`` so hour averages cover ``days``
        # full calendar days excluding today.
        if local_day is None or local_day < baseline_start or local_day > today:
            continue
        if near_corridor_distance(overflight, config):
            near.append(overflight)
            if in_corridor(overflight, config):
                corridor.append(overflight)

    by_hour_groups: list[list[dict[str, Any]]] = [[] for _ in range(24)]
    by_hour_baseline_groups: list[list[dict[str, Any]]] = [[] for _ in range(24)]
    by_hour_today_groups: list[list[dict[str, Any]]] = [[] for _ in range(24)]
    by_weekday_groups: list[list[dict[str, Any]]] = [[] for _ in range(7)]
    # Heatmap: weekday (0=Mo … 6=So) × hour (0…23).
    by_weekday_hour: list[list[int]] = [[0] * 24 for _ in range(7)]
    weekday_day_counts = [0] * 7
    cursor = start_day
    while cursor <= today:
        weekday_day_counts[cursor.weekday()] += 1
        cursor += timedelta(days=1)

    for overflight in corridor:
        local_dt = overflight_local_datetime(overflight)
        if local_dt is None:
            continue
        local_day = local_dt.date()
        in_reported_window = local_day >= start_day
        if in_reported_window:
            by_hour_groups[local_dt.hour].append(overflight)
            by_weekday_groups[local_dt.weekday()].append(overflight)
            by_weekday_hour[local_dt.weekday()][local_dt.hour] += 1
        if local_day == today:
            by_hour_today_groups[local_dt.hour].append(overflight)
        elif baseline_start <= local_day <= baseline_end:
            by_hour_baseline_groups[local_dt.hour].append(overflight)

    by_hour: list[dict[str, Any]] = []
    for hour in range(24):
        stats = _altitude_bucket_stats(by_hour_groups[hour])
        baseline_stats = _altitude_bucket_stats(by_hour_baseline_groups[hour])
        today_stats = _altitude_bucket_stats(by_hour_today_groups[hour])
        avg_per_day = round(baseline_stats["count"] / baseline_day_count, 2)
        by_hour.append(
            {
                # Strings: HA/AppDaemon drop numeric 0 from nested attributes.
                "hour": _ha_safe_count(hour),
                "label": f"{hour:02d}",
                "count": _ha_safe_count(stats["count"]),
                "avg_per_day": str(avg_per_day),
                "today_count": _ha_safe_count(today_stats["count"]),
                "alt_min_ft": stats["alt_min_ft"],
                "alt_avg_ft": stats["alt_avg_ft"],
                "alt_max_ft": stats["alt_max_ft"],
                "today_alt_avg_ft": today_stats["alt_avg_ft"],
            }
        )

    by_weekday: list[dict[str, Any]] = []
    for weekday in range(7):
        stats = _altitude_bucket_stats(by_weekday_groups[weekday])
        day_n = weekday_day_counts[weekday] or 1
        by_weekday.append(
            {
                "weekday": _ha_safe_count(weekday),
                "label": WEEKDAY_LABELS_DE[weekday],
                "avg_per_day": str(round(stats["count"] / day_n, 1)),
                "days_in_window": _ha_safe_count(weekday_day_counts[weekday]),
                "count": _ha_safe_count(stats["count"]),
                "alt_min_ft": stats["alt_min_ft"],
                "alt_avg_ft": stats["alt_avg_ft"],
                "alt_max_ft": stats["alt_max_ft"],
            }
        )

    # ISO weeks ending at the week that contains ``today``.
    this_week_start = _iso_week_start(today)
    week_starts = [
        this_week_start - timedelta(weeks=offset) for offset in range(weeks - 1, -1, -1)
    ]
    by_week_groups: dict[date, list[dict[str, Any]]] = {ws: [] for ws in week_starts}
    corridor_reported = [
        overflight
        for overflight in corridor
        if (overflight_local_date(overflight) or baseline_start) >= start_day
    ]
    near_reported = [
        overflight
        for overflight in near
        if (overflight_local_date(overflight) or baseline_start) >= start_day
    ]
    for overflight in corridor_reported:
        local_day = overflight_local_date(overflight)
        if local_day is None:
            continue
        week_start = _iso_week_start(local_day)
        if week_start in by_week_groups:
            by_week_groups[week_start].append(overflight)

    by_week: list[dict[str, Any]] = []
    for week_start in week_starts:
        iso = week_start.isocalendar()
        stats = _altitude_bucket_stats(by_week_groups[week_start])
        by_week.append(
            {
                "week_start": week_start.isoformat(),
                "iso_year": iso.year,
                "iso_week": iso.week,
                "label": f"KW{iso.week:02d}",
                "count": _ha_safe_count(stats["count"]),
                "alt_min_ft": stats["alt_min_ft"],
                "alt_avg_ft": stats["alt_avg_ft"],
                "alt_max_ft": stats["alt_max_ft"],
            }
        )

    corridor_alt = int(cal["corridor_altitude_ft_lt"])
    corridor_alt_label = format_altitude_ft_label(corridor_alt)
    band_defs = [
        (0, 5000, "0–5.000 ft"),
        (5000, 8000, "5–8.000 ft"),
        (8000, corridor_alt, f"8–{corridor_alt_label} ft"),
        (corridor_alt, None, f"> {corridor_alt_label} ft"),
    ]
    altitude_bands: list[dict[str, Any]] = []
    for lo, hi, label in band_defs:
        count = 0
        for overflight in near_reported:
            alt = overflight.get("closest_altitude_ft")
            if not isinstance(alt, int):
                continue
            if hi is None:
                if alt >= lo:
                    count += 1
            elif lo <= alt < hi:
                count += 1
        altitude_bands.append({"label": label, "count": _ha_safe_count(count)})

    overall = _altitude_bucket_stats(corridor_reported)
    return {
        "lookback_days": days,
        "week_count": weeks,
        "period_start": start_day.isoformat(),
        "period_end": today.isoformat(),
        "period": (
            f"{start_day.isoformat()} – {today.isoformat()} "
            f"({days} Tage, Europe/Berlin)"
        ),
        "hour_baseline_start": baseline_start.isoformat(),
        "hour_baseline_end": baseline_end.isoformat(),
        "hour_baseline_days": baseline_day_count,
        "corridor_total": overall["count"],
        "alt_min_ft": overall["alt_min_ft"],
        "alt_avg_ft": overall["alt_avg_ft"],
        "alt_max_ft": overall["alt_max_ft"],
        "by_hour": by_hour,
        "by_weekday": by_weekday,
        "by_week": by_week,
        # Nested ints are fine for charts (missing count ⇒ 0 in JS). Flat lists and
        # the heatmap matrix use strings so HA/AppDaemon do not drop zeros.
        "by_weekday_hour": [[_ha_safe_count(v) for v in row] for row in by_weekday_hour],
        "altitude_bands": altitude_bands,
        # Flat series for ApexCharts data_generator convenience.
        "by_hour_count": [_ha_safe_count(row["count"]) for row in by_hour],
        "by_hour_avg_per_day": [row["avg_per_day"] for row in by_hour],
        "by_hour_today_count": [row["today_count"] for row in by_hour],
        "by_hour_alt_avg": [
            "" if row["alt_avg_ft"] is None else _ha_safe_count(row["alt_avg_ft"])
            for row in by_hour
        ],
        "by_hour_labels": [row["label"] for row in by_hour],
        "by_weekday_count": [_ha_safe_count(row["count"]) for row in by_weekday],
        "by_weekday_avg_per_day": [str(row["avg_per_day"]) for row in by_weekday],
        "by_weekday_alt_avg": [
            "" if row["alt_avg_ft"] is None else _ha_safe_count(row["alt_avg_ft"])
            for row in by_weekday
        ],
        "by_weekday_labels": [row["label"] for row in by_weekday],
        "by_week_count": [_ha_safe_count(row["count"]) for row in by_week],
        "by_week_alt_min": [
            "" if row["alt_min_ft"] is None else _ha_safe_count(row["alt_min_ft"])
            for row in by_week
        ],
        "by_week_alt_avg": [
            "" if row["alt_avg_ft"] is None else _ha_safe_count(row["alt_avg_ft"])
            for row in by_week
        ],
        "by_week_alt_max": [
            "" if row["alt_max_ft"] is None else _ha_safe_count(row["alt_max_ft"])
            for row in by_week
        ],
        "by_week_labels": [row["label"] for row in by_week],
        "altitude_band_labels": [row["label"] for row in altitude_bands],
        "altitude_band_counts": [_ha_safe_count(row["count"]) for row in altitude_bands],
    }


def run_once(
    config: dict[str, Any],
    store: dict[str, Any],
    opensky: OpenSkyClient,
    email_log: Path,
    error_log: ErrorLog,
    previous_icaos: set[str] | None,
    *,
    process_email: bool = True,
) -> tuple[set[str] | None, AdsbFetchResult]:
    fetch_result = fetch_adsb_aircraft(config, error_log)
    if not fetch_result.ok:
        log(f"POLL   adsb.lol übersprungen ({fetch_result.error_code})")
        process_enrichment(config, store, opensky)
        if process_email:
            process_emails(config, store, email_log)
        print_status(config, store)
        return previous_icaos, fetch_result

    log(f"POLL   adsb.lol → {len(fetch_result.aircraft)} Flugzeuge im Radius")
    current_icaos = process_detection(
        config,
        store,
        fetch_result.aircraft,
        previous_icaos,
        opensky,
    )
    process_enrichment(config, store, opensky)
    if process_email:
        process_emails(config, store, email_log)
    print_status(config, store)
    return current_icaos, fetch_result


def merge_config(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    return deep_merge_config(base, overrides)


class OverflightMonitorRunner:
    """Headless poll loop for AppDaemon and other non-interactive hosts."""

    def __init__(
        self,
        config_path: Path | None = None,
        *,
        engine_dir: Path | None = None,
        project_dir: Path | None = None,
        config_overrides: dict[str, Any] | None = None,
        persist: str = "file",
    ) -> None:
        if project_dir is not None:
            configure_sinks(project_dir=project_dir)
        if engine_dir is None:
            if config_path is not None:
                engine_dir = Path(config_path).parent
            else:
                engine_dir = SCRIPT_DIR
        self.engine_dir = Path(engine_dir)
        self.config_path = Path(config_path) if config_path is not None else self.engine_dir / CONFIG_LEGACY_NAME
        bundle = load_config_bundle(self.engine_dir, preferred_path=config_path)
        self.config = bundle.config
        self.config_mode = bundle.mode
        if config_overrides:
            self.config = merge_config(self.config, config_overrides)
        self.site_status = evaluate_site_config(
            self.config,
            engine_dir=self.engine_dir,
            config_mode=bundle.mode,
        )
        self.persist = persist  # file | ha
        self.db_path = resolve_path(self.config, "database")
        self.email_log = resolve_path(self.config, "email_log")
        self.error_log_path = resolve_path(self.config, "error_log")
        self.error_log = ErrorLog(self.error_log_path)
        coverage_raw = self.config.get("paths", {}).get("poll_coverage")
        self.poll_coverage: PollCoverageTracker | None = None
        if coverage_raw:
            self.poll_coverage = PollCoverageTracker(
                resolve_path(self.config, "poll_coverage"),
                int(self.config.get("detection", {}).get("poll_interval_seconds", 15)),
            )
        self.store = load_store(self.db_path) if self.persist == "file" else empty_store()
        self._new_completed: list[dict[str, Any]] = []
        opensky_cfg = self.config.get("opensky", {})
        self.opensky = OpenSkyClient(
            opensky_cfg.get("client_id", ""),
            opensky_cfg.get("client_secret", ""),
            error_log=self.error_log,
        )
        self.previous_icaos: set[str] | None = None
        self.last_adsb_fetch: AdsbFetchResult | None = None
        self.last_adsb_fetch_at: str | None = None
        if not self.site_status.ok:
            self.error_log.write(
                f"Site-Config gesperrt ({self.site_status.code}): {self.site_status.detail}"
            )

    def load_completed(self, completed: list[dict[str, Any]]) -> None:
        """Hydrate completed overflights (HA archive / migration)."""
        self.store["completed"] = list(completed)

    def poll(self) -> dict[str, Any]:
        before_ids = {item.get("id") for item in self.store.get("completed", [])}
        try:
            if not self.site_status.ok:
                self.last_adsb_fetch = AdsbFetchResult(
                    "error",
                    [],
                    "site_misconfigured",
                    self.site_status.detail,
                )
                self.last_adsb_fetch_at = utc_now_iso()
            else:
                self.previous_icaos, fetch_result = run_once(
                    self.config,
                    self.store,
                    self.opensky,
                    self.email_log,
                    self.error_log,
                    self.previous_icaos,
                    # HA wrapper owns real notify delivery; file/CLI keeps the printer.
                    process_email=(self.persist != "ha"),
                )
                self.last_adsb_fetch = fetch_result
                self.last_adsb_fetch_at = utc_now_iso()
        except Exception as exc:
            self.error_log.write(f"Unerwarteter Fehler im Poll-Zyklus: {exc}")
            self.last_adsb_fetch = AdsbFetchResult(
                "error",
                [],
                "poll_exception",
                type(exc).__name__,
            )
            self.last_adsb_fetch_at = utc_now_iso()
        if self.poll_coverage is not None and self.last_adsb_fetch is not None:
            try:
                self.poll_coverage.record(
                    self.last_adsb_fetch,
                    at=parse_iso(self.last_adsb_fetch_at) if self.last_adsb_fetch_at else None,
                )
            except Exception as exc:  # noqa: BLE001
                self.error_log.write(f"Poll-Abdeckung speichern fehlgeschlagen: {exc}")
        self._new_completed = [
            item
            for item in self.store.get("completed", [])
            if item.get("id") not in before_ids
        ]
        if self.persist == "file":
            save_store(self.db_path, self.store)
        return collect_statistics(self.config, self.store)

    def poll_coverage_today(self) -> dict[str, Any]:
        if self.poll_coverage is None:
            return {
                "day": local_today().isoformat(),
                "source": "adsb.lol",
                "coverage_percent": None,
            }
        return self.poll_coverage.summary()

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

    def corridor_breakdown(
        self,
        *,
        lookback_days: int | None = None,
        week_count: int | None = None,
    ) -> dict[str, Any]:
        return collect_corridor_breakdown(
            self.config,
            self.store,
            lookback_days=lookback_days,
            week_count=week_count,
        )
