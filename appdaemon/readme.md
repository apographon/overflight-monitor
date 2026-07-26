# Overflight Monitor – AppDaemon

Diese AppDaemon-Struktur ist die laufende Home-Assistant-Integration für den Overflight Monitor.

## Inhalt

- `overflight_monitor/overflight_monitor.py` ist der AppDaemon-Wrapper
- `overflight_monitor/engine.py` enthält die eigentliche Logik
- `overflight_monitor/config.json.example` ist die generische Beispielkonfiguration
- `poingair/poingair.py` ist ein optionaler Legacy-Shim für bestehende Installationen

## Installation

1. `appdaemon/` nach Home Assistant kopieren
2. `bash /config/appdaemon/install.sh` ausführen
3. `apps.yaml` und `config.json` anpassen
4. AppDaemon neu starten

## Hinweise

- Keine privaten Werte im Repo einchecken.
- Beispieltexte und Kontakte bleiben generisch.
- Für neue Installationen sollte nur der `overflight_monitor`-Pfad genutzt werden.
