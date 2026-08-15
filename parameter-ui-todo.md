# TODO – zentrale Laufzeitparameter mit Home-Assistant-Reglern

**Stand:** 15.08.2026 (`260815.06`)  
**Status:** Konzept / offen – nicht implementiert, nicht deployed  
**Priorität:** P1  
**Abhängigkeiten:** IA-001 aktiver `apps/apps.yaml`-Vertrag, IA-006
Config-Schema, IA-011 Lifecycle-/CI-Tests, stabile AppDaemon-Poll-Laufzeit,
Backup-/Rollback-Nachweis, Home-Assistant-Helper- und Dashboard-API

## 1. Ausgangslage

Die fachlichen Standardwerte sollen seit `260815.03` zentral in
`config.base.json` plus lokaler `config.site.json` liegen; die aktive
`apps.yaml` soll nur AppDaemon-Wiring, Notify-Services und Secrets enthalten.
Das Audit `260815.06` hat jedoch eine aktive `apps/apps.yaml` mit alten
Fach-Overrides gefunden. Änderungen an fachlichen Werten erfordern derzeit
außerdem einen Dateiedit, einen lokalen Test, ein Deployment
und in der Regel einen AppDaemon-Neustart.

Mehrere Parameter beeinflussen dieselbe Mailentscheidung. Insbesondere
Tagesziele, Stundenlimit, Mindestabstand und Wahrscheinlichkeiten sind technisch
korrekt, aber für den Betrieb schwer gemeinsam zu beurteilen. Eine direkte
Abbildung sämtlicher JSON-Felder auf Slider würde diese Komplexität lediglich
in das Dashboard verlagern und wird daher ausdrücklich nicht angestrebt.

## 2. Ziel

Ein zentraler, maschinenlesbarer Parametervertrag soll:

1. sichere Defaultwerte im Repository definieren;
2. ausgewählte Parameter als native Home-Assistant-Regler bereitstellen;
3. Default-, Entwurfs- und aktive Werte klar voneinander trennen;
4. Änderungen erst nach expliziter Validierung und Bestätigung aktivieren;
5. Auswirkungen, Wechselwirkungen und Risiken direkt im Dashboard erklären;
6. aktive Overrides neustartfest und atomar speichern;
7. jederzeit einen sicheren Rückfall auf die versionierten Defaults erlauben;
8. ungültige oder nicht verfügbare Helper fail-closed behandeln;
9. Mail-, Audit- und Archivpfade bei Vorschau und Validierung nicht auslösen.

### Harte Voraussetzungen für den Apply-Modus

Die UI darf nicht über einen reinen Shadow-/Vorschaumodus hinausgehen, bevor:

1. **IA-001** Installer, Backup, Tests und AppDaemon auf dieselbe aktive
   `apps/apps.yaml` vereinheitlicht und dort alle fachlichen Overrides entfernt;
2. **IA-006** ein versioniertes maschinenlesbares Config-Schema für Typen,
   Grenzen und Querverträge bereitstellt;
3. **IA-011** Fake-Hass-/Lifecycle-Tests und verpflichtende CI Resolver, Apply,
   Restart und Rollback absichern.

Kanonische Details:
[implementation-audit-todo.md](./implementation-audit-todo.md).

## 3. Nicht-Ziele

- Keine beliebige Bearbeitung der kompletten JSON-Struktur im Dashboard.
- Keine Slider für Empfänger, BCC, Signatur, Secrets, Entity-IDs oder Pfade.
- Keine UI-Aktivierung von SQLite ohne separaten Backup-/Restore-Nachweis.
- Keine sofortige Aktivierung bereits während des Verschiebens eines Reglers.
- Keine stillen Korrekturen oder automatisches Clamping ungültiger Werte.
- Kein Ersetzen der versionierten Defaults durch ausschließlich in HA
  gespeicherte Zustände.
- Kein Wechsel der Mail-Höhen- oder Radiusgrenzen im Rahmen der
  Erstimplementierung.

