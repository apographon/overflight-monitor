# Overflight Monitor – konsolidierter Implementierungs-Backlog

**Stand:** 15.08.2026 (`260815.06`, nur lokal dokumentiert)  
**Basis:** vollständiges Implementierungs-Audit vom 15.08.2026, 212 grüne Tests,
Branch-Coverage 73 %, read-only Replay von 10.649 Archivdatensätzen und
read-only Prüfung des produktiven Home-Assistant-/AppDaemon-Zustands  
**Zweck:** ein einziges priorisiertes Arbeitsprogramm für Korrektheit,
Resilienz, Architektur, Fehlerbehandlung, Testbarkeit und die geplante
Tages-Korridorkarte

Diese Datei konsolidiert nur aktuell bestätigte oder weiterhin relevante
Findings. Die ausführliche historische Evidenz bleibt in
[code_review_findings.md](./code_review_findings.md). Eine Checkbox darf erst
geschlossen werden, wenn Code, Tests, Dokumentation, Release und – falls
betroffen – Live-Smoke gemeinsam abgeschlossen sind.

## 1. Prioritäts- und Bewertungsmodell

### Priorität

- **P0 – Aktivierungssperre:** darf unter keinen Umständen produktiv aktiviert
  werden, bevor der Nachweis erbracht ist. Ein bereits deaktivierter optionaler
  Pfad kann bei offenem P0 weiterhin deaktiviert bleiben.
- **P1 – nächstes Korrekturpaket:** konkrete Gefahr für Reproduzierbarkeit,
  Datenvollständigkeit, Kommunikationssicherheit oder Dauerbetrieb.
- **P2 – wichtig:** realer Fehler, Testloch oder Betriebsrisiko, aber kein
  unmittelbarer Stop-the-line-Fall.
- **P3 – Verbesserung:** wartungsrelevante oder optionale Verbesserung mit
  begrenzter kurzfristiger Auswirkung.

### Umsetzungsklasse

- **S – einfach/schnell, geringes Risiko:** kleine, klar abgrenzbare Änderung;
  normalerweise höchstens ein bis drei Dateien plus Tests und Doku.
- **M – mittlerer Eingriff:** mehrere gekoppelte Pfade oder Migration eines
  Vertrags; Staging und gezielte Integrationstests erforderlich.
- **L – großer/risikoreicher Umbau:** Persistenz-, Scheduling-, Datenmodell-
  oder Architekturänderung; phasenweise Einführung und expliziter Rollback.

### Gefahr

- **hoch:** kann Daten verlieren, externe Kommunikation falsch steuern,
  Deployment/Restore unbrauchbar machen oder den Dauerbetrieb blockieren.
- **mittel:** erzeugt falsche Betriebsanzeigen, unvollständige Ergebnisse,
  unnötige Last oder schwer diagnostizierbare Fehler.
- **niedrig:** primär Wartbarkeit, Komfort oder zusätzliche Darstellung.

## 2. Entscheidungsübersicht

| ID | Priorität | Umsetzung | Gefahr | Thema | Empfehlung |
| --- | --- | --- | --- | --- | --- |
| IA-001 | P1 | M | hoch | aktive `apps.yaml` liegt außerhalb des Deploy-Vertrags | zuerst beheben |
| IA-002 | P1 | S | hoch | Live-Release nicht aus Git reproduzierbar | direkt nach IA-001 committen/pushen |
| IA-003 | P1 | L | hoch | Neustart verliert laufende Erkennungszustände | eigenes Persistenzpaket |
| IA-004 | P1 | L | hoch | Poll-Pfad skaliert nicht mit dem Archiv | Statistik/Persistenz entkoppeln |
| IA-005 | P2 | S | mittel | Mail-Problemzustand bleibt fälschlich aktiv | Quick Win |
| IA-006 | P2 | M | mittel | vollständiges Config-Schema fehlt | vor Parameter-UI |
| IA-007 | P2 | M | mittel | OpenSky-Enrichment kann alte Flüge verdrängen | Queue-Vertrag korrigieren |
| IA-008 | P1 | M | hoch | SMTP-/Notify-Vertrag nicht Ende-zu-Ende bewiesen | vor weiterer Mailausweitung |
| IA-009 | P2 | S | mittel | Installer validiert Dashboard nicht als YAML | Quick Win |
| IA-010 | P2 | L | hoch | Archiv liegt in internem HA-`.storage`-Pfad | kontrollierte Migration |
| IA-011 | P2 | S–M | mittel | Wrapper-Lifecycle und CI unzureichend abgesichert | früh vor Umbauten |
| IA-012 | P0 bedingt | L | hoch | SQLite-Backup/Restore nicht produktiv abgenommen | deaktiviert lassen |
| IA-013 | P3 | L | niedrig | Engine und Wrapper sind zu monolithisch | nur schrittweise refaktorieren |
| IA-014 | P2 | M | niedrig | Tages-Korridorkarte fehlt | Datenmodell zuerst, UI danach |
| IA-015 | P3 | M–L | niedrig | vollständige Track-Samples fehlen | nur nach MVP-Bewertung |

