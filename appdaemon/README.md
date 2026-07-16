# Overflight Monitor – AppDaemon für Home Assistant

24/7-Betrieb auf Home Assistant OS via [AppDaemon](https://github.com/hassio-addons/addon-appdaemon).

> Install: [installation-appdaemon.md](../installation-appdaemon.md) · Status/ToDos: [projektstatus.md](../projektstatus.md)

## Status

| Funktion | Stand |
|----------|--------|
| Poll, Sensoren, Archiv, Karte, Dashboard | ✅ |
| Alert-Events + `last_alert` | ✅ |
| Companion Push (`notify_service`) | ❌ ToDo |
| E-Mail (SMTP) | ❌ ToDo |

## Installation

```bash
bash /config/appdaemon/install.sh
```

## Struktur im Repo

```
appdaemon/
├── apps/overflight_monitor/
│   ├── overflight_monitor.py      # AppDaemon-App
│   └── poc/
│       ├── overflight_monitor.py  # Engine
│       └── config.json.example
├── apps/poingair/                 # Legacy-Shim
├── install.sh
└── apps.yaml.example
```

## apps.yaml

| Parameter | Bedeutung |
|-----------|-----------|
| `entity_prefix` | z. B. `sensor.overflight_monitor` oder Legacy `sensor.poingair` |
| `notify_service` | z. B. `notify.mobile_app_…` – **für Push setzen** |
| `opensky_*` | besser per `!secret` |

## Offene Schritte

1. `notify_service` setzen und ALERT-Push prüfen  
2. Actionable Notification „Zu laut“ / „OK“  
3. Optional: SMTP-E-Mail  

Details: [projektstatus.md](../projektstatus.md)