## 4. Zielarchitektur

### 4.1 Datenquellen

| Ebene | Zweck | Verbindlichkeit |
| --- | --- | --- |
| `config.base.json` | versionierte fachliche Defaults | kanonisch |
| `config.site.json` | lokale Default-Overrides | kanonisch für den Standort |
| Parameterkatalog | Typ, Einheit, Grenzen, Beschreibung, Abhängigkeiten | kanonisch für UI und Validierung |
| HA-Helper | noch nicht übernommene Entwurfswerte | nicht unmittelbar wirksam |
| `data/runtime-parameters.json` | zuletzt validierte aktive Overrides | wirksam und neustartfest |
| Statussensor | read-only Projektion von Default, Entwurf, Aktiv und Fehlern | Diagnose |

Der Parameter-Resolver bildet beim Start zunächst `base + site`, validiert
anschließend die aktive Override-Datei und erzeugt daraus eine unveränderliche
aktive Konfigurationssicht. Fehlende oder ungültige Overrides führen zum
Defaultwert und zu einem sichtbaren Fehlerstatus; sie dürfen den Start nicht
mit einem unkontrollierten Teilzustand fortsetzen.

### 4.2 Zustände eines Parameters

Jeder UI-Parameter besitzt drei Werte:

- **Default:** aktuell wirksamer Wert aus `config.base.json` plus
  `config.site.json`;
- **Entwurf:** aktueller Wert des HA-Reglers;
- **Aktiv:** zuletzt erfolgreich validierter und übernommener Wert.

Zusätzlich werden `source` (`default` oder `override`), `changed`,
`validation_state`, `applied_at`, `requires_restart` und eine
Parameterkatalog-Version ausgewiesen.

### 4.3 Übernahmeablauf

1. Nutzer verändert einen oder mehrere Regler.
2. Dashboard zeigt „nicht übernommene Änderungen“.
3. Vorschau prüft Typen, Einzelgrenzen und parameterübergreifende Invarianten.
4. Optionaler read-only Replay schätzt die Wirkung auf vorhandene Flugdaten.
5. Nutzer betätigt **Parameter übernehmen**.
6. AppDaemon validiert den kompletten Parametersatz erneut.
7. Bei Erfolg wird ein vollständiger Snapshot atomar geschrieben.
8. Live-sichere Parameter werden als ein konsistenter Satz aktiviert.
9. Neustartpflichtige Parameter werden erst nach kontrolliertem Neustart aktiv.
10. Bei Fehler bleiben aktiver Snapshot und Engine unverändert.

Ein Regler darf niemals während einer Drag-Bewegung unmittelbar produktive
Mailentscheidungen verändern.

## 5. Parameterkatalog

Der Katalog enthält pro Parameter mindestens:

- stabile technische ID;
- Pfad in der effektiven JSON-Konfiguration;
- Helper-Entity-ID;
- Datentyp;
- Einheit;
- Minimum, Maximum und Schrittweite;
- empfohlener Bereich;
- Kurzname und ausführliche Beschreibung;
- Erklärung „Mehr bedeutet …“;
- Erklärung „Weniger bedeutet …“;
- bekannte Wechselwirkungen;
- Validierungsgruppe;
- Sicherheitsstufe;
- Aktivierungsart (`live`, `reschedule`, `restart`);
- Vorschau-/Replay-Fähigkeit;
- Gruppierung für einfache und erweiterte Ansicht.

Defaultwerte werden nicht im Katalog dupliziert. Der Resolver liest sie über
den hinterlegten Config-Pfad aus der effektiven `base + site`-Konfiguration.

## 6. Regler der ersten Ausbaustufe

### 6.1 Einfache Ansicht

#### Meldungsziel pro Tag

- **Ziel:** ein verständlicher Mengenregler statt zwölf separater
  Slot-Min/Max-Werte.