## 3. Sofortige Korrekturpakete

### IA-001 – Aktiven `apps.yaml`-Pfad mit Deploy-Vertrag vereinheitlichen

**Priorität:** P1  
**Umsetzung:** M  
**Gefahr:** hoch  
**Kategorie:** Deployment, Konfiguration, Reproduzierbarkeit

#### Befund

Der produktive AppDaemon-App-Pfad ist `/config/apps`. AppDaemon liest deshalb
die App-Definition aus `apps/apps.yaml`. Installer, lokale Vorlage und
Regressionstest behandeln derzeit dagegen die Datei `apps.yaml` im
Addon-Config-Root. Auf dem Produktivsystem existieren beide Dateien:

- Root-Datei: bereinigtes Wiring ohne Fachparameter;
- tatsächlich aktive Datei im App-Verzeichnis: weiterhin mit alten
  Fach-Overrides wie `poll_interval`, Mail-Helpern und `paths`.

Damit ist die dokumentierte Zentralisierung auf `config.base.json` plus
`config.site.json` nicht vollständig wirksam. Ein Fresh Install kann außerdem
eine formal erfolgreiche Installation liefern, ohne eine am aktiven Ort
ladbare App-Definition anzulegen.

#### TODO

- [ ] Den kanonischen AppDaemon-Config-Pfad anhand der laufenden
  `appdaemon.yaml`, des Startlogs und eines leeren Testziels festlegen.
- [ ] Lokale Source-Struktur so ändern, dass exakt die von AppDaemon gelesene
  `apps/apps.yaml` als Example/Wiring-Vertrag modelliert wird.
- [ ] Installer-Quelle, Ziel, Backup, Rollback, `--check` und `--dry-run`
  gemeinsam auf diesen Pfad umstellen.
- [ ] Bestehende Root-Datei nur kontrolliert migrieren oder als bewusst
  unbenutzte Altlast entfernen; keine zwei gültig aussehenden Dateien behalten.
- [ ] Produktive aktive Datei lokal-first von Fachparametern bereinigen.
- [ ] Test ergänzen, der einen leeren AppDaemon-Zielbaum installiert und danach
  exakt eine ladbare App-Definition am aktiven Pfad nachweist.
- [ ] Negativtest ergänzen: eine bereinigte Root-Datei darf eine veraltete
  aktive Datei nicht verdecken.
- [ ] Backup-/Rollback-Test muss die aktive App-Definition einschließen.
- [ ] Live-Smoke muss im Initialisierungslog nur noch Wiring-/Secret-Argumente
  zeigen; effektive Fachwerte müssen aus dem gemergten JSON-Bundle stammen.

#### Abnahme

- Ein Fresh Install lädt die App ohne manuelles Kopieren.
- Lokal, Installer-Ziel und produktiv aktiver Pfad sind eindeutig.
- Die aktive `apps.yaml` enthält keine Fachparameter.
- Ein absichtlich in `config.site.json` geänderter ungefährlicher Testwert ist
  nach Restart wirksam und wird nicht von AppDaemon-Args überschrieben.
- Rollback stellt Code und aktive App-Definition gemeinsam wieder her.

#### Rollback

Vor Migration aktive und Root-`apps.yaml` getrennt sichern. Bei Fehlschlag
AppDaemon stoppen, beide Dateien bytegenau zurückspielen, AppDaemon starten und
Version, Initialisierung und letzten Poll prüfen.

---

### IA-002 – Release `260815.05/.06` vollständig aus Git reproduzierbar machen

**Priorität:** P1  
**Umsetzung:** S  
**Gefahr:** hoch  
**Abhängigkeit:** IA-001 muss vorher geklärt sein

#### Befund

Der laufende Release `260815.05` ist gegenüber `HEAD`/`origin/main` nur im
Working Tree vorhanden. Ein frischer Clone, eine zweite Maschine oder ein
Git-basierter Rollback kann den Live-Stand nicht reproduzieren.

#### TODO

- [ ] Vor dem Commit IA-001 korrigieren, damit kein bekannter falscher
  Pfadvertrag als neuer Sollstand festgeschrieben wird.
- [ ] Vollständigen Diff einschließlich neuer Dokumente, Examples,
  `DEPLOYED_VERSION` und Tests prüfen.
- [ ] PII-Guard, vollständige Tests, `git diff --check`, Installer-Check und
  Dry-Run ausführen.
- [ ] Einen fachlich geschlossenen Commit für den tatsächlich deploybaren
  Release erstellen.
- [ ] Push ausführen und `HEAD == origin/main` nachweisen.
- [ ] Source-/Live-Manifest für alle Laufzeitdateien vergleichen.

#### Abnahme

Ein frischer Clone kann mit dokumentiertem Kommando denselben Runtime-Hash und
dieselbe Release-ID erzeugen wie das produktive System.

---

### IA-005 – Mail-Problemstatus mit dem aktuellen Guard synchronisieren

**Priorität:** P2  
**Umsetzung:** S  
**Gefahr:** mittel  
**Kategorie:** Errorhandling, Observability

#### Befund

