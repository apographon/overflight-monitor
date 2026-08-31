# Overflight Monitor

Overflight Monitor verwandelt einzelne, flüchtige Überflüge in eine belastbare
Langzeitdokumentation. Damit werden wiederkehrende Flugrouten, zeitliche Muster,
Veränderungen und mögliche Lärmbelastungen über Wochen, Monate und Jahre
sichtbar – nachvollziehbar, datengestützt und unter Kontrolle des Nutzers.

Die Home-Assistant-Anwendung erkennt relevante Flüge in einem konfigurierbaren
Radius, verbindet technische Flugdaten mit persönlichem „zu laut“-Feedback und
stellt aktuelle sowie historische Informationen im Dashboard bereit.
Benachrichtigungen und E-Mails sind optionale, ausdrücklich kontrollierte
Funktionen.

## Vision und fachliches Ziel

Das Projekt schafft eine verlässliche Brücke zwischen persönlicher Wahrnehmung
und objektiven Flugdaten. Es soll nicht nur zeigen, welches Flugzeug sich gerade
in der Nähe befindet, sondern langfristig beantworten:

- Wann und wie häufig treten relevante Überflüge auf?
- Welche zeitlichen, räumlichen und saisonalen Muster entstehen?
- Wie verändern sich Flugrouten, Flughöhen und wahrgenommene Belastung?
- Welche einzelnen Beobachtungen lassen sich durch technische Daten belegen?

Die Langzeitaufzeichnung ist deshalb ein fachlicher Kern des Produkts.
Historische Daten müssen Updates, Neustarts, Providerstörungen und spätere
Migrationen nachvollziehbar überstehen. Archivintegrität, sichere
Persistierung, kontrollierte Migrationen und langfristige Auswertbarkeit haben
Vorrang vor kurzfristigen Komfortfunktionen.

Technisch bleibt das vorhandene JSON-/Home-Assistant-Archiv zunächst die
verbindliche Quelle. Ein optionales SQLite-Facharchiv speichert einzelne Flüge
langfristig und ohne Standard-Löschfrist. Es ist standardmäßig deaktiviert und
darf erst nach einem geprüften Home-Assistant-/Synology-Backup und Restore
aktiviert werden.

Externe Kommunikation bleibt immer eine bewusste Entscheidung. Das System darf
Feedback und E-Mails vorbereiten, aber nicht ohne eindeutige Freigabe an externe
Empfänger senden.

## Lokale Struktur

- `appdaemon/` ist die **einzige** Quell- und Deploy-Wurzel (Installer,
  `apps.yaml`, App unter `appdaemon/apps/overflight_monitor/`)
- Live auf HA: Addon-Pfad `…/apps/overflight_monitor` (entspricht dem Paket
  unter `appdaemon/apps/`); Archiv in HA-`.storage`, Mail-Log unter App-`data/`
- `data/` im Repo-Root: lokale Diagnose-/CLI-Artefakte (nicht die Live-Quelle)
- `ha-diagnostics/` enthält nur lokale Diagnosekopien
- `dashboard/` lokale Lovelace-Spiegel

Kein zweites Root-`apps/`-Spiegelverzeichnis mehr (entfernt `260804.05`).

## Wichtige Dateien

- [projektstatus.md](./projektstatus.md)
- [anforderungen.md](./anforderungen.md)
- [technikkonzept.md](./technikkonzept.md) — Architektur und technische Verträge
- [config-reference.md](./config-reference.md) — zentrale Parameter, Priorität und Wirkung
- [parameter-ui-todo.md](./parameter-ui-todo.md) — P1-Konzept für validierte HA-Regler
- [implementation-audit-todo.md](./implementation-audit-todo.md) — priorisierter
  Resilienz-/Architektur-Backlog, Tages-Korridorkarten-Konzept und historische
  Review-Evidenz (Anhang)
- [email-texte.md](./email-texte.md) — Zeitslots, Quota, Präsenz, Textstil
- [installation-appdaemon.md](./installation-appdaemon.md)
- [build_deploy_handover.md](./build_deploy_handover.md)
- [appdaemon/readme.md](./appdaemon/readme.md)

## Nutzung

1. Für Änderungen immer `appdaemon/` als Ausgangspunkt nehmen.
2. Vor technischen Änderungen die Stop-Gates und offenen TODOs in
   [implementation-audit-todo.md](./implementation-audit-todo.md) erfüllen.