- **Vorgeschlagener Default:** 14 Meldungen pro vollständigem Tag.
- **Vorgeschlagener Bereich:** 0–30, Schrittweite 1.
- **Mehr bedeutet:** mehr ausgewählte geeignete Flüge, sofern Stundenlimit,
  Mindestabstand, Wahrscheinlichkeit und Flugangebot dies zulassen.
- **Weniger bedeutet:** strengere Auswahl; wichtige Niedrigflüge bleiben nur
  dann bevorzugt, wenn die Regelgewichtung dies ausdrücklich vorsieht.
- **Hinweis:** Tagesziel ist kein Versandversprechen.

Die Engine soll das Tagesziel deterministisch auf Zeitfenster verteilen.
Zeitfenster behalten Gewichtungen, aber keine unabhängig bedienbaren
Min/Max-Regler in der einfachen Ansicht. Die ganzzahligen Slot-Ziele müssen
zusammen exakt dem Tagesziel entsprechen.

#### Normale Auswahlwahrscheinlichkeit

- **Config-Bezug:** `email.sampling.probability`.
- **Default:** 80 %.
- **Bereich:** 0–100 %, Schrittweite 5 %.
- **Mehr bedeutet:** mehr geeignete Sample-Flüge bestehen die Zufallsauswahl.
- **Weniger bedeutet:** stärkere Stichprobe.
- **Wechselwirkung:** kann keine durch Tagesziel, Stundenlimit oder
  Mindestabstand gesperrten Flüge freigeben.

#### Niedrigflug-Wahrscheinlichkeit

- **Config-Bezug:** Wahrscheinlichkeit der priorisierten Niedrigflugregel.
- **Default:** 100 %.
- **Bereich:** 0–100 %, Schrittweite 5 %.
- **Mehr bedeutet:** passende niedrige Flüge werden innerhalb der übrigen
  Sicherheitsgrenzen häufiger ausgewählt.
- **Weniger bedeutet:** auch priorisierte niedrige Flüge werden stärker
  stichprobenartig behandelt.
- **Regel:** Bei mehreren passenden Sample-Regeln bleibt die stärkste
  Wahrscheinlichkeit wirksam.

#### Maximale Meldungen pro Stunde

- **Config-Bezug:** `email.sampling.max_per_hour`.
- **Default:** 4.
- **Bereich:** 1–10, Schrittweite 1.
- **Bedeutung:** Sicherheitsgrenze, nicht primäres Mengenziel.
- **Mehr bedeutet:** erlaubt Spitzen, erhöht aber allein nicht automatisch die
  Tagesmenge.
- **Weniger bedeutet:** gleichmäßigere Verteilung, kann das Tagesziel bei
  verdichtetem Flugaufkommen verhindern.

#### Mindestabstand

- **Config-Bezug:** `minimum_gap_minutes_min/max`.
- **Default:** 20–45 Minuten.
- **Bedienung:** gekoppelter Bereich, nicht zwei ungesicherte Einzelregler.
- **Invariante:** Minimum darf Maximum niemals überschreiten.
- **Mehr bedeutet:** stärkere zeitliche Entzerrung und möglicherweise weniger
  Meldungen als Tagesziel.
- **Weniger bedeutet:** dichter aufeinanderfolgende Meldungen.

#### Poll-Intervall

- **Config-Bezug:** `detection.poll_interval_seconds`.
- **Default:** 15 Sekunden.
- **Erstzulässiger Bereich:** 15–60 Sekunden, Schrittweite 5 Sekunden.
- **10 Sekunden bleiben gesperrt**, solange Poll-Callbacks regelmäßig
  13–19 Sekunden benötigen.
- **Mehr bedeutet:** weniger API-Last, aber gröbere Flugbahnauflösung.
- **Weniger bedeutet:** feinere Erfassung, aber höhere API-/Thread-Last.
- **Aktivierung:** kontrolliertes Rescheduling; bei laufendem Callback erst
  nach dessen Abschluss.

### 6.2 Erweiterte Ansicht