Live ist der Mail-Guard `armed`, der Delivery-Modus `external` und die Queue
leer. Gleichzeitig bleibt der Problem-Binary-Sensor mit dem historischen Code
`email_disabled` auf `on`. Der Preflight setzt den Fehler, löscht ihn bei einer
später erfolgreichen Neubewertung aber nicht zuverlässig.

#### TODO

- [ ] Problemcodes in **aktuell prüfbar**, **transient**, **terminal** und
  **manuell zu quittieren** klassifizieren.
- [ ] `email_disabled`, fehlende Helper und behobene Template-/Notify-Probleme
  bei erfolgreichem Preflight gezielt löschen.
- [ ] Andere, nicht zum aktuellen Check gehörende Fehler nicht pauschal löschen.
- [ ] Preflight bei relevanten Kanal-/Config-Transitions erneut ausführen oder
  eine gemeinsame idempotente Health-Reconciliation einführen.
- [ ] Tests für `disabled → enabled`, `missing → available`, parallelen
  historischen Fehler und Restart ergänzen.

#### Abnahme

Guard und Problemsensor können keinen logisch widersprüchlichen Zustand mehr
anzeigen. Jeder Löschpfad ist durch einen konkreten positiven Gegencheck
begründet.

---

### IA-009 – Dashboard-Quelle im Installer wirklich als YAML validieren

**Priorität:** P2  
**Umsetzung:** S  
**Gefahr:** mittel

#### Befund

Der Installer prüft Dateiendung, UTF-8, Nicht-Leere und NUL-Bytes, aber keine
YAML-Syntax oder Dashboard-Grundstruktur. Eine beliebige Textdatei kann den
Dry-Run bestehen.

#### TODO

- [ ] Verfügbaren YAML-Parser im lokalen und AppDaemon-Zielsystem festlegen.
- [ ] Syntax und Mindeststruktur (`views` bzw. erlaubtes Raw-Dashboard-Format)
  vor dem ersten Ziel-Write validieren.
- [ ] Tests für gültiges Dashboard, Syntaxfehler, falschen Root-Typ,
  unbekritische Custom Cards und Nicht-YAML-Datei ergänzen.
- [ ] Bei fehlendem Parser fail-closed mit verständlicher Meldung oder bewusst
  auf eine lokal garantierte Validierung vor dem Transport setzen.

#### Abnahme

README/Text, kaputtes YAML und strukturell falsches YAML werden abgewiesen;
das produktive Dashboard besteht Check, Dry-Run und Installation.

## 4. Resilienz- und Datenintegritätspakete

### IA-003 – Laufende Erkennungszustände restartfest persistieren

**Priorität:** P1  
**Umsetzung:** L  
**Gefahr:** hoch  
**Kategorie:** Datenverlust, Lifecycle

#### Befund

Das HA-Archiv speichert nur `completed`. Bei AppDaemon-Restart gehen `active`,
`candidates`, `pending_verification`, Miss-Zähler und `previous_icaos`
verloren. Ein Flug, der beim Restart bereits im Radius ist, kann durch den
Baseline-Poll nie als Eintritt erkannt werden und vollständig fehlen.

#### Zielbild

Ein getrenntes, versioniertes Runtime-Snapshot speichert nur die für einen
korrekten Wiederanlauf notwendigen offenen Zustände. Das unveränderliche
Langzeitarchiv `completed` bleibt eine separate Source of Truth.

#### TODO

- [ ] Persistenzvertrag für `active`, `candidates`, `pending_verification`,
  `previous_icaos`, Miss-Zähler und offene Mailreferenzen definieren.
- [ ] Schema-Version, Erstellzeit, letzte erfolgreiche Poll-Zeit und
  Config-/Release-Version mitspeichern.
- [ ] Atomaren Writer mit `fsync`, Replace und Korruptions-Fallback verwenden.
- [ ] Beim Start Alter und Plausibilität prüfen; zu alte offene Zustände nicht
  blind als aktiv übernehmen.
- [ ] Recovery-Regeln für Flug noch sichtbar, Flug verschwunden, Provider
  offline, Snapshot korrupt und Release-Schemawechsel festlegen.
- [ ] Doppelte Archivierung durch stabile Flight-ID verhindern.
- [ ] Snapshot nach jeder relevanten Zustandsänderung oder debounced schreiben;
  nicht pauschal das gesamte Langzeitarchiv duplizieren.
- [ ] Crash-Injection-Tests vor/nach Schreiben und während Finalisierung
  ergänzen.
- [ ] Replay-Harness um Restart an frei wählbarer Archiv-/Snapshot-Position
  erweitern.

#### Abnahme

Tests decken Restart mit aktivem Flug, Candidate, Pending Verification,
Providerfehler und beschädigtem Snapshot ab. Kein Vorgang geht verloren oder
wird doppelt abgeschlossen.

#### Rollback

Neue Snapshot-Datei ist additiv. Bei Problemen neuen Loader per Feature Flag
deaktivieren; bestehendes `completed`-Archiv bleibt unangetastet.

---

### IA-004 – Polling, Persistenz und Statistik entkoppeln

