# Overflight Monitor – Projektstatus

**Stand:** 04.08.2026 (`260804.07`)  
**Produkt:** Overflight Monitor  
**Ziel:** Generischer Überflug-Monitor für Home Assistant

## Aktueller Stand

- **Quellpfad:** nur `appdaemon/` (Root-`apps/`-Spiegel entfernt, `260804.05`)
- **Release-ID:** `YYMMDD.NN` in `DEPLOYED_VERSION` /
  `sensor.overflight_monitor_version` (Tabelle in [README.md](./README.md))
- Erkennung und AppDaemon-Integration live; Auto-Mail, Intern/Extern-Kanäle,
  Mail-Button verifiziert
- JSON-/HA-`.storage`-Archiv ist verbindliche Quelle ohne Default-Retention
- SQLite-Langzeitarchiv lokal umgesetzt, **produktiv deaktiviert** bis
  Snapshot-Pfad + Synology-Backup + Restore nachgewiesen sind
- Push bewusst nicht vorgesehen; Beschwerden nur per E-Mail
- Feedback „Hat gestört“ am Flug persistiert (`manual_feedback_*`), unabhängig
  vom Mailversand; Entity `input_button.overflight_monitor_hat_gestort`
- **Auto-Mail-Disposition** über Regel-`email_action`
  (`always` / `sample` / `never`, Priorität always > never > sample); Sample:
  max. 4/h, 15‑Min-Verteilung; siehe [email-texte.md](./email-texte.md)
- Live-Präsenz: `email_presence_mode: always` (kein Home-Only-Block)
- Master „E-Mail aktiv“ + Intern + Extern fail-closed; bei Kanal aus kein
  Mail-Backlog beim Wiedereinschalten (`260804.01`)
- Alarmliste: Gate-Unterdrückungen nur „nicht gemeldet“ (`260804.02`)
- Mail-Button: 15‑Min-Fenster, 30‑s-Cooldown, frische Texte, bypassed Disposition
- Calibration-/Korridor-Schwellen in `config` sind **lokale Heuristik**
  (Poing/MUC), keine universelle Physik
- Arbeitsregeln: local-first + Releases/Doku bei jeder Änderung
  (`.cursor/rules/`)

## Bewusst generisch

- Keine persönlichen Namen / echten Behörden-Adressen im Repo
- Sensible Werte nur in Site-Config / Secrets

## Nächste Schritte

1. SQLite erst nach Synology-Backup-/Restore-Nachweis aktivieren
2. Offen laut Findings: Miss-Toleranz, Enrichment-Queue, Archiv-Pfad-Migration,
   CI, Wrapper-Integrationstests (siehe `code_review_findings.md` Audit)
