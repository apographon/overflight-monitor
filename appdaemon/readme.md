# Overflight Monitor – AppDaemon

`appdaemon/` ist der primäre Quell- und Deploypfad für den Overflight Monitor.

## Inhalt

- `overflight_monitor/overflight_monitor.py` ist der AppDaemon-Wrapper
- `overflight_monitor/engine/overflight_monitor.py` enthält die eigentliche Logik
- `overflight_monitor/engine/long_term_storage.py` enthält das optionale,
  standardmäßig deaktivierte SQLite-Langzeitarchiv
- `overflight_monitor/engine/config.base.json` – generische Basis (Git)
- `overflight_monitor/engine/config.site.json.example` – Vorlage für Standort/Identität
- `overflight_monitor/engine/config.site.json` – Live-Site (gitignored)
- `overflight_monitor/engine/email_texts.json.example` – generische Slot-Texte
- `overflight_monitor/engine/email_texts.site.json` – ortsspezifische Texte (gitignored)
- `../apps.yaml.example` – AppDaemon-Wiring-Vorlage; Live-`apps.yaml` / `secrets.yaml` gitignored
- `overflight_monitor/engine/config.json.example` – Alias der Basis (Kompatibilität)

## E-Mail (Kurz)

- Freigabe: UI „E-Mail aktiv“ (`kill_switch_entity`) muss **`on`** sein
- Präsenz: `email_presence_mode` / `email_presence_entity` in `apps.yaml`
- Slots, Quota, Fließtext-Platzhalter: [email-texte.md](../email-texte.md)
- Dry-Run intern; External-Helper getrennt
- Mail-Button: Feedback zuerst am Flug, dann optional Mail (frisch, ohne Quota);
  siehe [email-texte.md](../email-texte.md)
- Push nicht vorgesehen

## Installation

Die einzige operative Anleitung ist
[`../installation-appdaemon.md`](../installation-appdaemon.md).

## Hinweise

- Keine privaten Werte im Repo einchecken (`config.site.json`, `email_texts.site.json`).
- Beispieltexte und Kontakte bleiben generisch (`*.example`).
- Der Installer seedet niemals Example → Produktiv-Site.
- Runtime-Guard: Placeholder-Standort (48.0/11.0) sperrt ADS-B;
  Dashboard: `sensor.overflight_monitor_site`.
- Einziger Repo-Pfad für die App: `appdaemon/apps/overflight_monitor/`
- Release-ID: `YYMMDD.NN` (`DEPLOYED_VERSION`); siehe README „Releases“.
- `calibration.*` = lokale Heuristik (Standort nachkalibrieren).