3. Deployment ausschließlich nach
   [installation-appdaemon.md](./installation-appdaemon.md) durchführen.
4. Site-Dateien (`config.site.json`) und `apps.yaml` nur **lokal** pflegen
   (gitignored); Vorlagen: `*.example`.
5. AppDaemon erst nach lokalem Test und dokumentierter Freigabe neu starten.
6. Bei jeder Code-, Dashboard- oder Live-Konfigurationsänderung: Releases-
   Tabelle in diesem README, `DEPLOYED_VERSION` und die betroffene Dokumentation
   im selben Arbeitsschritt aktualisieren (Regel
   `.cursor/rules/release-changelog-docs.mdc`).

## Hinweis

Personen-, Adress- und E-Mail-Daten gehören nur in gitignorierte Live-Dateien
(`apps.yaml`, `secrets.yaml`, `config.site.json`, …) bzw. HA-Secrets – nie ins
Repo. Guard: `tests/test_no_pii.py` + Regel `.cursor/rules/no-pii.mdc`.

**Arbeitsweise:** Alle Änderungen immer zuerst lokal im Repo vorbereiten und prüfen, Dokumentation mitziehen, danach erst nach Prod (AppDaemon-Addon / HA-Dashboard) bringen. Siehe `.cursor/rules/local-first-then-prod.mdc`.

## Releases

Ein Log: Release-ID = Changelog. Quelle: `DEPLOYED_VERSION` /
`sensor.overflight_monitor_version`. Format **`YYMMDD.NN`** (Tageslauf `.01`–`.99`).
Alte Slug-IDs (`2026-07-28-workspace-sync` usw.) sind hierauf umbenannt.

