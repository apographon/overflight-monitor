#!/usr/bin/env python3
"""Replay archived overflights without sending or persisting anything."""

from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import importlib.util
import json
import sys
import types
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
ENGINE_DIR = ROOT / "apps" / "overflight_monitor" / "engine"
ENGINE_PATH = ENGINE_DIR / "overflight_monitor.py"


def load_engine() -> Any:
    try:
        import hassapi  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        hassapi = types.ModuleType("hassapi")
        hassapi.Hass = object
        sys.modules["hassapi"] = hassapi
    spec = importlib.util.spec_from_file_location("overflight_replay_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Engine kann nicht geladen werden: {ENGINE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="Read-only replay der Flug- und Mailentscheidung",
    )
    result.add_argument("archive", type=Path, help="Home-Assistant-.storage-Archiv")
    result.add_argument(
        "--config",
        type=Path,
        default=ENGINE_DIR / "config.site.json",
        help="Site-Config; Base-Config wird automatisch gemerged",
    )
    result.add_argument("--limit", type=int, default=100, help="Letzte N Flüge; 0 = alle")
    result.add_argument("--seed", default="replay", help="Reproduzierbarer Auswahl-Seed")
    result.add_argument(
        "--presence-state",
        default="home",
        help="Simulierter Präsenzzustand; input_boolean-Gates gelten als on",
    )
    result.add_argument(
        "--summary-only",
        action="store_true",
        help="Nur aggregierte Entscheidungen ausgeben",
    )
    return result


def main() -> int:
    args = parser().parse_args()
    engine = load_engine()
    bundle = engine.load_config_bundle(args.config.parent, preferred_path=args.config)
    config = bundle.config
    completed = engine.load_ha_storage(args.archive)
    selected = completed if args.limit <= 0 else completed[-args.limit :]
    presence_entity = str((config.get("email", {}).get("presence") or {}).get("entity") or "")

    def state_getter(entity_id: str) -> str:
        return args.presence_state if entity_id == presence_entity else "on"

    simulation_store: dict[str, list[dict[str, Any]]] = {"completed": []}
    decisions: list[dict[str, Any]] = []
    for flight in selected:
        decision = engine.evaluate_overflight_decision(
            config,
            simulation_store,
            flight,
            seed=f"{args.seed}:{flight.get('id')}",
            state_getter=state_getter,
        )
        decisions.append(decision)
        if decision["decision"] == "send":
            simulated = deepcopy(flight)
            simulated["email_sent"] = True
            simulated["email_status"] = "submitted"
            simulated["email_disposition"] = decision["email_disposition"]
            simulated["email_slot_id"] = decision["slot_id"]
            simulation_store["completed"].append(simulated)
    payload = {
        "mode": "read_only_replay",
        "archive": str(args.archive),
        "config": str(args.config),
        "evaluated": len(decisions),
        "would_send": sum(1 for item in decisions if item["decision"] == "send"),
        "aircraft_classifications": dict(
            sorted(Counter(item["aircraft_classification"] for item in decisions).items())
        ),
        "corridors": dict(sorted(Counter(item["corridor"] for item in decisions).items())),
        "decision_reasons": dict(
            sorted(Counter(item["decision_reason"] for item in decisions).items())
        ),
    }
    if not args.summary_only:
        payload["decisions"] = decisions
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
