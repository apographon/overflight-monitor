# Overflight Monitor – Technikkonzept

**Stand:** 17.08.2026 (`260817.01`)
**Zielplattform:** Home Assistant mit AppDaemon

## Architektur

Der Overflight Monitor ist eine AppDaemon-App unter **`appdaemon/`** (einzige
Repo-Quelle), die ADS-B pollt, Überflüge speichert und sie in Home Assistant
bereitstellt. OpenSky dient der späteren Routen-Anreicherung.

Fachliche Laufzeitparameter sollen seit `260815.03` ausschließlich in
`config.base.json` plus lokaler `config.site.json` liegen; `apps.yaml` soll nur
AppDaemon-Wiring, Notify-Services und Secrets enthalten. Das Audit `260815.06`
hat jedoch eine zweite, tatsächlich aktive `apps/apps.yaml` mit alten
Fach-Overrides gefunden. Die Pfadvereinheitlichung ist deshalb als P1
`IA-001` in
[implementation-audit-todo.md](./implementation-audit-todo.md) offen. Die
vollständige beabsichtigte Zuordnung, Priorität und Wirkung steht in
[config-reference.md](./config-reference.md).

Als P1-Folgepaket ist eine sichere Parameter-UI mit getrennten Default-,
Entwurfs- und Aktivwerten, nativen HA-Helpern, Vorschau, atomarer Übernahme und
Rollback vorgesehen. Das noch nicht implementierte Zielbild steht vollständig
in [parameter-ui-todo.md](./parameter-ui-todo.md).

Der Mailtextkorpus liegt seit `260815.05` live in Schema-Version 5 mit
204 Varianten vor. Struktur, eindeutige IDs, Tonverteilung, vollständige
Body-Platzhalter und die sparsame, ausschließlich auf Bodies begrenzte
Verwendung absichtlicher Flüchtigkeitsfehler sind regressionsgetestet.

## Kernbausteine

- Polling im konfigurierbaren Intervall
- Deduplication über ICAO24 und Zeitfenster
- Persistente Speicherung (HA-`.storage`; optional SQLite deaktiviert)
- Kontrollierter E-Mail-Versand (Master/Intern/Extern + `email_action`)
  inkl. JSONL-Audit/Outbox (`260810.01`)
- Dashboard- und Helper-Integration in Home Assistant
- Archiv-Aggregation für den Reiter **Statistics**
  (`sensor.overflight_monitor_statistics`)

## Konfigurationsprinzip

Alle standort- und personenspezifischen Werte liegen in `config.site.json` und
`email_texts.site.json` (nicht im Git) bzw. in Home-Assistant-Secrets. Im
Repository bleiben nur generische Basis- und Example-Dateien
(`config.base.json`, `*.example`).

### Calibration = lokale Heuristik

Block `calibration` (Korridor-/Laut-/Hörbar-Schwellen Distanz×Höhe) ist
**standortkalibriert**, keine universelle Physik. Andere Standorte müssen die
Werte neu setzen.
Dashboard-Kennzahlen (Korridor heute, Hörbar, …) nutzen dieselben Schwellen.

Die Basis unterscheidet drei Geometrieklassen:

- `core`: weniger als 4 km und unter 10.000 ft
- `outer_low_observation`: außerhalb des Core, bis 12 km und unter 5.000 ft;
  nur Archiv/Statistik, keine eigene Mailregel
- `outside`: außerhalb beider Bereiche

### Geplante historische Tages-Korridorkarte (`IA-014`)

Das Dashboard soll perspektivisch für exakt einen lokalen Kalendertag die
räumlichen Verläufe der beobachteten Überflüge zeigen. Die Ansicht ist keine
Live-Radarkarte. Sie dient dazu, Richtung, Lage zum Core-/Außenkorridor,
Höhenband sowie Mail-/Feedbackbezug eines Tages verständlich zu machen.

Das aktuelle Archiv reicht für eine vollständige Route nicht aus: Es enthält
den nächsten und den letzten GPS-Punkt, aber keinen unveränderlichen
Startpunkt. Für neue Datensätze ist deshalb zunächst ein versionierter,
kleiner Geometrievertrag vorgesehen:

- `track_start`: erster sicherer GPS-/Höhen-/Zeitpunkt;
- `track_closest`: fachlich relevanter nächster Punkt;
- `track_end`: letzter sicherer Punkt vor dem Abschluss;
- Vollständigkeits-/Schema-Code für fehlende oder alte Geometrie.