Später mögliche Regler:

- `detection.radius_km`;
- Mail-Korridordistanz und -höhen;
- Enrichment-Intervall und maximale Anreicherungen pro Zyklus;
- Versandverzögerung;
- Statistik-Zeiträume;
- ADS-B-Miss-Toleranz.

Diese Regler benötigen höhere Sicherheitsstufen und eigene Wirkungsprognosen.
Mail-Höhe und Mail-Radius sind ausdrücklich von Erfassungsradius und
Statistikkalibrierung zu unterscheiden.

### 6.3 Nicht als Regler

Folgende Werte bleiben Datei-, Secret- oder Betriebsparameter:

- Mail-Empfänger, BCC, Absender und Signatur;
- Notify-Services und Entity-IDs;
- Standort und Referenzflughafen;
- OpenSky-Zugangsdaten;
- Runtime-, Archiv- und Datenbankpfade;
- Slot-Uhrzeiten;
- Mailtexte;
- SQLite-Aktivierung;
- Kommunikations-Master und Extern/Intern-Kanäle – diese bleiben
  `input_boolean`-Schalter.

## 7. Home-Assistant-Helper

Native `input_number`-Helper werden bevorzugt. Sie müssen über die HA-API bzw.
den Helper-Config-Flow verwaltet werden; direkte Änderungen an `.storage`
sind verboten.

Vorgesehene zusätzliche Controls:

- `input_button.overflight_monitor_parameter_preview`;
- `input_button.overflight_monitor_parameter_apply`;
- `input_button.overflight_monitor_parameter_reset`;
- optional gruppenspezifische Reset-Buttons;
- ein Edit-/Freigabeschalter, falls versehentliche Bedienung zusätzlich
  verhindert werden soll.

Helper werden ohne `initial`-Zwang angelegt, damit HA ihre Zustände nach einem
Neustart wiederherstellt. Der aktive Snapshot bleibt dennoch die alleinige
Quelle für produktive Overrides; ein nicht übernommener Helperwert darf nach
einem Neustart nicht automatisch aktiv werden.

## 8. Dashboard-Konzept

Eine eigene Storage-Mode-Ansicht **Parameter** verwendet native Sections- und
Tile-Karten.

### Abschnitt Betriebsstatus

- aktive Release-ID;
- Katalog-/Snapshot-Version;
- Zustand `default`, `customized`, `draft` oder `invalid`;
- Anzahl aktiver Abweichungen;
- Zeitpunkt der letzten Übernahme;
- Hinweis auf neustartpflichtige Änderungen;
- Mail-Guard und Kommunikationsmodus.

### Abschnitt Meldeverhalten

- Meldungsziel pro Tag;
- normale und priorisierte Wahrscheinlichkeit;
- Stundenlimit;
- Mindestabstand.

Jeder Regler erhält unmittelbar davor oder daneben einen verständlichen Text:

- Zweck;
- Default und aktiver Wert;
- Auswirkung höher/niedriger;
- begrenzende Wechselwirkungen;
- Sicherheitswarnung.

### Abschnitt Erfassung

- Poll-Intervall;
- später optional Radius/Miss-Toleranz;
- aktuelle Poll-Laufzeit und Warnung, wenn der gewünschte Takt kürzer als die
  gemessene Callback-Laufzeit ist.

### Abschnitt Änderungen

- Liste Default → Aktiv → Entwurf;
- read-only Vorschauergebnis;
- **Übernehmen** mit Bestätigung;
- **Auf aktive Werte zurücksetzen**;
- **Auf Defaults zurücksetzen** mit Bestätigung.

Die Oberfläche darf nicht den Eindruck vermitteln, dass ein höheres
Stundenlimit automatisch mehr Mails erzeugt oder dass ein Tagesziel garantiert
erreicht wird.

## 9. Vorschau und Wirkungsprognose

Vor Übernahme soll ein read-only Replay gegen einen klar ausgewiesenen Zeitraum
möglich sein. Die Vorschau:

