# Overflight Monitor

Generischer Überflug-Monitor für Home Assistant. Die App erkennt Flüge im konfigurierbaren Radius, speichert sie, zeigt sie im Dashboard und kann optional Benachrichtigungen, den "zu laut"-Feedback-Button und E-Mails auslösen.

## Kurzüberblick

- Laufzeit: Home Assistant mit AppDaemon
- Datenquellen: ADS-B live, OpenSky für Anreicherung
- Konfiguration: `appdaemon/apps/overflight_monitor/config.json.example`
- AppDaemon-Eintrag: `appdaemon/apps.yaml.example`
- Legacy-Kompatibilität: optionaler `poingair`-Shim für bestehende Installationen

## Wichtige Dateien

- [projektstatus.md](./projektstatus.md)
- [anforderungen.md](./anforderungen.md)
- [technikkonzept.md](./technikkonzept.md)
- [installation-appdaemon.md](./installation-appdaemon.md)
- [appdaemon/readme.md](./appdaemon/readme.md)

## Ordnerstruktur

```text
appdaemon/
├── apps/
│   ├── overflight_monitor/
│   │   ├── overflight_monitor.py
│   │   ├── engine.py
│   │   └── config.json.example
│   └── poingair/
│       └── poingair.py
├── apps.yaml.example
└── install.sh
```

## Nutzung

1. `appdaemon/` nach Home Assistant kopieren.
2. `bash /config/appdaemon/install.sh` ausführen.
3. `config.json` und `apps.yaml` mit den lokalen Werten befüllen.
4. AppDaemon neu starten.

## Hinweis

Die Dokumentation ist bewusst generisch gehalten. Personen-, Orts- und E-Mail-Daten gehören in die lokale Konfiguration oder in Secrets, nicht ins Repo.
