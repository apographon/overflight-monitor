# Overflight Monitor

Generischer **Überflug-Monitor für Home Assistant**: erkennt Flugzeuge in hörbarem Abstand über einem konfigurierbaren Standort, speichert sie und zeigt sie im Dashboard – optional mit Bezug zu einem Referenzflughafen (Abflug/Ziel).

**Zielplattform:** Home Assistant (AppDaemon)  
**Stand:** 16.07.2026 – **AppDaemon live**  
**Früherer Name:** PoingAir (Legacy-Shim: `sensor.poingair_*`)

---

## Idee & Ziel

| | |
|--|--|
| **Problem** | Man will wissen, welche Flugzeuge nah und tief über dem Haus fliegen – und wann es „zu laut“ war. |
| **Lösung** | Automatische Erkennung (adsb.lol), Anreicherung (OpenSky), Persistenz + Dashboard in HA, Alarme bei Schwellenwerten. |
| **Später** | Push mit Feedback „Zu laut“/„OK“ zur Kalibrierung; optional E-Mail. |

Ausführlicher Status und ToDos: **[PROJEKTSTATUS.md](./PROJEKTSTATUS.md)**

---

## Installation (Home Assistant)

```bash
# appdaemon/-Ordner nach HA kopieren, dann:
bash /config/appdaemon/install.sh
```

Details: [INSTALLATION-APPDAEMON.md](./INSTALLATION-APPDAEMON.md) · [appdaemon/README.md](./appdaemon/README.md)

---

## Status auf einen Blick

| Thema | Status |
|-------|--------|
| Erkennung + Archiv + Dashboard | ✅ läuft |
| Generische Config (kein Ort im Code) | ✅ |
| HA Companion Push | ❌ ToDo (`notify_service`) |
| Feedback „Zu laut“ | ❌ ToDo |
| Echter E-Mail-Versand | ❌ ToDo (`email.enabled` + SMTP) |

---

## Dokumentation

| Dokument | Inhalt |
|----------|--------|
| **[PROJEKTSTATUS.md](./PROJEKTSTATUS.md)** | **Stand, Entscheidungen, ToDos** |
| [ANFORDERUNGEN.md](./ANFORDERUNGEN.md) | Funktionale Anforderungen (F-01 … F-25) |
| [TECHNIKKONZEPT.md](./TECHNIKKONZEPT.md) | Architektur & Datenfluss |
| [appdaemon/README.md](./appdaemon/README.md) | AppDaemon |
| [INSTALLATION-APPDAEMON.md](./INSTALLATION-APPDAEMON.md) | HA Schritt für Schritt |
| [DATENQUELLEN-ANALYSE.md](./DATENQUELLEN-ANALYSE.md) | adsb.lol / OpenSky (Hintergrund) |
| [HA-INTEGRATION-OPTIONEN.md](./HA-INTEGRATION-OPTIONEN.md) | Integrationswege (Hintergrund) |
| [HA-NATIVE-INTEGRATION.md](./HA-NATIVE-INTEGRATION.md) | Optionaler späterer Weg |

---

## Konfiguration

Ort und Secrets liegen nur in der HA-Config (gitignored), Vorlage im Repo:

`appdaemon/apps/overflight_monitor/poc/config.json.example`

| Abschnitt | Inhalt |
|-----------|--------|
| `location` | Beobachterstandort |
| `reference_airport` | Referenzflughafen (Heuristik / Statistik) |
| `detection` | Radius, Poll-Intervall |
| `calibration` | Korridor-/Laut-Schwellen |
| `alert_rules` | Alarmregeln |
| `email` | Versand (Standard: aus) |
| `opensky` | API-Credentials |

---

## Ordnerstruktur

```
├── appdaemon/
│   ├── apps/overflight_monitor/
│   │   ├── overflight_monitor.py   # AppDaemon-App
│   │   └── poc/
│   │       ├── overflight_monitor.py   # Engine
│   │       └── config.json.example
│   ├── apps/poingair/              # Legacy-Shim
│   ├── install.sh
│   └── apps.yaml.example
└── *.md                            # Dokumentation
```

---

## Git / Secrets

- `appdaemon/apps/*/poc/config.json` ist gitignored
- Nur `config.json.example` committen
- Vor dem Push: `git status` – echte Credentials dürfen nicht erscheinen