- löst keine Notify-Aktion aus;
- schreibt kein Mail-Audit und keine Outbox;
- verändert weder Archiv noch aktiven Snapshot;
- zeigt bisherige und erwartete Auswahlzahl;
- nennt das zuerst begrenzende Gate;
- zeigt die Verteilung auf Zeitfenster;
- kennzeichnet kleine Datenmengen als unsichere Prognose.

Eine Vorschau ist eine historische Simulation, keine Garantie für künftiges
Flugaufkommen.

## 10. Validierungsregeln

Mindestens folgende Prüfungen sind erforderlich:

- Typ und Wertebereich jedes Parameters;
- `minimum_gap_min <= minimum_gap_max`;
- Erfassungsradius innerhalb des Provider-Limits;
- Poll-Intervall nicht unter zulässigem Mindestwert;
- Mail-Korridor nicht außerhalb des Erfassungsradius;
- abgestufte Höhen-/Distanzgrenzen bleiben logisch sortiert;
- Wahrscheinlichkeiten zwischen 0 und 1 intern bzw. 0–100 % in der UI;
- Tagesziel und Stundenlimit sind miteinander plausibel;
- keine unbekannten Parameter-IDs;
- keine teilweise Übernahme einer Validierungsgruppe;
- Snapshot-Katalog-Version ist kompatibel;
- fehlende/unavailable Helper führen nicht zu `0`, sondern zu einem
  expliziten Fehler und unverändertem aktiven Wert.

Ungültige Werte werden abgelehnt. Es erfolgt kein stilles Clamping.

## 11. Persistenz und Recovery

`data/runtime-parameters.json` wird atomar über temporäre Datei, `fsync` und
`os.replace` veröffentlicht. Der Snapshot enthält:

- Schema-/Katalog-Version;
- aktive Overrides;
- Defaults-Hash;
- Zeitstempel;
- Release-ID;
- Validierungsergebnis;
- optional den vorherigen Snapshot für schnellen Rollback.

Bei beschädigtem Snapshot:

1. Mailentscheidung fail-closed;
2. Fehlerstatus in HA;
3. keine automatische Teilübernahme;
4. kontrollierter Fallback auf Defaults nur nach klar definierter Policy;
5. Audit-Log ohne Empfänger oder Mailinhalt.

## 12. Testkonzept

### Unit-Tests

- eindeutige Katalog-IDs und Entity-IDs;
- jeder Config-Pfad existiert;
- Default liegt im zulässigen Bereich;
- Typ-/Grenzvalidierung;
- parameterübergreifende Invarianten;
- Prozentdarstellung ↔ interne Wahrscheinlichkeit;
- deterministische Tageszielverteilung;
- Resolver-Priorität Default → Site → aktiver Override;
- unavailable/unknown Helper;
- Katalog-/Snapshot-Versionswechsel;
- keine Mutation der Eingabekonfiguration.

### Persistenztests

- atomarer Snapshot-Write;
- Schreibfehler erhält vorherigen Snapshot;
- beschädigte Datei wird nicht teilweise geladen;
- Neustart übernimmt nur zuletzt bestätigte Werte;
- nicht übernommene Sliderwerte bleiben Entwurf;
- Reset einzelner Parameter und Reset aller Parameter.

### AppDaemon-Integrationstests

- Listener erst in `initialize()`;
- Preview, Apply und Reset;
- keine mehrfach gestapelten Timer;
- Poll-Rescheduling ohne parallele Polls;
- Statussensoren nach Erfolg und Fehler;
- Mail bleibt bei ungültigem Parametersatz gesperrt.

### Replay-/Regressionstests

- Defaults erzeugen exakt das bisherige Verhalten;
- bestehendes Profil ergibt im Referenz-Replay weiterhin die erwartete
  Größenordnung;
- Vorschau hat keine Notify-, Audit-, Outbox- oder Persistenzseitenwirkungen;
- Höhe und Radius bleiben in der ersten Ausbaustufe unverändert.

