"""
PoingAir – backward-compatible AppDaemon entry point.

Delegates to the generic Overflight Monitor app with legacy defaults so existing
Home Assistant installs keep sensor.poingair_* entities and poingair_* events.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_app_dir = Path(__file__).resolve().parent
_parent = _app_dir.parent
if str(_parent) not in sys.path:
    sys.path.insert(0, str(_parent))

try:
    from overflight_monitor.overflight_monitor import OverflightMonitor
except ImportError:
    _base_path = _app_dir / "_base.py"
    if not _base_path.is_file():
        _base_path = _parent / "overflight_monitor" / "overflight_monitor.py"
    _spec = importlib.util.spec_from_file_location("overflight_monitor_base", _base_path)
    if _spec is None or _spec.loader is None:
        raise ImportError(
            "Overflight Monitor base app not found. Run appdaemon/install.sh."
        ) from None
    _module = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_module)
    OverflightMonitor = _module.OverflightMonitor

_LEGACY_DEFAULTS = {
    "entity_prefix": "sensor.poingair",
    "display_name": "PoingAir",
    "app_slug": "poingair",
    "storage_basename": "poingair_overflights",
}


class PoingAir(OverflightMonitor):
    def initialize(self) -> None:
        for key, value in _LEGACY_DEFAULTS.items():
            if not str(self.args.get(key, "")).strip():
                self.args[key] = value
        super().initialize()