| Release | Changelog Entry |
| --- | --- |
| `260831.03` | Mailtexte: Betreffzeilen für humorige/genervte Varianten auf neutrale Formulierungen umgestellt (Ton nur noch im Body). |
| `260831.02` | Mailtexte: unpassende Betreffzeilen (`Augenzwinkern`, `am Tag`, `Erneuter …`) bereinigt; Korpus Example + Live. |
| `260831.01` | Mail-Regel: Kernkorridor unter 6600 ft mit `email_action: always` (zusätzlich zur bestehenden 7000-ft-Sample-Regel). |
| `260817.03` | IMAP-Receipt-Cleanup läuft am Poll-Loop (alle 5 min), weil der separate AppDaemon-Scheduler in der Praxis nicht zuverlässig feuerte. |
| `260817.02` | Fix IMAP-Receipt-Cleanup: Papierkorb-Ordner mit Umlauten (UTF-8/IMAP ENABLE), sofortiger Erstlauf nach Start; DFS-Eingangsbestätigungen werden wieder zuverlässig verschoben. |
| `260817.01` | IMAP-Receipt-Cleanup: DFS-„Eingangsbestätigung“ alle 5 min nur in INBOX suchen, in Papierkorb verschieben, optional heuristische Zuordnung zur zuletzt versandten externen Mail per Timestamp (JSONL-Log). |
| `260816.05` | Sample-Mindestabstand von 20–45 min auf feste 10 min verkürzt, damit an dichten Tagen mehr Mails innerhalb der Slot-Ziele durchkommen. |
| `260816.04` | Mailtexte: letzter verwendeter Baustein (Template-ID und öffnender Textstamm) wird für die nächste Auswahl ausgeschlossen, damit derselbe Wortlaut nicht direkt hintereinander kommt. |
| `260816.03` | Extern-Versand per direktem SMTP (smtplib) statt HA-Notify: moderne SMTP-Entities erwarten `target` als Entity-Dict und lehnen Adresslisten ab (Websocket-Alarm); Behördenempfänger werden wieder zuverlässig bedient. IMAP-Sent bleibt danach best-effort. |
| `260816.02` | Nach erfolgreichem Extern-Notify: IMAP-APPEND der Behördenmail in `INBOX.Sent` (gleiche Mailbox wie SMTP); Append-Fehler blockiert den Versand nicht. Regressionstests ergänzt. |
| `260816.01` | Fix: Extern-Notify übergibt Empfänger wieder als top-level `target` an Home Assistant (vorher verschachtelt unter `data`, deshalb nur SMTP-Defaultempfänger). Extern-Helper bis zur Verifikation aus. Regressionstest ergänzt. |
| `260815.07` | Dokumentationsrelease: `code_review_findings.md` in `implementation-audit-todo.md` zusammengeführt (aktueller Backlog oben, historische Review-Evidenz als Anhang); alle Verweise und Hygiene-Tests angepasst. Noch nicht deployed. |
| `260815.06` | Dokumentationsrelease: aktuelles Gesamt-Audit als priorisierten Implementierungs-Backlog mit Aufwand, Gefahr, Abnahme und Rollback konsolidiert; P1-Pfad-/Git-/Restart-/Poll-/SMTP-Risiken, P2-Quick-Wins und ein phasenweises P2-Konzept für eine geschützte Tages-Korridorkarte dokumentiert. Operative Anleitung, Parameterreferenz, AppDaemon-Readme und historische Handovers auf den tatsächlichen Live-/Pfadstatus abgeglichen. Noch nicht implementiert oder deployed. |
| `260815.05` | Mailtextkorpus sprachlich geprüft und von 180 auf 204 Varianten erweitert: 34 Texte je Zeitfenster, ausgeglichene Tonlagen, zusätzliche natürliche Satzmuster und sechs kontrollierte Flüchtigkeitsfehler ausschließlich im Body; Struktur-, Platzhalter- und Sparsamkeitsregeln durch Tests gesichert. |
| `260815.04` | Detailliertes P1-Umsetzungskonzept für zentrale, validierte Laufzeitparameter mit HA-Slidern, Wirkungsbeschreibung, Vorschau, atomarer Übernahme, Persistenz, Migration, Tests und Rollback dokumentiert; noch nicht implementiert oder deployed. |
| `260815.03` | Fachliche Laufzeitparameter auf `config.base.json` + lokale `config.site.json` zentralisiert, `apps.yaml` auf Wiring/Secrets reduziert und vollständige Parameterreferenz ergänzt; produktiver Mailversand nach Live-Smoke wieder freigegeben. |
| `260815.02` | Slot-Tagesziele kontrolliert auf durchschnittlich 14 Meldungen verdoppelt (`0–2`, `0–2`, `2–6`, `2–4`, `2–3`, `2–3`); Höhen- und Radiusgrenzen unverändert. |
| `260815.01` | Mail-Sampling gezielt angehoben (`probability` 0,8; Stundenlimit 4), produktiven Notify-Hotfix übernommen und AppDaemon-Pfadvertrag auf den realen Add-on-Pfad `/config/apps` korrigiert; Regressionstests sichern Config-Synchronität, Payload und Pfade. |
| `260814.01` | Sichere Korridor-/Mailentscheidung: read-only Archiv-Replay, zentrale fail-closed Flugzeugklassifizierung (Airliner/Business erlaubt; Kleinflugzeug/Heli/Segler/Militär/Unbekannt gesperrt), zivile 4-km-Regeln ohne Flughafenbindung, echte zufällige Sechs-Slot-Ziele mit Mindestabstand, 12-km/5.000-ft-Beobachtungskorridor und persistente ADS-B-Poll-Abdeckung im Dashboard. |
| `260810.04` | Deprecated `device_tracker.see` entfernt: Map-Slots werden jetzt nur noch per `set_state` gepflegt; Regressionstest gegen alte API ergänzt. |
| `260810.03` | ADS-B-Miss-Toleranz Bootstrap: Legacy-Active/Candidate beim Initial-Poll (`previous_icaos=None`) per `update_closest` mit `last_seen_at`/`missed_polls=0` aktualisieren; keine Misses/Abschlüsse/Neueinträge auf dem Baseline-Snapshot. |
| `260810.02` | ADS-B-Miss-Toleranz: aktive Flüge/Kandidaten erst nach `detection.exit_miss_polls` (Default 3) aufeinanderfolgenden erfolgreichen leeren Snapshots abschließen; `overflight_end` = letzte Sichtung; Providerfehler zählen nicht. |
| `260810.01` | Robuster Mailbetrieb: JSONL-Audit + Outbox vor Extern, Retry/Terminal bei Outbox-/Notify-Fehlern, Schema-Validierung fail-closed, kompakte HA-Ops-Sensoren; Tests `test_email_betrieb` / Corridor-Wochentag-Erwartung. |
| `260805.09` | Tagesgang: Balken = Ø Flüge/Stunde über letzte N volle Tage; Linie = heutige Stundenwerte. |
| `260805.08` | Statistics-Layout: Wochentag-Apex entfernt (Overlap/Timestamps); Markdown-Tabellen; Stunden-Charts mit 48h-Anker + mehr Grid-Höhe. |
| `260805.07` | Statistik: nutzlose Apex-Heatmap entfernt; Stunde×Wochentag als klare Markdown-Tabelle. |
| `260805.06` | Statistics-Charts gehärtet: Tagesfenster `span.start=day`, Wochentag/KW als Timeline, Heatmap/Höhenbänder als Markdown; HA-sichere Nested-Zähler. |
| `260805.05` | Statistics-Charts: ungültige ApexCharts-`chart_type` (`bar`/`heatmap`) entfernt; Kategorie-Balken und Heatmap über `apex_config`. |
| `260805.04` | Statistics: Zähler-Serien als Strings, damit HA/AppDaemon Nullen in Charts/Heatmap nicht verwirft. |
| `260805.03` | Reiter Statistics: Korridor-Aggregation (Stunde/WD/KW/Heatmap/Höhenbänder) als `sensor.overflight_monitor_statistics` + ApexCharts; Config `statistics.*`; Archiv-Auswertung. |
| `260805.02` | Master+Intern ohne Extern: Test/Protokoll (`Nur Intern:`); Dashboard eMail Notifier; Kanal-Matrix in Doku/Tests; Guard-Matrix-Tests. |
| `260805.01` | Intern steuert nur noch Protokollkopie (BCC); keine eigene interne Beschwerde-Mail. Extern allein ohne Kopie; Guard `protocol_only`; Dashboard „2 Protokoll“. |
| `260804.10` | Tests nachgezogen: Dashboard-`last_feedback`-Karte, Repo-Hygiene (`.cursor/` untracked, Findings-Header). |
| `260804.09` | Dashboard zeigt `last_feedback`; Findings synchronisiert; `.cursor/` nur lokal (gitignored). |
| `260804.08` | Persönliche Spuren aus trackbaren Dateien; `apps.yaml`/`secrets`/Site gitignored; Examples + `test_no_pii`; Default-Notify anonym. |
| `260804.07` | Doku auf Live-Stand (Status/Anforderungen/Technik/E-Mail-Texte); Quote-Uhr + Heuristik dokumentiert; Legacy-Altitude: Misconfig-Clamp, Float-/Probability-Tests; Findings Paket C + P2/P3 geschlossen. |
| `260804.06` | Code-Audit: Tests für Deliver-Fail, Release-ID-Validierung, `slots=[]`+`never`; Disposition greift vor `slots_disabled`; Findings bereinigt (damals offen: SQLite-Host, Miss-Toleranz, Enrichment, … — Miss-Toleranz später `260810.02`). |
| `260804.05` | Root-`apps/`-Spiegel entfernt; einzige Quelle `appdaemon/`. Tests/Doku/`.gitignore`/Rules bereinigt; Installer-Tests auf `YYMMDD.NN`. Config/Texte waren bytegleich zum Spiegel. Live-Archiv weiter HA-`.storage`; App-`data/` + Repo-`data/` unangetastet. |
| `260804.04` | Arbeitsregel: bei jeder Änderung Releases-Tabelle + `DEPLOYED_VERSION` + betroffene Doku nachziehen (`.cursor/rules/release-changelog-docs.mdc`). |
| `260804.03` | Releases + Changelog als eine Tabelle; Schema `YYMMDD.NN` verbindlich; Sensor-Attribut `version_scheme`. |
| `260804.02` | Alarmliste: Gate-Unterdrückungen (Kanal/Mail aus, Startup) nur noch „nicht gemeldet“; „keine Regel“ statt „nicht gewählt“. |
| `260804.01` | Kein Auto-Mail-Backlog beim Wiedereinschalten von Extern/Master; fällige Mails bei Kanal aus werden verworfen statt gestapelt. |
| `260731.03` | P1: Mail-Button bypassed Disposition; Sample-Quote zählt nur echte Sample-Disposition. |
| `260731.02` | Regel-`email_action` (always / sample / never) ersetzt reine Höhen-Policy. |
| `260731.01` | Altitude-/Stichproben-Policy (Vorstufe zu `email_action`). |
| `260729.01` | Install-Deploy: Dashboard (Distanz, Höhen, Statuskachel), Mail-Footer, Auto-Mail + Slot-Texte + Dry-Run intern, Mail-Button, Feedback-Sensor, Entity `hat_gestort`, Overview-Shortcut; Push entfernt. |
| `260728.01` | `sensor.overflight_monitor_version` aus `DEPLOYED_VERSION`. |