Das empfohlene MVP zeichnet `start → closest → end` und färbt den gesamten Flug
nach dem konfigurierten Höhenband am nächsten Punkt. Legacy-Daten dürfen nur
als nächster Punkt oder ausdrücklich unvollständige `closest → last`-Linie
erscheinen. Eine segmentweise Höhenfärbung setzt begrenzte Track-Samples voraus
und bleibt als optionales P3-Folgepaket `IA-015` zurückgestellt.

Große Tages-Geometrien dürfen weder als Recorder-lastige Sensorattribute noch
als ungeschützte Rohkoordinaten unter `/local` veröffentlicht werden.
Bevorzugt wird ein authentifizierter Tages-Endpunkt oder eine geschützte
Kamera-/Bildprojektion. Die Berechnung läuft ereignisgesteuert oder in einem
langsamen Timer, niemals im 15-Sekunden-Erkennungspfad.

Vollständiger Datenvertrag, Variantenvergleich, Datenschutz, Tests, Abnahme und
Rollout stehen in
[implementation-audit-todo.md](./implementation-audit-todo.md#6-neues-produkt-todo-tages-korridorkarte).

### Flugzeugklassifizierung (`260814.01`)

Vor jeder automatischen Mail wird genau eine versionierte Klasse ermittelt:
`allowed_airliner`, `allowed_business_jet`, `excluded_light_aircraft`,
`excluded_helicopter`, `excluded_glider`, `excluded_military` oder `unknown`.
Nur die beiden `allowed_*`-Klassen dürfen E-Mails erzeugen. Militär hat über
`dbFlags & 1` höchste Ausschlusspriorität; Business-Typen werden vor der
breiten ADS-B-Kategorie A2 zugelassen. Fehlende oder widersprüchliche
Metadaten sind fail-closed (`unknown`). Alle Klassen dürfen für spätere
Auswertungen im Roharchiv verbleiben.

### Statistics-Aggregation

Block `statistics` steuert Lookback und KW-Fenster:

```json
{
  "statistics": {
    "lookback_days": 30,
    "week_count": 12
  }
}
```

`collect_corridor_breakdown` wertet abgeschlossene Korridor-Flüge
(Europe/Berlin) aus und liefert Attribute für ApexCharts: `by_hour`,
`by_weekday`, `by_weekday_hour` (Heatmap), `by_week` (Anzahl + Min/Mittel/Max
Höhe) sowie `altitude_bands` für Nähe+Distanz. Flache Zähler-/Höhen-Serien
werden als Strings publiziert (`"0"` / `""`), damit HA/AppDaemon Nullen und
leere Werte nicht aus Listen entfernt. Der Wrapper publiziert das als
`sensor.overflight_monitor_statistics` (State = Korridor-Gesamt im Lookback).
Dashboard-Pfad: `/overflight-monitor/statistics`.

## Datenfluss

1. ADS-B liefert Live-Positionen.
2. Die App prüft Radius, Höhe und weitere Schwellen.
3. Relevante Überflüge werden gespeichert.
4. Optional werden Notifications oder E-Mails ausgelöst.
5. Das Dashboard zeigt Zustand, Verlauf und Statistics an.

Der read-only Replay-Pfad `evaluate_overflight_decision` führt
Klassifizierung, Korridor, Regeln und Stichprobenauswahl auf Kopien aus. Das
CLI `appdaemon/replay_decisions.py` liest ein HA-Archiv, simuliert die
Entscheidungen sequenziell und kann weder Notify noch Audit/Persistenz
aufrufen.

### ADS-B-Miss-Toleranz (`detection.exit_miss_polls`, `260810.02` / `.03`)

Ein erfolgreicher, aber leerer/unvollständiger Snapshot schließt aktive Flüge
und Kandidaten nicht sofort. Pro erfolgreichem Snapshot ohne das Flugzeug wird
`missed_polls` erhöht; erst ab `exit_miss_polls` (Standard **3**) folgt der
Abschluss. `overflight_end` entspricht der letzten echten Sichtung
(`last_seen_at`), nicht dem letzten Miss-Poll. Providerfehler (Netzwerk/HTTP/
ungültiges JSON usw.) erhöhen die Miss-Zähler nicht. `exit_miss_polls=1`
entspricht dem früheren Sofortabschluss.

**Initial-Poll** (`previous_icaos is None`, `260810.03`): bildet nur die
ICAO-Baseline und registriert keine neuen Überflüge. Bereits vorhandene
Active-/Candidate-Datensätze, die im Snapshot gesehen werden, werden per
`update_closest` mit `last_seen_at` / `missed_polls=0` aktualisiert. Fehlende
vorhandene Datensätze zählen auf dem Initial-Snapshot **keine** Misses und
werden nicht abgeschlossen.

### Poll-Abdeckung (`260814.01`)

`paths.poll_coverage` hält ein separates, atomar geschriebenes Tagesledger mit
erwarteten, beobachteten, erfolgreichen und fehlgeschlagenen Polls,
Fehlercodes sowie längster Datenlücke. Die Abdeckung berücksichtigt innerhalb
eines laufenden Kalendertags auch verpasste 15-Sekunden-Intervalle. Sie wird
am Last-Run-Sensor und im Diagnose-Dashboard gezeigt; niedrige Flugzahlen bei
schlechter Abdeckung dürfen nicht als Verkehrstrend interpretiert werden.

## Betriebsregeln

- Keine harten Ortswerte im Code
- Keine privaten Absender- oder Empfängerdaten in der Doku
- Legacy-Kompatibilität nur über separate Shim-Dateien

## Langzeitdaten

### Ziel

Home Assistant bleibt für aktuelle Zustände, kurzfristige Historie und
verdichtete Dashboard-Kennzahlen zuständig. Der Overflight Monitor führt ein
eigenes langfristiges Facharchiv mit einzelnen Flügen. Die Aufbewahrungszeit des
Home-Assistant-Recorders muss dafür nicht verlängert werden.

Das Langzeitarchiv verwendet SQLite als einzelne lokale Datei. Es benötigt
keinen Datenbankserver, keinen Netzwerkport und keine eigene
Benutzerverwaltung.

Vorgesehene, konfigurierbare Pfade:

```text
data/overflights.sqlite
data/backup/overflights-snapshot.sqlite
```

Der tatsächliche Hostpfad muss beim Deployment nachgewiesen und einem
Home-Assistant- oder AppDaemon-Backupbestandteil eindeutig zugeordnet werden.

Die Implementierung ist standardmäßig deaktiviert:

```json
{
  "long_term_storage": {
    "enabled": false,
    "database_path": "data/overflights.sqlite",
    "snapshot_path": "data/backup/overflights-snapshot.sqlite",
    "snapshot_interval_hours": 24
  }
}
```

Bei `enabled=false` wird keine SQLite-Datei angelegt oder verändert. Bei der
ersten kontrollierten Aktivierung wird das vollständige JSON-/HA-Archiv in
eine temporäre SQLite-Datei importiert, geprüft und erst danach atomar unter
dem Zielnamen sichtbar. JSON bleibt bis zu einer späteren, eigenen
Cutover-Entscheidung die verbindliche Quelle.

### Fachlicher Datensatz

Eine Zeile in `overflights` repräsentiert genau einen fachlich geprüften Flug.
Der stabile Schlüssel ist die bestehende `flight_id`.

| Feldgruppe | Inhalt |
|---|---|
| Identität | `flight_id`, `icao24`, `callsign`, Registrierung, Flugzeugtyp |
| Zeit | Start, Ende und nächster Punkt in UTC; lokale Auswertung wird mit gespeicherter Zeitzone abgeleitet |
| Route | Abflug, Ziel, Quelle und Vertrauensniveau |
| Geometrie | geringste Entfernung, Höhe und Position am nächsten Punkt, Korridor/Bearing |
| Klassifikation | `is_overflight`, Klassifikationsgrund und Regelversion |
| Wetter | Zeitpunkt, Quelle, Zustand, Bewölkung, Niederschlag, Sonne und Temperatur |
| Feedback | Status, Typ, Zeitpunkt und Quelle des manuellen Feedbacks |
| Kommunikation | externer Mailstatus, Übergabezeitpunkt, Policy-Code und Idempotency-Key |
| Audit | Schema-Version, Erstellungs-/Änderungszeit und optionaler verlustfreier Legacy-Payload |

`is_overflight` ist nur sinnvoll, wenn auch fachlich geprüfte
Nicht-Überflüge gespeichert werden. Welche Grundgesamtheit gespeichert wird,
muss vor Aktivierung verbindlich definiert werden.

### Wetter

Der Wetterzustand wird für jeden Flug erfasst, nicht nur bei manuellem
Feedback. Nur so gibt es eine Vergleichsgruppe für spätere Abhängigkeitsanalysen.

Vorgesehene Felder:

```text
weather_observed_at
weather_source_entity
weather_status
weather_condition
cloud_coverage_percent
precipitation
precipitation_mm
sun_visible
temperature_c
```

Nicht verfügbare Wetterdaten blockieren niemals die Speicherung eines Flugs.
`weather_status` dokumentiert `available`, `partial`, `unavailable` oder
`not_configured`; unbekannte Einzelwerte bleiben `NULL`.

### Manuelles Feedback

Feedback ist unabhängig von E-Mail und deren Freigabe-Schalter:

```text
manual_feedback_status   # none | recorded
manual_feedback_type     # z. B. disturbed („Hat gestört“)
manual_feedback_at
manual_feedback_source   # Entity-ID des Buttons
manual_feedback_count    # Anzahl Presses amselben Flug
```

Der Button `input_button.overflight_monitor_hat_gestort` speichert Feedback **vor** dem
optionalen Mailversuch und persistiert es im HA-Archiv. Ein blockierter oder
fehlgeschlagener Mailversand rollt Feedback nicht zurück.

Hinweis: Die kanonische Entity-ID ist
`input_button.overflight_monitor_hat_gestort` (Dashboard, Example-`apps.yaml`,
Wrapper-Default). Legacy-IDs dürfen nicht wieder auftauchen
(`tests/test_entity_naming.py`).

**Überschreibungsregel:** Erneutes Drücken am selben Flug aktualisiert Typ,
Quelle und Zeitstempel und erhöht `manual_feedback_count`. So bleibt die
letzte subjektive Bewertung am Flug sichtbar, Mehrfachmeldungen bleiben
zählbar für spätere Musteranalysen.

Sichtbarer Kurzstatus: `sensor.overflight_monitor_last_feedback`.

### Externe E-Mail

Automatischer Versand (AppDaemon/HA) folgt der Engine-Logik:

1. Überflug ist abgeschlossen;
2. Auto-Mail-Delay ist abgelaufen (zufällig 3–10 Minuten nach
   `overflight_end`, gespeichert als `email_due_at`);
3. mindestens eine `alert_rules`-Regel trifft zu;
4. Freigabe-Schalter (`email.kill_switch_entity`, UI „E-Mail aktiv“) steht auf
   `on` (fail-closed);
5. Extern freigeschaltet und/oder Intern (Test/Protokoll);
6. Präsenz laut `email.presence` / `apps.yaml` erlaubt Versand
   (`always` oder `home_only`);
7. Flugzeugklassifizierung erlaubt automatische Mail (`allowed_airliner` oder
   `allowed_business_jet`);
8. Disposition `email_action`: **always > never > sample**; Sample mit
   Stunden-Sicherheitsgrenze 4, stabilem zufälligem Slot-Tagesziel,
   festem Mindestabstand (Default 10 Minuten) und Standardwahrscheinlichkeit 0,8 an der
   **Überflugzeit**; die sechs Slot-Spannen ergeben seit `260815.02`
   durchschnittlich 14 Meldungen pro vollständigem Tag — siehe
   [email-texte.md](./email-texte.md);
9. Zeitslot bestimmt außerdem Text und Ton;
10. Extern = Behörden-`to`; Intern allein = `Nur Intern:`-Protokoll;
   Extern+Intern = Behördenmail + BCC-Protokoll;
11. Erfolg setzt `email_sent` / `email_status` sowie Slot-/Ton-Metadaten
    (keine Subject/Body-Templates am Flug).

Beim Start und beim Wiedereinschalten von Master/Kanälen wird offene
Mail-Schuld unterdrückt (`suppressed_*`) — kein Backlog-Nachversand.

#### IMAP Sent-Archiv und Receipt-Cleanup (`260816.02` / `260817.01`)

Nach erfolgreichem Extern-Versand kann dieselbe Mailbox per IMAP-APPEND in
`INBOX.Sent` gespiegelt werden (`imap_sent.py`). Append-Fehler sind fail-open.

Seit `260817.01` optional: Job alle **5 Minuten** sucht **nur in INBOX** nach DFS-
Autoantworten mit Betreff „Eingangsbestätigung“ (Absender `@dfs.de`), protokolliert
eine heuristische Zuordnung zur zuletzt versandten externen Mail (Audit-
`jobs.json`, Zeitfenster Default 7 Tage — keine Message-ID/In-Reply-To) und
verschiebt die Bestätigung in den Papierkorb (`imap_inbox_receipts.py`, Log
`data/dfs-receipts.jsonl`).

#### Mail-Audit und Zustellung (`260810.01`)

Dauerhafte Wahrheit für Mailübergänge liegt lokal in
`engine/email_audit.py` (Monats-JSONL + materialisierte `jobs.json`), nicht
in Home-Assistant-Attributen:

- **Journal:** append-only, schema-/typvalidiert; kaputte oder inkompatible
  Zeilen → `external_send_blocked` (fail-closed, ohne App-Absturz).
- **Outbox:** bei Protokollkopie wird der gerenderte Payload **vor** dem
  externen Notify dauerhaft geschrieben; ohne erfolgreiche Outbox kein Extern.
- **Retry:** Outbox- und Notify-Fehler teilen Backoff (`email_next_retry_at`);
  nach `MAX_RETRY_ATTEMPTS` → `failed_terminal` (Outbox:
  `outbox_write_retry_exhausted`).
- **Partial:** Extern ok, Protokoll offen; Retry nur Intern aus Outbox
  (Payload-Identität). Fehlende Outbox terminiert den Protokolljob.
- **HA:** nur kompakte Ops-Sensoren/Attribute (kein Subject/Body/Empfänger).

Zielbild und Abnahme: [email-betrieb-zielbild.md](./email-betrieb-zielbild.md).

Der manuelle Button (`input_button.overflight_monitor_hat_gestort`) speichert zuerst
subjektives Feedback am Flug (`manual_feedback_*`), danach optional Mail über
denselben Notify-/Empfänger-Pfad. Mail wählt Slot-Texte immer neu und
**bypassed** Disposition/Sample-Quote. **Nur Flüge der letzten 15 Minuten**;
**Doppelklick-Schutz** 30 s. Details: [email-texte.md](./email-texte.md).

Push-Benachrichtigungen sind nicht vorgesehen; Kanal für Beschwerden ist E-Mail.

Details zu Slots, Platzhaltern und Beispielstil:
[email-texte.md](./email-texte.md).

Ein Boolean allein kann nicht zwischen Auswahl, Blockade, interner Simulation,
Übergabe und Fehler unterscheiden. Verbindliche Zustände (Auszug):

```text
not_selected
slot_quota
no_slot
sample_miss
presence_not_home   # nur als Defer-Grund im Log, nicht terminal
blocked
internal_dry_run
submitted
failed
suppressed_before_auto_mail
legacy_unknown
```

Zusätzliche Felder:

```text
external_email_sent
external_email_submitted_at
external_email_policy_code
external_email_idempotency_key
```

`external_email_sent=true` gilt ausschließlich bei Status `submitted` und
bedeutet: Der Auftrag wurde an den externen Home-Assistant-Notify-Service
übergeben. Eine tatsächliche SMTP-Zustellung darf ohne Delivery-Nachweis nicht
behauptet werden.

`legacy_unknown` wird nur bei importierten Altbeständen verwendet, deren
`email_sent=false` keine Unterscheidung zwischen nicht ausgewählt, blockiert,
Dry-Run oder Fehler erlaubt. Dieser Zustand darf nicht nachträglich geraten
oder automatisch in `not_selected` umgedeutet werden.

#### E-Mail-Darstellung

Primärquelle der Beschwerdetexte ist `engine/email_texts.site.json` (pro Zeitslot;
Git-Vorlage: `email_texts.json.example`).
Fallback-Templates liegen unter `email.templates` in `config.site.json`.

- Betreff (`subject`) ohne Rufzeichen (slotbezogen bzw. `Fluglärmmeldung`);
  keine englischen Regelnamen, keine lange Uhrzeit und kein flapsiger Ton
  im Betreff. Der Betreff wird als Notify-`title` an SMTP übergeben;
- Body als Fließtext mit `{callsign}`, `{date}` (`29.07.2026`), `{time}`
  (`18:05`), `{altitude_ft}` (`5.500`); Höhe auf 250 ft gerundet;
- Beispiel: *Guten Abend sehr geehrte Damen und Herren. / Am Abend des
  29.07.2026 war ein Überflug von DGPAN gegen 18:05 über Poing … deutlich
  hörbar. Es wäre schön, wenn die Flugzeuge den Abflug verändern könnten … /
  Vielen Dank und mit freundlichen Grüßen.* Details: [email-texte.md](./email-texte.md).
- kein Label-Block, keine Entfernungszeile und keine Regelzeile;
- Footer = Kontaktdaten ohne Grußformel; Grußformel steht im Text (tonabhängig).

Der sichtbare Absender in From/Reply-To kommt aus dem Home-Assistant-SMTP-
Config-Entry-Feld `sender_name`. AppDaemon-`from_name` / `reply_to_name` steuern
nur die lokal gebauten Message-Metadaten; der aktuelle SMTP-Notify-Pfad setzt
From aus `sender_name`. Beide Werte müssen deshalb bewusst gleichgehalten
werden.

Wichtig: `sender_name` darf **nicht** nur in `.storage/core.config_entries`
gepatcht werden, solange Home Assistant läuft. HA hält den Config Entry im
Speicher und schreibt ihn beim Unload/Reload wieder auf die Platte. Änderung
entweder über UI **Neu konfigurieren** am SMTP-Eintrag oder Core-Neustart, damit
der Wert von der Platte geladen wird.

Hinweis zur Prüfung: Mails an die eigene Adresse zeigen in Apple Mail oft den
lokalen Kontonamen statt den From-Header. Zur Kontrolle „Original anzeigen“
öffnen oder an eine andere Adresse senden.

### Analysen

Das Modell muss mindestens ermöglichen:

- Flüge und bestätigte Überflüge pro Monat;
- Verteilung und Feedbackquote pro Korridor;
- Feedbackquote nach Uhrzeit, Wochentag und Jahreszeit;
- Feedbackquote nach Wetterzustand, Bewölkung, Regen und Temperatur;
- Anteil extern gemeldeter Flüge;
- getrennte Auswertung bestätigter und heuristischer Routen.

Abgeleitete Werte wie Monat, Wochentag und Jahreszeit werden aus Zeitstempel und
Zeitzone berechnet. Sie müssen nicht redundant pro Zeile gespeichert werden.

### Migration

Die Migration ist nicht destruktiv:

1. JSON-Quelle read-only öffnen und SHA-256, Dateigröße, Datensatzanzahl sowie
   ID-Menge erfassen.
2. Neue SQLite-Datei zunächst unter einem temporären Pfad anlegen.
3. Schema-Version und Tabellen in einer Transaktion erzeugen.
4. Bestehende abgeschlossene Flüge idempotent über `flight_id` importieren.
5. Alle vorhandenen Legacy-Felder verlustfrei abbilden oder zusätzlich als
   kanonischen JSON-Payload erhalten.
6. Anzahl, vollständige ID-Menge, Zeitbereich und definierte Feldsummen mit der
   Quelle vergleichen.
7. `PRAGMA integrity_check` ausführen.
8. Konsistenten SQLite-Snapshot erstellen und ebenfalls prüfen.
9. JSON-Quelle weder löschen noch umbenennen.
10. Erst nach Staging-Abnahme die SQLite-Datei als primäre Quelle aktivieren.

Ein Fehler in einem Schritt lässt JSON-Quelle und bisherigen Betrieb
unverändert.

### Backup und Restore

Die laufende Datenbank wird nicht blind als Einzeldatei kopiert. Der Monitor
erzeugt mit der SQLite-Backup-API einen konsistenten Snapshot in eine temporäre
Datei, prüft diesen und ersetzt anschließend den vorherigen Snapshot atomar.

Der Deploy-Agent weist nach:

- welcher Hostpfad gesichert wird;
- ob das Home-Assistant-Backup auf die Synology den Snapshot enthält;
- wie viele Backupgenerationen erhalten bleiben;
- dass ein Restore in ein temporäres Ziel erfolgreich ist;
- dass Integritätsprüfung, Datensatzanzahl und bekannte Test-IDs stimmen.

### Aufbewahrung

Das primäre Langzeitarchiv besitzt standardmäßig keine automatische Löschung.
Eine begrenzte Dashboard- oder Arbeitssicht wird über Zeitabfragen erzeugt und
löscht keine historischen Zeilen. Jede spätere Löschfunktion benötigt
explizite Konfiguration, Vorschau, Backup und Audit-Nachweis.