**Priorität:** P1  
**Umsetzung:** L  
**Gefahr:** hoch  
**Kategorie:** Performance, Dauerbetrieb

#### Befund

Im 15-Sekunden-Poll werden ADS-B, Mailqueue, komplette Archivklassifikation,
Fingerprint, Tagesstatistik, 30-Tage-Trend, Breakdown und zahlreiche
HA-Projektionen synchron ausgeführt. Beim aktuellen Archiv benötigt allein der
30-Tage-Trend ungefähr 2,63 Sekunden. Im Live-Smoke wurden regelmäßig
13–19 Sekunden Callback-Laufzeit beobachtet.

#### Zielbild

- **Fast path, 15 s:** ADS-B-Erkennung, Miss-Toleranz, Abschluss, fällige Mails,
  minimale Live-Entities.
- **Event path:** Archiv nur bei tatsächlicher Änderung atomar persistieren.
- **Slow path, 1–5 min:** Tages-/Korridorwerte inkrementell aktualisieren.
- **Very slow path, 15–60 min oder bei Tageswechsel:** 30-Tage-Trend und große
  Breakdown-Aggregate.

#### TODO

- [ ] Pro Poll Teilschritt-Timings und Ergebnisstatus intern messen.
- [ ] Vollständige Re-Klassifikation historischer Datensätze aus dem Fast Path
  entfernen; Migration einmalig/versioniert ausführen.
- [ ] Dirty-Generation statt vollständiger JSON-Serialisierung für
  Änderungsprüfung verwenden.
- [ ] Statistikaggregate inkrementell oder aus Tages-Buckets berechnen.
- [ ] Separate AppDaemon-Timer mit Reentrancy-Guard und eindeutigem
  Ownership-Modell einführen.
- [ ] HA-State-Updates nur bei geändertem Fingerprint veröffentlichen.
- [ ] Netzwerktimeouts gegen Pollintervall abstimmen; keine unkontrollierte
  Callback-Queue erzeugen.
- [ ] Lasttest mit mindestens 10.649, 50.000 und 100.000 synthetisch
  vervielfachten, anonymisierten Datensätzen ergänzen.

#### Abnahme

100 aufeinanderfolgende Fast-Path-Polls bleiben deutlich unter 15 Sekunden,
erzeugen keine AppDaemon-Queue-Warnung und liefern identische Erkennungs- und
Mailentscheidungen wie der Referenzlauf.

#### Rollback

Slow-Path-Timer und inkrementelle Aggregate per Feature Flag deaktivierbar
halten; alte Berechnung für einen Release als Vergleichspfad read-only
beibehalten.

---

### IA-008 – SMTP-/Notify-Vertrag Ende-zu-Ende beweisen

**Priorität:** P1  
**Umsetzung:** M  
**Gefahr:** hoch  
**Kategorie:** externe Kommunikation

#### Befund

Der Code kann nur die Übergabe an den Home-Assistant-Notify-Service als
`submitted` bestätigen. Nicht vollständig bewiesen sind Empfängersemantik,
BCC-Verhalten, Fehlerantworten, doppelte Übergabe bei unklarem Transportzustand
und tatsächliche Zustellung beim produktiven SMTP-Pfad.

#### TODO

- [ ] Staging-Notify-/SMTP-Ziel mit ausschließlich synthetischen
  `@example.com`-Dokumentationswerten und lokalem echten Testpostfach festlegen.
- [ ] Verhalten von `target`, BCC, leerer Empfängerliste und ungültigem Service
  gegen die installierte HA-Version testen.
- [ ] Timeout nach möglicherweise angenommener Serviceanforderung als
  `unknown` statt automatisch sicher retrybar bewerten.
- [ ] Nachweisen, welche Fehler AppDaemon synchron zurückliefert und welche nur
  im HA-/SMTP-Log erscheinen.
- [ ] Auditstatus `submitted` klar von `delivered` trennen.
- [ ] Crash-/Restart-Test zwischen `submitting`, Serviceaufruf und
  Ergebnis-Audit durchführen.
- [ ] Entscheidung zum Sent-Ordner dokumentieren: bewusst nicht vorhanden oder
  kontrollierter IMAP-Append als separates P3-Paket.

#### Abnahme

Eine Testmatrix dokumentiert für jeden Kanal Übergabe, Empfänger, Auditstatus,
Retry/Unknown-Verhalten und beobachtbares Fehlerbild. Keine echte externe
Adresse erscheint in Repo oder Testartefakt.

---

### IA-010 – Archiv aus Home Assistants internem `.storage` migrieren

**Priorität:** P2  
**Umsetzung:** L  
**Gefahr:** hoch

#### Befund

Der Monitor nutzt einen internen HA-`.storage`-Pfad als Langzeitarchiv.
Direkte Fremddateien in diesem Bereich sind betrieblich ungünstig und nicht Teil
eines stabilen öffentlichen HA-Vertrags.

#### TODO

