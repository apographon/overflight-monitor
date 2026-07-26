# Overflight Monitor – Installation mit AppDaemon

**Stand:** 26.07.2026

Diese Anleitung beschreibt die generische Installation auf Home Assistant mit AppDaemon. Orts-, Personen- und E-Mail-Daten gehören in die lokale `config.json` oder in `secrets.yaml`.

## Kurzablauf

1. `appdaemon/` nach Home Assistant kopieren.
2. AppDaemon Add-on installieren und starten.
3. `bash /config/appdaemon/install.sh` ausführen.
4. `secrets.yaml` und `apps.yaml` anpassen.
5. `config.json` mit Standort und Referenzflughafen befüllen.
6. AppDaemon neu starten.

## Dateien

- `appdaemon/install.sh`
- `appdaemon/apps.yaml.example`
- `appdaemon/apps/overflight_monitor/config.json.example`
- `appdaemon/apps/overflight_monitor/engine.py`

## Wichtige Pfade

- App: `/config/appdaemon/apps/overflight_monitor/`
- Konfiguration: `/config/appdaemon/apps/overflight_monitor/config.json`
- Daten: `/config/appdaemon/apps/overflight_monitor/data/`

## Hinweise

- Der E-Mail-Versand lässt sich über Helper und Config einschränken.
- Der Dashboard-Kill-Switch sollte auf einen Helper zeigen, nicht auf harte Logik.
- Für bestehende Installationen kann der `poingair`-Shim weiter genutzt werden.

## Prüfen

- Läuft AppDaemon ohne Fehler?
- Wird `config.json` korrekt geladen?
- Sind die Sensoren in Home Assistant sichtbar?
- Funktioniert der E-Mail-Kill-Switch?