### Dashboard-/HA-Tests

- Helper-Grenzen und Schrittweiten stimmen mit dem Katalog überein;
- mobile und Desktop-Darstellung;
- Beschreibungen sind ohne technische Vorkenntnisse verständlich;
- Bestätigungsdialoge für Apply/Reset;
- Storage-Dashboard und lokaler Spiegel sind synchron;
- keine veralteten Entity-Referenzen.

## 13. Migration

1. Katalog und Resolver implementieren, noch ohne aktive HA-Overrides.
2. Bestehende effektive Werte als Referenzmanifest erfassen.
3. Helper über HA-API anlegen.
4. Dashboard lokal vorbereiten und testen.
5. Shadow-Modus: Slider und Vorschau sichtbar, Apply noch gesperrt.
6. Replay beweist Gleichheit der Defaultentscheidungen.
7. Backup von App, Site-Config, `apps.yaml`, Archiv und Dashboard.
8. Deployment mit Mail-Master und External-Helper `off`.
9. Live-Smoke für Resolver, Snapshot und Dashboard.
10. Bestehende Werte als ersten aktiven Snapshot übernehmen.
11. Apply freigeben.
12. Mailbetrieb erst nach vollständiger Gate-Prüfung wieder aktivieren.

## 14. Rollback

Rollback muss ohne Löschen der Helper möglich sein:

1. Mail-Master und External-Helper `off`;
2. Runtime-Override-Funktion deaktivieren;
3. vorherigen App-Code und Parameterkatalog wiederherstellen;
4. aktiven Snapshot sichern und aus dem Wirksamkeitspfad entfernen;
5. AppDaemon starten;
6. effektive Werte gegen das Vorher-Manifest prüfen;
7. Mailbetrieb nur nach erneutem Smoke freigeben.

Die vorhandenen Helper dürfen anschließend als ungenutzte Entwurfswerte
bestehen bleiben, bis die Ursache geklärt ist.

## 15. Umsetzungspakete

### Paket A – Vertrag und Resolver

- Parameterkatalog;
- Resolver;
- Validierung;
- read-only Statusprojektion;
- Unit-Tests.

### Paket B – Persistenz und Bedienaktionen

- atomarer Snapshot;
- Preview/Apply/Reset;
- Neustartverhalten;
- Audit und Fehlerzustände.

### Paket C – Home Assistant und Dashboard

- native Helper;
- lokale Dashboard-Quelle;
- Storage-Mode-Deployment;
- Beschreibungen und Bestätigungen.

### Paket D – vereinfachtes Tagesziel

- ein tägliches Mengenziel;
- deterministische Slot-Gewichtung;
- Migration der bestehenden sechs Min/Max-Spannen;
- Replay-Vergleich.

### Paket E – erweiterte Parameter

- Poll-Rescheduling;
- optionale Geometrie-/Enrichment-Regler;
- zusätzliche Plausibilitätsprüfungen;
- Wirkungsprognose.

## 16. Definition of Done

Das TODO ist erst erledigt, wenn:

- alle vorgesehenen Parameter im Katalog vollständig beschrieben sind;
- Defaults ausschließlich aus `base + site` stammen;
- Entwurf und aktive Werte technisch getrennt sind;
- Apply atomar und fail-closed arbeitet;
- Reset zuverlässig auf aktuelle Defaults zurückführt;
- Neustarts keine unbestätigten Werte aktivieren;
- Vorschau nachweislich ohne Seitenwirkungen arbeitet;
- Dashboard Default, Aktiv, Entwurf und Wirkung verständlich zeigt;
- vollständige Testsuite und neue Integrations-/Replaytests grün sind;
- Backup und Rollback praktisch geprüft wurden;
- Dokumentation, Release-ID und Dashboard-Spiegel aktuell sind;
- Live-Smoke bestanden ist;
- Mailbetrieb erst danach explizit wieder freigegeben wurde.