- [ ] AppDaemon-eigenen, backupfähigen Zielpfad festlegen.
- [ ] Quell-/Zielmanifest, Datensatzanzahl, IDs und Hashes vergleichen.
- [ ] Migration nur bei gestopptem AppDaemon und mit externem Backup erlauben.
- [ ] Für mindestens einen Release read-only Fallback auf die alte Quelle
  vorsehen; keine automatische Löschung.
- [ ] Installer, Replay, Dashboard-Attribute, Backup und Restore gemeinsam
  umstellen.
- [ ] Zwei Neustarts und idempotente Wiederholung testen.

#### Abnahme

Quell- und Zielbestand sind vollständig, eindeutig und wiederherstellbar; das
alte Archiv bleibt bis nach T+24h-Abnahme unverändert erhalten.

---

### IA-012 – SQLite-Langzeitarchiv erst nach Restore-Nachweis aktivieren

**Priorität:** P0, sobald Aktivierung geplant wird  
**Umsetzung:** L  
**Gefahr:** hoch  
**Aktueller Schutz:** produktiv deaktiviert lassen

#### TODO

- [ ] Konsistenten SQLite-Snapshot über Backup-API erzeugen.
- [ ] Snapshot außerhalb des AppDaemon-Volumes sichern.
- [ ] Synology-/HA-Backupaufnahme nachweisen.
- [ ] Restore in ein leeres Testziel durchführen und Integrität prüfen.
- [ ] Datensatzanzahl, eindeutige IDs und Stichprobenfelder gegen JSON-Quelle
  vergleichen.
- [ ] Cutover- und Rollback-Runbook mit maximal tolerierbarer Downtime testen.

#### Abnahme

Nicht nur Backup-Erstellung, sondern ein erfolgreicher vollständiger Restore
ist protokolliert. Vorher bleibt `long_term_storage.enabled=false`.

## 5. Fehlerbehandlung, Testbarkeit und Wartbarkeit

### IA-006 – Versioniertes vollständiges Config-Schema einführen

**Priorität:** P2  
**Umsetzung:** M  
**Gefahr:** mittel  
**Abhängigkeit:** vor produktiver Parameter-UI abschließen

#### TODO

- [ ] Typ, Pflichtfeld, Wertebereich und Einheit jedes Parameters aus
  [config-reference.md](./config-reference.md) maschinenlesbar abbilden.
- [ ] Querverträge prüfen: Min ≤ Max, Slotzeiten lückenfrei/überlappungsfrei,
  positive Intervalle, gültige Entity-IDs, sichere Pfade, erlaubte Enums.
- [ ] Base, Site und aktiven Override erst einzeln, dann als gemergtes Bundle
  validieren.
- [ ] Fehler gesammelt und mit JSON-Pfad ausgeben; keine nackten
  `KeyError`/`ValueError` im Poll.
- [ ] Kommunikationsrelevante Fehler fail-closed behandeln, reine
  Statistikfehler dürfen Erkennung nicht blockieren.
- [ ] Versionsmigration und Unknown-Key-Policy festlegen.

#### Abnahme

Alle dokumentierten Parameter besitzen Positiv-, Grenzwert- und Negativtests.
Eine ungültige Config startet keine externe Kommunikation und nennt den
konkreten fehlerhaften Pfad.

---

### IA-007 – OpenSky-Enrichment fair und fälligkeitsgesteuert machen

**Priorität:** P2  
**Umsetzung:** M  
**Gefahr:** mittel

#### Befund

`retry_after_minutes` wird eingelesen, aber nicht als Fälligkeit verwendet.
Die Queue sortiert neueste Flüge zuerst. Bei dauerhaftem Zufluss können alte
Flüge unbegrenzt warten.

#### TODO

- [ ] `next_enrichment_at`, Versuchszahl und letzten stabilen Fehlercode
  persistieren.
- [ ] Nur fällige Einträge auswählen.
- [ ] Sortierung nach Fälligkeit und Alter; aktive zeitkritische Flüge dürfen
  begrenzt bevorzugt werden, ohne alte dauerhaft zu verdrängen.
- [ ] HTTP 429 inklusive `Retry-After`, 5xx, Timeout, DNS/TLS und terminale 4xx
  unterscheiden.
- [ ] Providerweiten Backoff mit Jitter und kompakter Logaggregation ergänzen.
- [ ] Deterministische Queue-Tests mit kontinuierlich neuen Einträgen,
  Rate-Limit und Restart erstellen.

#### Abnahme

Jeder retryfähige Eintrag wird innerhalb einer definierten Maximalzeit erneut
versucht; kein nicht fälliger Eintrag verbraucht Providerkontingent.

---

### IA-011 – Wrapper-Lifecycle-Tests und verpflichtende CI

**Priorität:** P2  
**Umsetzung:** S–M  
**Gefahr:** mittel

#### Befund

Die 212 Unit-Tests sind stark für pure Engine-Regeln, erreichen aber nur 42 %
Branch-Coverage im HA-Wrapper. Vollständige `initialize()`-/`poll()`-Ketten,
Callback-Reihenfolge und Restart-Szenarien fehlen. Es existiert keine
verpflichtende CI.

#### TODO

- [ ] Wiederverwendbaren Fake-Hass mit State Store, Listenern, Timern,
  Service-Calls und Fehlerinjektion bauen.
- [ ] Vollständiges `initialize()` mit gültiger und ungültiger Config testen.
- [ ] Einen kompletten Poll von ADS-B-Antwort bis Archiv-/HA-Projektion testen.
- [ ] Kanalwechsel während offener Mail, Button, Restart und HA-State-Fehler
  abdecken.
- [ ] Golden-Master nur für stabile fachliche Resultate, nicht für komplette
  volatile Logs verwenden.
- [ ] CI für Unit-Suite, Branch-Coverage-Schwelle, `bash -n`,
  Installer-Tests, `git diff --check` und PII-Guard einrichten.
- [ ] Coverage-Ziel schrittweise definieren: Wrapper zunächst ≥60 %, danach
  risikobasiert erhöhen.

#### Abnahme

Jeder P1-Pfad besitzt mindestens einen End-to-End-Test innerhalb des
Fake-Hass-Harness; Pull Requests können die Pflichtprüfungen nicht umgehen.

---

### IA-013 – Monolithen nur risikogesteuert zerlegen

**Priorität:** P3  
**Umsetzung:** L  
**Gefahr der Nichtbehebung:** niedrig  
**Umbau-Risiko:** hoch

#### Befund

Engine und Wrapper bündeln Erkennung, Statistik, Mail, Persistenz,
HA-Projektion und Mapping. Sehr lange Funktionen erschweren isolierte Tests.
Ein Big-Bang-Refactor wäre wegen der produktiven Zustandsmaschine riskanter als
der aktuelle Wartbarkeitsnachteil.

#### TODO

- [ ] Keine reine Dateiaufteilung ohne fachlichen Nutzen durchführen.
- [ ] Zuerst Charakterisierungstests um lange Funktionen ergänzen.
- [ ] Bei ohnehin nötigen Änderungen kleine Komponenten extrahieren:
  `DetectionService`, `DailyStatistics`, `MailDispatcher`,
  `HaProjectionPublisher`, `RuntimeSnapshotStore`.
- [ ] Dataclasses/TypedDicts an Modulgrenzen verwenden.
- [ ] Nach jedem Extraktionsschritt Replay-Ausgabe und Tests gegen Referenz
  vergleichen.

#### Abnahme

Keine Verhaltensänderung, kein Big-Bang-Branch und jederzeit einzeln
rückrollbare Extraktionen.

## 6. Neues Produkt-TODO: Tages-Korridorkarte

### IA-014 – Historische Korridorüberflüge eines Tages visualisieren

**Priorität:** P2  
**Umsetzung:** M  
**Gefahr:** niedrig  
**Produktwert:** hoch  
**Scope:** keine Live-Karte; exakt ein lokaler Kalendertag je Ansicht

#### 6.1 Fachliches Ziel

Die Dashboard-Ansicht soll auf einer Karte bzw. räumlichen Darstellung
verständlich zeigen:

- wo die an diesem Tag erkannten Überflüge den Beobachtungsbereich durchquert
  haben;
- welche Spuren zum Core-Korridor, zum äußeren Niedrigflugbereich oder nur zum
  allgemeinen Erfassungsradius gehören;
- in welchem Höhenband ein Flug den relevanten Bereich passiert hat;
- welche Spur zu einem gemeldeten, nicht gemeldeten oder manuell als störend
  markierten Flug gehört;
- wie vollständig die Darstellung angesichts von ADS-B-Poll-Lücken ist.

Die Karte ist eine **Tagesauswertung**, kein Radar und keine
Echtzeitverfolgung.

#### 6.2 Aktuelle Datengrenze

Aktuelle abgeschlossene Datensätze enthalten:

- `closest_latitude` / `closest_longitude`;
- `closest_altitude_ft`;
- `last_latitude` / `last_longitude`;
- Zeit, Entfernung, Regeln, Klassifizierung und Mail-/Feedbackstatus.

Ein unveränderlicher erster GPS-Punkt fehlt. `last_*` wird während des Flugs
überschrieben. Alte Flüge dürfen deshalb nicht als vollständige Start-Ende-
Route dargestellt werden. Für Legacy-Daten ist nur ein Punkt am nächsten
Anflug oder eine ausdrücklich als unvollständig markierte Linie
`closest → last` zulässig.

#### 6.3 Empfohlenes MVP-Datenmodell

Für neue Flüge werden beim ersten sicheren Snapshot zusätzlich persistiert:

```json
{
  "track_schema_version": 1,
  "track_start": {
    "latitude": 0.0,
    "longitude": 0.0,
    "altitude_ft": 0,
    "observed_at": "ISO-8601"
  },
  "track_closest": {
    "latitude": 0.0,
    "longitude": 0.0,
    "altitude_ft": 0,
    "observed_at": "ISO-8601"
  },
  "track_end": {
    "latitude": 0.0,
    "longitude": 0.0,
    "altitude_ft": 0,
    "observed_at": "ISO-8601"
  }
}
```

Die Werte `0.0` sind ausschließlich Schema-Platzhalter in der Dokumentation.
Produktive Standort- oder Flugkoordinaten bleiben in gitignored Runtime-Daten.

**Warum drei Punkte statt nur Start und Ende?**

- Start/Ende zeigen die Durchflugrichtung.
- Der nächstgelegene Punkt zeigt die fachlich relevante Annäherung.
- Drei Punkte erhöhen den Speicherbedarf nur geringfügig.
- Eine gebogene Polyline ist näher an der Beobachtung als eine einzelne
  Start-Ende-Gerade, ohne schon einen vollständigen Track zu speichern.

#### 6.4 Darstellung

Empfohlen wird zunächst eine statische oder bei Tageswechsel neu erzeugte
Tagesansicht:

- Beobachtungspunkt als neutrales Zentrum;
- Core-Radius und äußerer Niedrigflugbereich als klar beschriftete Kreise;
- pro Flug eine Polyline `start → closest → end`;
- Pfeil oder Start-/Endmarker für Flugrichtung;
- Linienfarbe nach **fachlich konfiguriertem Höhenband**, nicht nach
  hardcodierten neuen Grenzwerten;
- Linienstil gestrichelt für unvollständige Legacy-Geometrie;
- stärkerer Rand oder separates Symbol für `manual_feedback`;
- optional Filter für Korridor, äußeren Niedrigflugbereich, gemeldet,
  Feedback und Flugzeugklasse;
- Legende mit Höhe in ft, Datenabdeckung und Anzahl dargestellter/ausgelassener
  Flüge.

Für den MVP erhält ein Flug eine Farbe anhand von
`closest_altitude_ft`. Höhenwechsel entlang der Linie werden erst mit
IA-015 unterstützt.

#### 6.5 Technische Bereitstellung – Entscheidungsgate

Die native HA-Map-Card ist für aktuelle Entity-Positionen geeignet, nicht für
Hunderte historische Polylines. Außerdem darf ein großes GeoJSON nicht als
HA-State-Attribut in den Recorder geschrieben werden.

Vor Implementierung ist eine der folgenden Varianten durch einen Prototyp zu
bewerten:

1. **Geschützter Tages-Endpunkt + Karten-Card (bevorzugt):** AppDaemon erzeugt
   ein kompaktes GeoJSON/Map-Modell für genau einen Tag; Abruf nur
   authentifiziert innerhalb von HA.
2. **Geschützte Kamera-/Bildprojektion:** serverseitig erzeugtes SVG/PNG,
   innerhalb HA authentifiziert angezeigt; einfacher und recorder-schonend,
   aber weniger interaktiv.
3. **Relative Korridorprojektion ohne Basemap:** Ost-/Nord-km um den
   Beobachtungspunkt; datenschutzfreundlich und einfach, aber keine echte
   geografische Karte.

**Nicht empfohlen:**

- hunderte persistente `device_tracker`;
- vollständiges GeoJSON in Sensorattributen;
- rohe Koordinatendateien unter frei erreichbarem `/local`;
- Browserzugriff direkt auf das komplette Langzeitarchiv;
- externe Karten-/Tracking-Cloud als neue Datenquelle.

#### 6.6 Datenschutz und Datenbegrenzung

- [ ] Nur den angeforderten lokalen Tag ausgeben.
- [ ] Keine Standortkoordinaten oder Live-Flugdaten in trackbare Dateien
  schreiben.
- [ ] Tagesartefakte lokal/gitignored und mit kurzer Retention speichern oder
  reproduzierbar on demand erzeugen.
- [ ] Externer Zugriff muss HA-Authentifizierung respektieren.
- [ ] Metadaten minimieren: keine Mailadressen, Bodies, Auditdetails oder
  Secrets in Kartenpayloads.
- [ ] Optional Callsign im UI abschaltbar machen; stabile interne Flight-ID
  genügt für Zuordnung.

#### 6.7 Performance

- [ ] Tagesmodell nur bei neu abgeschlossenem Flug bzw. Tageswechsel
  invalidieren.
- [ ] Berechnung nicht im 15-Sekunden-Fast-Path durchführen.
- [ ] Maximale Anzahl sichtbarer Spuren und serverseitige Filter festlegen.
- [ ] Bei sehr vielen Flügen vereinfachte Geometrie oder Korridorfilter nutzen.
- [ ] Payload-Größe, Renderzeit und Speicherbedarf mit dem bisher stärksten Tag
  testen.

#### 6.8 Tests

- [ ] Pure Funktion `build_daily_corridor_map(date, completed, config)` ohne
  HA-/Filesystem-Seiteneffekt.
- [ ] Tagesgrenze Europe/Berlin inklusive Sommer-/Winterzeit.
- [ ] Start/Closest/Ende, fehlende Punkte, identische Punkte und ungültige GPS-
  Werte.
- [ ] Höhenband-Grenzwerte und unbekannte Höhe.
- [ ] Legacy-Datensatz wird sichtbar als unvollständig markiert.
- [ ] Nur ein Tag; kein Datenleck aus Vortag/Folgetag.
- [ ] Beobachtungsradius und relative/geografische Projektion.
- [ ] Replay gegen vorhandenes Archiv im read-only Modus.
- [ ] Snapshot-/Schema-Migration für neue Trackfelder.
- [ ] Dashboard-Smoke ohne neue Recorder-Flut.

#### 6.9 Abnahme

- Auswahl eines Tages zeigt ausschließlich dessen Flüge.
- Jeder neue vollständige Flug besitzt Start, Closest und Ende oder einen
  stabilen Vollständigkeitscode.
- Farben stimmen mit den dokumentierten Höhenbändern überein.
- Legacy-Daten werden nicht als exakte Route ausgegeben.
- Keine Rohkoordinaten liegen im Repo oder ungeschützt unter `/local`.
- Kartenberechnung beeinflusst den 15-Sekunden-Poll nicht messbar.

#### 6.10 Rollout

1. Datenmodell hinter Feature Flag, noch ohne Dashboard.
2. Mindestens sieben Tage Geometriequalität und Archivwachstum beobachten.
3. Read-only CLI-/Testvisualisierung erzeugen.
4. Geschützte Darstellungsvariante auswählen und im Testdashboard erproben.
5. Erst danach produktive Dashboard-Karte aktivieren.

---

### IA-015 – Optional vollständige, höhenfarbige Track-Samples speichern

**Priorität:** P3  
**Umsetzung:** M–L  
**Gefahr:** niedrig  
**Abhängigkeit:** IA-014-MVP muss zeigen, dass drei Punkte nicht ausreichen

#### Konzept

Falls Start–Closest–Ende zu grob ist, darf pro Flug eine begrenzte Punktliste
gespeichert werden. Ein Punkt wird nur ergänzt, wenn mindestens eines gilt:

- Mindestzeit seit letztem Punkt überschritten;
- Mindestdistanz zur letzten Position überschritten;
- Höhenänderung überschreitet einen Schwellwert;
- Closest-Approach wurde neu gesetzt.

Die Liste erhält ein hartes Maximum und wird bei Bedarf geometrisch
vereinfacht. Erst damit können einzelne Liniensegmente nach lokaler Höhe
unterschiedlich eingefärbt werden.

#### TODO

- [ ] Fachlichen Mehrwert gegenüber drei Punkten anhand realer Tagesbilder
  belegen.
- [ ] Sampling-, Maximal- und Vereinfachungsregeln konfigurieren.
- [ ] Archivwachstum für 1 Tag, 30 Tage und 1 Jahr prognostizieren.
- [ ] Tests gegen Punktflut, stationäre/fehlerhafte Koordinaten und
  Poll-Lücken ergänzen.
- [ ] Separate Schema-Version und Abwärtskompatibilität definieren.

## 7. Empfohlene Umsetzungsreihenfolge

### Phase A – geringe Änderung, hohe Risikoreduktion

1. IA-001 aktiven `apps.yaml`-Pfad korrigieren.
2. IA-005 Mail-Problemstatus reparieren.
3. IA-009 YAML-Validierung ergänzen.
4. IA-011 Fake-Hass-Grundgerüst und CI-Minimum einrichten.
5. IA-002 erst danach den vollständigen reproduzierbaren Stand committen und
   pushen.

### Phase B – Sicherheits- und Datenverträge

1. IA-006 Config-Schema.
2. IA-008 SMTP-/Notify-End-to-End-Nachweis.
3. IA-003 Restart-Snapshot.
4. IA-007 faire Enrichment-Queue.

### Phase C – Skalierung und Datenpfade

1. IA-004 Poll-/Statistikentkopplung.
2. IA-010 kontrollierte Archivmigration.
3. IA-012 SQLite nur nach Restore-Abnahme.

### Phase D – Produktdarstellung

1. IA-014 Track-Start/Closest/Ende zunächst nur erfassen.
2. Sieben Tage Datenqualität prüfen.
3. Tageskarte read-only prototypisieren.
4. Geschützte Dashboard-Darstellung aktivieren.
5. IA-015 nur bei belegtem Bedarf beginnen.

### Phase E – langfristige Wartbarkeit

IA-013 ausschließlich inkrementell zusammen mit fachlich ohnehin nötigen
Änderungen umsetzen. Kein Big-Bang-Refactor.

## 8. Definition of Done für jedes TODO

- [ ] Ursache und gewünschter Vertrag sind dokumentiert.
- [ ] Relevante Unit-, Integrations-, Negativ- und Restart-Tests sind grün.
- [ ] `git diff --check`, PII-Guard und Installer-Checks sind grün.
- [ ] Release-Zeile und `DEPLOYED_VERSION` stimmen überein.
- [ ] Betroffene Anforderungen, Technik- und Betriebsdokumentation sind
  aktualisiert.
- [ ] Vor Produktivänderung existiert ein geprüftes Backup.
- [ ] Deployment erfolgt local-first nach `installation-appdaemon.md`.
- [ ] Live-Version, Poll, Archive, Mail-Gates und betroffene UI werden geprüft.
- [ ] Rollback ist entweder praktisch getestet oder nachweisbar unverändert
  möglich.
