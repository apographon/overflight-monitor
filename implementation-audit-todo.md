# Overflight Monitor – Implementierungs-Backlog und Review-Evidenz

**Stand:** 15.08.2026 (`260815.07`, nur lokal dokumentiert)
**Basis:** vollständiges Implementierungs-Audit vom 15.08.2026, 212 grüne Tests,
Branch-Coverage 73 %, read-only Replay von 10.649 Archivdatensätzen und
read-only Prüfung des produktiven Home-Assistant-/AppDaemon-Zustands
**Zweck:** eine kanonische Datei für den priorisierten Arbeitsbacklog und die
historische Review-Evidenz (Korrektheit, Resilienz, Architektur,
Fehlerbehandlung, Testbarkeit, Tages-Korridorkarte)

**Aufbau:**
1. Abschnitte 1–8: aktueller priorisierter Backlog (IA-TODOs) – hier arbeiten.
2. Anhang: historische Review-Evidenz (früher `code_review_findings.md`).

Eine Checkbox im Backlog darf erst geschlossen werden, wenn Code, Tests,
Dokumentation, Release und – falls betroffen – Live-Smoke gemeinsam
abgeschlossen sind. Neue umsetzungsrelevante Todos gehören ausschließlich in
den aktuellen Backlog-Teil, nicht in den Anhang.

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
| IA-008 | P1 | M | hoch | SMTP-/Notify-Vertrag; `target`-Bug in `260816.01` behoben, E2E-Nachweis offen | vor Re-Enable Extern |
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

**Kritischer Live-Befund 16.08.2026:** Der Extern-Aufruf übergab Empfänger als
`data={"target": [...]}`. AppDaemon reicht Kwargs 1:1 an HA durch; HA ignorierte
das verschachtelte `target` und versandte an den SMTP-Defaultempfänger
(Absender-Postfach). Behörden wurden nicht erreicht. Behoben in `260816.01`
durch top-level `target=...`. Rest von IA-008 (Staging-E2E, delivered vs
submitted) bleibt offen; Extern bleibt bis kontrollierter Testmail aus.

#### TODO

- [x] Produktivfehler: `target` muss top-level an `notify.*` übergeben werden
  (`260816.01`).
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

---

# Anhang: Historische Review-Evidenz

Dieser Anhang ist die frühere Datei `code_review_findings.md` (ohne den
redundant gewordenen „Konsolidierter aktueller Backlog“-Abschnitt). Er bleibt
als Nachweis und Entscheidungsgrundlage erhalten. **Offene Arbeit** steht nur
noch in den Abschnitten 1–8 oben.

Historischer Kontext (Stand der alten Datei-Kopfzeile): Workspace =
Clone/Worktree von `apographon/overflight-monitor`, Branch `main`;
Dashboard-Feedback über `sensor.overflight_monitor_last_feedback`. Review-Typ:
vollständiges erneutes statisches Review inklusive gezieltem Defect-Review von
`email.altitude_policy`. Das Mail-Zielbild steht in
[email-betrieb-zielbild.md](./email-betrieb-zielbild.md).

## Audit 260804.06–07 — Findings & Tests

**Historische Suite:** 126 Unit-Tests grün
(`unittest discover -s tests`, Stand `260804.07`); damals aktueller Stand
`260810.02`: **191** Tests grün. Der aktuelle Stand `260815.06` mit 212 Tests
steht am Dokumentanfang.

### Geschlossen / superseded in diesem Audit

| Thema | Grund |
| --- | --- |
| Root-`apps/`-Mirror sync | Entfernt (`260804.05`); nur `appdaemon/` |
| Paket B0/B1 Feedback-Erhebung | Feature + `test_manual_feedback.py` live; Checklisten historisch |
| Dashboard read-only Dry-Run-Auftrag | Intern/Extern-Helper und Guard existieren; Erhebungsliste nicht mehr Backlog |
| Deliver-Fail lässt Tier zurück | Code räumt Pick/Tier/Disposition; Test `test_process_emails_deliver_false_leaves_pending_and_clears_pick` |
| `slots_disabled` umgeht never | Behoben: Disposition vor leeren Slots; Tests `test_empty_slots_still_enforces_rule_never` |
| Release-ID-Slugs im Installer | Validierung `YYMMDD.NN` + Negativtests |
| Mail-Backlog / Report-Labels | `260804.01`–`.02`; Tests in `test_email_policy` / `test_recent_alerts` |
| Quote-Uhr / Heuristik / Status-Doku | Dokumentiert `260804.07` (`email-texte`, `technikkonzept`, Status/Anforderungen) |
| Paket C Präsenz | Implementiert + getestet; geschlossen `260804.07` |
| Legacy Always≥Sample / Float / probability | Clamp + Tests `260804.07`; Defaults bereits `1.0` |
| slot_quota-Backfill | Bewusst kein Backfill; kommuniziert `260804.07` |
| Mailbetrieb Audit/Outbox/Retry | Zielbild umgesetzt `260810.01`; Tests `test_email_betrieb` |
| ADS-B-Miss-Toleranz | `exit_miss_polls` / `last_seen_at` `260810.02`; Bootstrap-Legacy-Init `260810.03`; Tests `AdsbMissToleranceTests` |

### Weiterhin offen (Produkt)

- **P0** SQLite-Host: Snapshot-Pfad, Synology-Backup, Restore-Abnahme vor Aktivierung
- **P1** Neustart-Persistenz `active` / `candidates` / `pending_verification`
- **P1** Enrichment-Queue fair + Retry
- **P1** Archiv-Default aus `.storage` migrieren (kontrolliert)
- **P1** Dashboard-YAML strukturell im Installer validieren
- **P1** Externer SMTP/Notify-Vertrag live verifizieren
- **P1** Poll-Arbeit von Archiv-Fingerprint/Trend entkoppeln (Skalierung)
- **P2** Wrapper-`initialize`/`poll`-Integrationstests (Teil: Miss-Toleranz
  bereits unit-getestet; vollständiger Wrapper-Fake weiter offen)
- **P2** CI verpflichtend; Config-Schema beim Start; Provider-Backoff zentral
- **P2** Source vs. Secrets/Runtime weiter trennen
- **P2** Sticky `email_pick` / doppelter Deliver-Pfad (Refactor)
- Deploy-Runtime-Gates / Live-Smoke nach jedem Release (operativ)
  - Konkrete Deployment-Vorbereitung: [`deployment-vorbereitung-handover.md`](deployment-vorbereitung-handover.md)
- Folgepaket: Bewertung von ADS-B `seen` / `seen_pos`
### Neue / ergänzte Tests (260804.06–07)

- `test_process_emails_deliver_false_leaves_pending_and_clears_pick`
- `test_process_emails_deliver_true_marks_via_callback`
- `test_release_id_rejects_legacy_slug` / `_malformed` / `_accepts_yymmdd_nn`
- `test_empty_slots_still_enforces_rule_never`
- `test_empty_slots_always_may_send_without_template`
- `test_float_altitude_is_classified` / `test_probability_defaults_to_one` /
  `test_misconfig_always_above_sample_max_is_clamped` (`260804.07`)

---

## Scope und Ergebnis

Geprüft wurden:

- der laut `README.md` **einzige** Quellpfad `appdaemon/`
  (historisch gab es einen Root-`apps/`-Mirror — entfernt `260804.05`)
- Config-Beispiele und lokale AppDaemon-Konfiguration
- alle Root-Dokumente
- Laufzeitdaten und vorhandene Diagnosekopien
- der aktuelle GitHub-Stand über einen temporären, danach entfernten Clone

Seit dem initialen Review wurden lokal abgesicherte Codeänderungen am Installer,
E-Mail-Guard, ADS-B-Fehlerpfad, Radius und an der Archiv-Schreibtechnik
umgesetzt. Der Workspace ist an `apographon/overflight-monitor` (`main`)
angebunden; Root-`apps/`-Mirror entfällt seit `260804.05` (einzige Quelle:
`appdaemon/`).

## Aktuelle Release-Entscheidung

**SQLite-Aktivierung gesperrt; Code-Deployment nur über die dokumentierten
Gates und zunächst mit `long_term_storage.enabled=false`.**

Die feste 90-Tage-Löschung ist aus allen Laufzeitpfaden entfernt und durch
Regressionstests abgedeckt. Eine standardmäßig deaktivierte SQLite-
Parallellösung, atomare Erstmigration und konsistente Snapshots sind
implementiert. Nicht lokal beweisbar sind noch die Aufnahme des realen
Snapshot-Pfads in das Home-Assistant-Backup zur Synology und ein Restore aus
diesem Backup. Bis zu diesem Nachweis bleibt JSON die verbindliche Quelle und
SQLite darf im Produktivsystem nicht aktiviert werden.

## Prioritäten

- **P0:** mögliche externe Kommunikation, Datenverlust oder nicht
  rückholbare Beschädigung
- **P1:** Installation, Betrieb oder Datenintegrität konkret gefährdet
- **P2:** relevantes Zuverlässigkeits- oder Wartungsrisiko

## Neue und neu bewertete Findings des Re-Reviews

### P0 – Das Langzeitarchiv löscht Daten nach 90 Tagen

- [x] **Automatische Löschung historischer Flüge entfernen und eine
  langzeitfähige Aufbewahrungsstrategie umsetzen.**
  - **Ursprüngliche Evidenz:** Wrapper, Bootstrap, Persistenz und Runner
    beschnitten das Archiv unabhängig voneinander fest auf 90 Tage.
  - **Auswirkung:** Ein Start oder ein regulärer Poll kann ältere
    Langzeitdaten still und dauerhaft aus dem primären JSON-Archiv entfernen.
    Der HA-Recorder ist kein nachgewiesenes Vollbackup und besitzt eigene
    Aufbewahrungsregeln. README und Anforderungen versprechen dagegen
    Langzeit- beziehungsweise dauerhafte Speicherung.
  - **Selbstkritik:** Die atomare Persistenz wurde abgesichert, ohne zuvor zu
    prüfen, *welche* Daten vor dem atomaren Write aus der Liste entfernt
    werden. Dadurch wäre eine technisch saubere, aber fachlich falsche Löschung
    zuverlässig persistiert worden.
  - **Umsetzung:** Keine implizite Retention auf dem Primärarchiv. Falls ein
    begrenztes Arbeitsfenster für Dashboard-Auswertungen nötig ist, dieses als
    separate Abfrage oder abgeleiteten Cache modellieren. Eine optionale
    Löschung muss standardmäßig deaktiviert, ausdrücklich konfiguriert,
    sichtbar protokolliert und vorab gesichert sein.
  - **Tests:** Archiv mit Datensätzen von 91 Tagen, 1 Jahr und mehreren Jahren
    laden, pollen, anreichern und speichern. Alle IDs müssen erhalten bleiben.
    Legacy-Migration darf keine historischen Einträge verwerfen.
  - **Abnahme:** Vorher-/Nachher-Anzahl und ID-Menge sind identisch, sofern kein
    neuer Flug hinzukommt. Kein Defaultpfad ruft `prune_completed()` auf.
  - **Umgesetzt am 28.07.2026:** `ARCHIVE_KEEP_DAYS`, alle Aufrufe und
    `prune_completed()` wurden entfernt. Legacy-Daten werden vollständig
    kopiert und nicht mehr umbenannt. Tests erhalten Flüge von 2020, älter als
    90 Tage und älter als ein Jahr beim Laden und Speichern.
  - **Beschlossene Zielrichtung:** Eigenes SQLite-Facharchiv ohne
    Default-Retention, aktueller HA-Recorder bleibt kurzlebig. Das verbindliche
    Zielmodell, Migration und Backup stehen in `technikkonzept.md`.
  - **Read-only Bestandsprüfung:** Die lokale Legacy-Datei enthält 6.090
    abgeschlossene Datensätze mit 6.090 eindeutigen IDs. Der vorhandene
    Zeitbereich umfasst 13 Kalendertage und ist daher noch nicht von der
    90-Tage-Löschung betroffen. Wetter- und Feedbackfelder fehlen. Routenfelder
    sind nur teilweise befüllt. Diese Prüfung hat keine Datei verändert.

### P0 – Langzeitmigration und Backup müssen vor Aktivierung beweisbar sein

- [ ] **SQLite-Migration, Snapshot und Synology-Restore vollständig
  implementieren und testen.**
  - **Source of Truth:** Bis zur erfolgreichen Abnahme bleibt die bestehende
    JSON-Datei die verbindliche Quelle. Keine automatische Umbenennung,
    Löschung oder Kürzung.
  - **Migration:** Temporäre Datenbank, eine Transaktion, idempotenter Import
    über `flight_id`, verlustfreier Legacy-Payload, vollständiger Vergleich von
    Anzahl und ID-Menge sowie `PRAGMA integrity_check`.
  - **Snapshot:** SQLite-Backup-API verwenden, temporären Snapshot prüfen und
    atomar aktivieren. Keine unkoordinierte Kopie einer laufenden
    Datenbankdatei.
  - **Home-Assistant-Backup:** Deploy-Agent weist den realen Hostpfad nach und
    bestätigt, dass der konsistente Snapshot im zur Synology übertragenen
    Backup enthalten ist.
  - **Restore-Test:** Backup in ein temporäres Ziel wiederherstellen,
    Integritätsprüfung ausführen und Anzahl sowie bekannte synthetische
    Test-IDs vergleichen.
  - **Rollback:** Umschalten auf JSON muss ohne Rückmigration und ohne Verlust
    neu hinzugekommener Datensätze möglich sein; dafür ist ein kontrollierter
    Parallel-/Cutover-Plan erforderlich.
  - **Abnahme:** Kein Cutover, solange Migration, Snapshot oder Restore nicht
    vollständig grün und im Deployment-Evidenzordner dokumentiert sind.
  - **Lokal umgesetzt:** `long_term_storage.py` enthält Schema-Versionierung,
    atomare Erstanlage, transaktionalen und idempotenten Import, vollständigen
    Legacy-JSON-Payload, ID-Mengenprüfung in SQLite-kompatiblen Batches,
    `PRAGMA integrity_check` und Snapshots über die SQLite-Backup-API.
    Unbekannte zukünftige Schema-Versionen werden nicht überschrieben.
  - **Lokaler Echtdaten-Probelauf:** 6.090 von 6.090 Datensätzen und IDs wurden
    in einer temporären Datenbank und deren Snapshot bestätigt;
    `integrity_check=ok`, Quelle vor/nach dem Lauf bytegleich. Temporäre
    Artefakte wurden entfernt.
  - **Noch offen und blockierend für Aktivierung:** realen Pfad auf dem
    Home-Assistant-Host nachweisen, Synology-Backup erstellen, Snapshot daraus
    in ein temporäres Ziel restoren und Anzahl, bekannte IDs sowie Integrität
    dokumentieren.

### P1 – Nur abgeschlossene Flüge werden dauerhaft gespeichert

- [ ] **Persistenzumfang für Neustarts vollständig und explizit definieren.**
  - **Evidenz:** `save_ha_storage()` speichert nur
    `data.completed` (Engine Zeile 515-520). Beim Start hydriert
    `load_completed()` ausschließlich diese Liste. `active`, `candidates`,
    `pending_verification`, `previous_icaos` und Queue-Zustände gehen bei einem
    AppDaemon-Neustart verloren.
  - **Auswirkung:** Ein laufender Überflug beginnt nach Neustart verkürzt neu.
    Nicht abgeschlossene Verifikationen oder Anreicherungsarbeit können
    verschwinden. Das beeinträchtigt Vollständigkeit und Nachvollziehbarkeit der
    Langzeitdaten.
  - **Umsetzung:** Zuerst fachlich festlegen, welche transienten Zustände
    wiederaufnehmbar sein müssen. Danach versioniertes Snapshot-/Journalformat
    oder getrennte operative Persistenz einführen. Das unveränderliche
    Langzeitarchiv nicht mit flüchtigen Map-/UI-Zuständen vermischen.
  - **Abnahme:** Tests für Neustart während aktivem Flug, mit Candidate und mit
    `pending_verification`. Kein bestätigter oder noch prüfbarer Vorgang geht
    verloren oder wird doppelt archiviert.

### P1 – Der lokale Mirror ist beim Mail-Button wieder hinter dem kanonischen Pfad zurückgefallen

- [x] **`appdaemon/` und `apps/` wieder bytegleich halten; der Mirror enthält noch den alten Sticky-Pick-Pfad.**
  - **Erledigt 29.07.2026:** Mirror erneut aus dem kanonischen `appdaemon/`-Pfad
    synchronisiert (`force_refresh`, `_consume_email_pick`,
    `_handle_manual_feedback_press`). Live-Addon und Doc-Spiegel tragen denselben
    Wrapper-/Engine-Hash.

### P2 – Das Dashboard blendet den bereits implementierten Feedback-Status aus

- [x] **Die Dashboard-Karte für Störung/Feedback wieder an den echten Statussensor anbinden.**
  - **Erledigt 29.07.2026:** `dashboard/overflight-monitor.yaml` zeigt den Button
    `input_button.overflight_monitor_hat_gestort` aktiv mit
    `input_button.press` und Bestätigung; der alte Sperrhinweis wurde
    entfernt.
  - **Erledigt 04.08.2026 (`260804.09`):** Markdown-Karte zeigt
    `sensor.overflight_monitor_last_feedback` (Status, Rufzeichen, Zeit,
    Quelle, Anzahl) direkt unter dem Melde-Button.
  - **Tests:** `tests/test_dashboard_feedback.py`,
    `tests/test_repo_hygiene.py`.

- [x] **Stale Aussagen in `code_review_findings.md` auf den aktuellen Stand bringen.**
  - **Erledigt 04.08.2026 (`260804.09`):** Header/Scope auf Git-Repo
    `apographon/overflight-monitor` aktualisiert; veraltete Behauptungen zu
    fehlendem `.git`, fehlendem `last_feedback` und Root-`apps/`-Mirror als
    aktuelle Arbeitsbasis korrigiert bzw. historisch markiert.
  - **Tests:** `tests/test_repo_hygiene.py`
    (`test_findings_header_matches_current_git_workspace`).

### P3 – `.cursor/` ist im Repo noch getrackt, obwohl es lokal bleiben soll

- [x] **Cursor-Regeln aus dem Git-Tree entfernen.**
  - **Erledigt 04.08.2026 (`260804.09`):** `.cursor/` in `.gitignore`; Dateien
    aus dem Index entfernt (bleiben lokal auf der Maschine).
  - **Tests:** `tests/test_repo_hygiene.py`
    (`test_gitignore_excludes_cursor_dir`, `test_cursor_rules_are_not_tracked`).

### P1 – Installer-Aktivierung schlägt auf dem aktuellen HA-Volume beim Tempfile-Schritt fehl

- [x] **Tempfile-Strategie im Aktivierungspfad so ändern, dass sie auf dem
  aktuellen Zielvolume zuverlässig schreiben kann.**
  - **Evidenz:** Der Installer-Check und der Dry-Run laufen erfolgreich, die
    eigentliche Aktivierung bricht auf dem aktuellen Zielpfad aber bei
    `mktemp` im Dateiwechselpfad ab (`Permission denied` auf
    `.../.__init__.py.*`).
  - **Reproduktion:** `bash appdaemon/install.sh --dest /Volumes/config/appdaemon
    --release-id 2026-07-28-workspace-sync` endet mit Exit-Code 7 und
    anschließendem Rollback-Fehler; derselbe Lauf mit `--check` und `--dry-run`
    ist grün.
  - **Abzug:** Der Zielbaum ist grundsätzlich beschreibbar, enthält aber die
    produktiven Deploy-Dateien und den Release-Marker:
    ```text
    drwxr-xr-x@ ... /Volumes/config/appdaemon/apps/overflight_monitor
    -rw-r--r--@ ... DEPLOYED_VERSION
    -rw-------@ ... __init__.py
    -rw-r--r--@ ... overflight_monitor.py
    ```
  - **Auswirkung:** Ein lokales Deployment bleibt trotz grüner Vorprüfung in
    der Aktivierung stecken und kann den dokumentierten Rollback-Pfad nicht
    sauber abschließen.
  - **Vorgeschlagene Änderung:** Aktivierungs-Tempfiles ohne das gesperrte
    `.__...`-Muster anlegen oder die Dateiaktivierung auf ein anderes,
    nachweislich schreibbares Staging-Verfahren umstellen.
  - **Lokale Korrektur am 28.07.2026:** `install_atomic()` verwendet nun den
    festen Präfix `.overflight-tmp.<basename>.*`. Damit beginnt das Tempfile
    für `__init__.py` nicht mehr mit dem auf Apple-/SMB-Volumes reservierten
    `._`-Muster. Ein Regressionstest ersetzt `mktemp` durch einen Guard, der
    jedes `*/.__*`-Muster ablehnt; vollständige Installation und
    `DEPLOYED_VERSION` bleiben damit erfolgreich.
  - **Abnahme auf dem HA-Volume:** Der erneute Check, Dry-Run und vollständige
    Installationslauf für Release `2026-07-28-workspace-sync` sind erfolgreich.
    `installer_install.log` endet mit `Installation erfolgreich`, nennt die
    erwartete Release-ID und enthält keinen Rollback- oder `mktemp`-Fehler.
    Wrapper, `__init__.py`, Engine, SQLite-Modul und `DEPLOYED_VERSION` sind in
    der Zielauflistung vorhanden.
  - **Abnahme:** Ein kompletter Installationslauf auf dem aktuellen HA-Volume
    endet mit Exit-Code 0, schreibt `DEPLOYED_VERSION` und erzeugt keinen
    Rollback-Fehler.

### P1 – Polling und Archiv-Änderungserkennung skalieren nicht für Langzeitdaten

- [ ] **Langzeitarchiv von Poll-, Dashboard- und Änderungserkennungsarbeit
  entkoppeln.**
  - **Evidenz:** `_persist_archive()` serialisiert über
    `archive_fingerprint()` bei jedem Aufruf die komplette `completed`-Liste.
    Der Wrapper ruft dies am Ende jedes Polls auf. Zusätzlich berechnet
    `daily_trend()` bis zu 30 Tagesstatistiken; jede davon filtert erneut den
    gesamten Store. Korridorlisten werden vollständig aufgebaut und als
    Home-Assistant-Attribute publiziert.
  - **Messung:** ca. 11 ms für 6.090 und ca. 203 ms für 100.000 synthetische
    Einträge allein für einen Fingerprint auf dem Review-System. Die
    wiederholten Statistikscans kommen zusätzlich hinzu. Auf schwächerer
    HA-Hardware und bei mehrjährigem Wachstum steigt die Last weiter.
  - **Selbstkritik:** Der Hash verhindert unnötige Writes, aber nicht die
    unnötige Vollserialisierung. Für ein explizites Langzeitarchiv ist das nur
    eine Zwischenlösung.
  - **Umsetzung:** Explizites Dirty-Flag oder append-orientiertes Journal an
    allen mutierenden Stellen; indexierte Zeitabfragen oder voraggregierte
    Tageswerte; Dashboardattribute hart begrenzen. Periodische kompakte
    Snapshots getrennt vom unveränderlichen Archiv.
  - **Abnahme:** 100 unveränderte Polls verursachen weder Write noch
    Vollserialisierung des Archivs. Poll-Laufzeit bleibt mit mehrjährigem
    Testarchiv unter einem definierten Budget und HA-Attribute bleiben unter
    den Plattformgrenzen.

### P1 – Dashboard-Ziel kann den erlaubten Config-Root verlassen

- [x] **Dashboard-Quelle und -Ziel kanonisch auflösen und containment-sicher
  prüfen.**
  - **Evidenz:** `appdaemon/install.sh:141-156` prüft das Ziel nur mit einem
    Shell-Pattern. `..`, Symlink-Eltern und kanonische Pfade werden für das Ziel
    nicht aufgelöst.
  - **Reproduziert:** Der Dry-Run akzeptiert bei Config-Root
    `/tmp/overflight-review-root` das Ziel
    `/tmp/overflight-review-root/../outside.yaml` mit Exit-Code 0.
  - **Auswirkung:** Ein falsch gebauter Deployment-Aufruf kann eine YAML-Datei
    außerhalb des vorgesehenen Home-Assistant-Config-Roots ersetzen.
  - **Umsetzung:** Quelle, Zielparent und Config-Root kanonisch auflösen;
    Ziel muss ein echter Nachfahre des Config-Roots sein. `..` und
    Symlink-Escape in Positiv-/Negativtests abdecken.
  - **Abnahme:** Direkte, `..`- und Symlink-basierte Escapes werden vor
    Staging/Backup mit Exit-Code 2 abgewiesen.
  - **Umgesetzt am 28.07.2026:** Config-Root und Ziel werden mit
    `Path.resolve()` kanonisiert und mit `relative_to()` geprüft. Automatisierte
    Negativtests decken `..` und einen Symlink-Elternpfad ab.

### P1 – Der Installer validiert kein YAML

- [ ] **Dashboard-Artefakt syntaktisch und strukturell als YAML validieren.**
  - **Evidenz:** `appdaemon/install.sh:181-185` prüft nur nicht-leeres UTF-8
    ohne NUL-Byte. Dateiendung und YAML-Struktur der Quelle werden nicht
    geprüft.
  - **Reproduziert:** `README.md` wird im Dry-Run als Dashboard-Quelle
    akzeptiert und zur Installation als `outside.yaml` vorgesehen.
  - **Auswirkung:** Der Installer kann ein beliebiges Textfile erfolgreich als
    Dashboard deployen. Der Datei-Rollback hilft erst, wenn der Fehler erkannt
    und manuell ausgelöst wird.
  - **Umsetzung:** Verfügbaren YAML-Parser verwenden, erwartete Rootstruktur
    prüfen und Quelle auf `.yaml`/`.yml` begrenzen. Parser-Abhängigkeit im
    Build-Artefakt oder als klares Deployment-Gate definieren.
  - **Abnahme:** Ungültiges YAML, Markdown, leere Dokumente und falsche
    Roottypen werden vor dem ersten Ziel-Write abgewiesen.

### P1 – Einzelne leere ADS-B-Antwort beendet alle nicht gesehenen Flüge

- [x] **Flugabschluss über `last_seen`/Miss-Toleranz statt über einen einzelnen
  Snapshot entscheiden.** (`260810.02`, Bootstrap `260810.03`)
  - **Umsetzung:** `last_seen_at` / `missed_polls`; Abschluss erst nach
    `detection.exit_miss_polls` (Default 3) erfolgreichen Misses;
    `overflight_end = last_seen_at`; Providerfehler erhöhen keine Zähler.
    Initial-Poll aktualisiert Legacy-Active/Candidate per `update_closest`,
    ohne Neueinträge oder Miss-Zählung. `seen`/`seen_pos` bleibt Folgepaket.
  - **Abnahme:** Tests `AdsbMissToleranceTests` in `tests/test_adsb_fetch.py`
    (Szenarien 1–10 + Bootstrap A–E).

### P1 – Push-Benachrichtigung ist konfiguriert, aber nicht implementiert

- [x] **Push-Funktion entweder implementieren oder aus Anforderungen und
  Beispielen entfernen.**
  - **Entscheidung 29.07.2026:** Push gestrichen — Beschwerden laufen über
    E-Mail. `notify_service` aus Beispiel-Config entfernt; Alert-Callback
    sendet keinen Push. F-06 in `anforderungen.md` entsprechend markiert.

### P1 – „Zu laut“-Feedback ist im Repo-Code nicht langzeitpersistiert

- [x] **Feedback unabhängig vom Mailversand einem Flug zuordnen und dauerhaft
  speichern.**
  - **Umgesetzt 29.07.2026:** `record_manual_feedback()` setzt
    `manual_feedback_status/type/at/source/count` am Flug; Button speichert
    Feedback vor dem optionalen Mailversuch und schreibt das HA-Archiv.
    Sensor `sensor.overflight_monitor_last_feedback`. Blockierte Mail rollt
    Feedback nicht zurück. Wiederholtes Drücken überschreibt Zeit/Quelle und
    erhöht den Zähler (dokumentiert in `technikkonzept.md`).
  - **Tests:** `tests/test_manual_feedback.py`.

### P1 – Mail-Trigger kann falschen oder mehrfachen Vorgang adressieren

- [x] **Manuellen Versand eindeutig auswählen und idempotent machen.**
  - **Erledigt 29.07.2026 (Zeitfenster):** Button triggert Feedback+Mail nur noch
    für Flüge innerhalb von **15 Minuten** (`overflight_within_manual_window`,
    Referenz `closest_at`/Ende/Start). Fallback `completed[-1]` entfernt.
  - **Erledigt 29.07.2026 (Doppelklick):** Cooldown **30 s** pro Flug —
    In-Memory-Reserve vor Side-Effects plus `manual_trigger_in_cooldown` über
    `manual_feedback_at`. Innerhalb des Fensters kein zweites Feedback/keine
    zweite Mail.
  - **Tests:** `tests/test_manual_feedback.py` (Fenster + Cooldown).

### P1 – Externe Empfängersicherheit hängt vom konkreten Notify-Service ab

- [ ] **Vor externer Freigabe SMTP-/Notify-Vertrag technisch festlegen und
  verifizieren.**
  - **Evidenz:** Der Wrapper baut die Empfängerliste dynamisch und ruft
    `notify/send_message` bzw. `notify.overflight_monitor_external` an. Er
    übergibt `target`, aber der Code belegt nicht, dass der tatsächliche
    HA-Notify-Service diese Ziel- und BCC-Semantik genauso interpretiert.
    Die Tests mocken nur den Aufruf; sie belegen keinen realen
    Mailserver-/Notify-Vertrag.
  - **Problem:** Ohne verifizierten Vertrag ist nicht sicher, ob externe
    Empfänger exakt so ankommen wie gebaut, und ob BCC als echte, nicht
    sichtbare Kopie behandelt wird.
  - **Cursor-Auftrag:** Entscheide explizit zwischen einem verifizierten
    HA-SMTP-Notify-Vertrag mit dokumentierter Ziel-/Header-Semantik oder einer
    Entkopplung von BCC aus dem Datenmodell, falls HA-Notify kein echtes BCC
    garantiert.
  - **Abnahme:** Staging-Test mit echtem Serviceaufruf und empfangenen Headern
    belegt, dass Dry-Run nur intern zustellt und externe Empfänger weder
    verloren gehen noch gegenseitig sichtbar werden.

### P2 – Versendete Mails landen nicht im Sent-Ordner

- [ ] **Nach erfolgreichem Versand einen expliziten Mailbox-Append für Sent Items ergänzen.**
  - **Evidenz:** Der produktive Versandpfad in
    [overflight_monitor.py](appdaemon/apps/overflight_monitor/overflight_monitor.py)
    endet nach `notify/send_message` bzw. `notify.overflight_monitor_external`.
    Danach werden nur `emails.log` und eine interne Protokollkopie geschrieben.
    Im aktuellen Code gibt es keinen IMAP-Client, keinen Mailbox-Append und
    keinen zweiten Schreibschritt in einen Gesendet-Ordner.
  - **Problem:** Zugestellt ist nicht gleich serverseitig archiviert. Wenn der
    Mailserver den Gesendet-Ordner nicht selbst pflegt, bleibt er leer, obwohl
    die Mail angekommen ist.
  - **Cursor-Auftrag:** Ergänze nach erfolgreicher Zustellannahme einen
    expliziten Mailbox-Schritt für `Sent Items` oder `Gesendet`, z. B. per IMAP
    `APPEND` auf den konfigurierten Ordner oder über eine bewusst unterstützte
    Mailbox-/SMTP-Erweiterung.
  - **Abnahme:** Eine Testmail erscheint beim Empfänger und zusätzlich
    serverseitig im Gesendet-Ordner; die interne Protokollkopie ersetzt diesen
    Schritt nicht.

### P2 – Referenzflughafen-Heuristik ist trotz generischer Config ortsspezifisch

- [x] **Heuristik konfigurierbar machen oder klar als lokale Kalibrierung
  kennzeichnen.**
  - **Status `260804.07`:** Als lokale Kalibrierung dokumentiert
    (`technikkonzept.md`, `projektstatus.md`, `appdaemon/readme.md`).
    `calibration.*` und MUC-Heuristik gelten standortbezogen; vollständige
    Parametrisierung der Heuristik-Sektoren bleibt optionaler Follow-up.

### P2 – Grüne Teilpfad-Tests erzeugen zu viel Sicherheit

- [ ] **Integrationstests an den realen Wrapper-Callbacks ergänzen.**
  - **Evidenz:** Unit-Suite deckt Mailpolicy, ADS-B-Fetch inkl. Miss-Toleranz
    (`AdsbMissToleranceTests`, `260810.02`), JSON-/SQLite-Writer und Installer
    ab. Nicht geprüft bleiben vollständiges `initialize()`/`poll`,
    Neustartzustände, echte Callback-Transitions und der Live-HA-Notify-Vertrag.
  - **Selbstkritik:** Eine frühere konkrete Testanzahl wurde in der Übergabe zu
    pauschal als belastbarer Release-Nachweis dargestellt. Auch die erweiterte
    Suite belegt nur die ausdrücklich abgedeckten Teilpfade.
  - **Umsetzung:** AppDaemon-Fake mit Event-, State-, Service- und Scheduler-
    Verhalten; sequenzielle Polls und Restart-Szenarien; jede neue P0/P1-Lücke
    zuerst als fehlschlagender Regressionstest.
  - **Abnahme:** Testmatrix weist pro P0/P1 explizit Testname und abgedecktes
    Abnahmekriterium aus.

### P2 – Dokumentierter Funktionsstatus ist teilweise zu optimistisch

- [ ] **Anforderungen und Projektstatus nach Code- und Live-Evidenz
  unterscheiden.**
  - **Evidenz:** Anforderungen markieren dauerhafte Speicherung, Push,
    Präsenz/Kill-Switch, Dashboard und Feedback pauschal als umgesetzt. Im Code
    sind 90-Tage-Löschung, kein Push-Aufruf, ungenutzte Präsenzargumente und
    keine erkennbare Feedbackpersistenz vorhanden. Dashboard-Evidenz fehlt noch.
  - **Umsetzung:** Statuswerte `implementiert`, `lokal getestet`,
    `Live-Nachweis ausstehend`, `teilweise` und `nicht umgesetzt` verwenden.
  - **Abnahme:** Jede als umgesetzt markierte Anforderung verweist auf Code-Test
    und, falls HA-abhängig, auf Deployment-Evidenz.

## Bereits behobene oder zuvor bekannte Findings

### P0 – E-Mail-Kill-Switch

- [x] **Aktuelle externe Mailpfade fail-closed schützen.**
  - Nur `email.enabled=true` und Switchzustand `on` erlauben den Serviceaufruf.
  - Manueller Pfad und Race-Prüfung unmittelbar vor `call_service()` sind
    getestet.
  - `_on_alert()` versendet keine Beschwerde-Mail.
  - Der read-only Health-Sensor zeigt Policy-Zustand und Fehlercode.
  - Automatischer Versand bleibt deaktiviert, bis das getrennte Status- und
    Migrationsthema später mit repräsentativen Daten bearbeitet wird.

### P0 – Schutz vor unbeabsichtigter externer Kommunikation

- [x] **Dry-Run und External-Communication als getrennte, fail-closed Gates
  implementieren.**
  - Die `email.to`-/`bcc`-Werte allein waren kein ausreichender Schutz, weil
    der Wrapper bisher kein explizites `target` an den
    Home-Assistant-Notify-Service übergab. Damit konnten dessen
    Defaultempfänger maßgeblich sein.
  - Der Wrapper übergibt nun immer eine explizite, normalisierte Zielliste. Im
    Dry-Run oder bei fehlendem, falschem, ausgeschaltetem, unbekanntem oder
    nicht lesbarem External-Helper stammen alle Ziele ausschließlich aus
    `email.dry_run.to` und `email.dry_run.bcc`.
  - Externe Ziele benötigen `email.dry_run.enabled=false` und zweimal den
    exakten Zustand `on` des `input_boolean` aus
    `email.external_communication_entity`. Ein Wechsel von `on` nach `off`
    unmittelbar vor dem Serviceaufruf fällt auf interne Ziele zurück.
  - Eine leere interne Zielliste blockiert den Serviceaufruf. Der allgemeine
    Mail-Kill-Switch bleibt das übergeordnete Gate und wird ebenfalls zweimal
    geprüft.
  - Die produktive Config wurde nicht verändert. Der Deploy-Agent muss
    `email.dry_run.to=["observer@example.com"]`, leeres Dry-Run-BCC und einen
    ausgeschalteten External-Helper nachweisen.
  - Sechs zusätzliche Regressionstests prüfen interne Zustellung, fehlendes
    internes Ziel, unbekannte External-Zustände, Dry-Run-Priorität,
    External-Doppelprüfung und den `on`-nach-`off`-Race.

### P2 – Teil-Deployment durch Installer

- [x] **Pflichtquellen vorprüfen und Code mit Rollback aktivieren.**
  - Vorprüfung, Check, Dry-Run, Staging, Backup, atomarer Einzeldateiwechsel,
    Release-ID und Rollback sind umgesetzt.
  - Lokale Tests decken die wesentlichen Positiv- und Fehlerpfade des
    Installers ab.
  - Die operative Bedienung steht nur in `installation-appdaemon.md`.
  - CI und ShellCheck bleiben als allgemeiner Qualitätsausbau offen.

### P1 – Lokale Primärquelle und Mirror sind wieder synchron

- [x] **Wrapper und Engine in `appdaemon/` und `apps/` wieder angleichen; private Config bleibt separat.**
  - **Evidenz:** `appdaemon/apps/overflight_monitor/overflight_monitor.py`,
    `apps/overflight_monitor/overflight_monitor.py`,
    `appdaemon/apps/overflight_monitor/engine/overflight_monitor.py` und
    `apps/overflight_monitor/engine/overflight_monitor.py` sind wieder identisch.
    Der einzige verbleibende Unterschied im Mirror ist die lokale
    `config.json`.
  - **Auswirkung:** Fixes treffen wieder dieselbe Codebasis; der Mirror
    spiegelt den deploybaren Stand konsistent.
  - **Umsetzung:** Keine weitere Codeabweichung zwischen Primärquelle und Mirror
    erzeugen, außer bewusst lokalen Konfigurationswerten.
  - **Abnahmekriterien:** Code-Dateien im Mirror sind bytegleich zur
    Primärquelle; nur lokale Konfigurationen und Laufzeitdaten unterscheiden
    sich.

### P1 – ADS-B-Fehler wurden vom leeren Luftraum getrennt

- [x] **Erfolgreiche leere Antwort und Providerfehler unterschiedlich modellieren.**
  - `AdsbFetchResult` trennt `success` und `error` sowie stabile Fehlercodes.
  - HTTP-, Netzwerk-, Timeout-, ungültige und unerwartete Antworten erreichen
    `process_detection()` nicht.
  - Bei Fehler bleiben aktive Flüge, Kandidaten und `previous_icaos`
    unverändert.
  - Eine erfolgreiche Antwort mit leerer Flugliste erreicht weiterhin den
    normalen Detection-Pfad.
  - Acht lokale ADS-B-Regressionstests laufen ohne Netzwerk und Home Assistant.
  - Der öffentlich als nautische Meilen definierte API-Radius wird aus
    `radius_km` aufgerundet umgerechnet. Ein anschließender Haversine-Filter
    lässt nur Positionen innerhalb des konfigurierten Kilometer-Radius in die
    Detection.
  - Ungültige, nicht positive oder vom API-Maximum 250 NM nicht abdeckbare
    Radien werden vor dem HTTP-Aufruf als `invalid_config` abgewiesen.

### P1 – Archivpfad aus Home Assistants internem `.storage` verlagern

- [ ] **Archiv mit einer kontrollierten Migration in einen AppDaemon-eigenen
  Datenpfad verlagern.**
  - **Restproblem:** Der Wrapper wählt ohne expliziten `archive_path` weiterhin
    bevorzugt `/homeassistant/.storage` oder `/config/.storage`. Dieser
    bestehende Pfad wurde in diesem Paket absichtlich nicht geändert, damit ein
    Upgrade nicht scheinbar alle historischen Flüge verliert.
  - **Bereits umgesetzt:** `save_ha_storage()` schreibt über eine temporäre
    Datei im selben Verzeichnis, `flush`, `fsync` und `os.replace`. Ein
    SHA-256-Fingerprint verhindert Writes ohne inhaltliche Änderung. Der
    Fingerprint wird erst nach erfolgreichem Write aktualisiert, sodass ein
    Fehler beim nächsten Poll erneut versucht wird. Ungültige Archive werden
    nicht mehr still als leeres Archiv interpretiert. Ein vorhandenes, gültiges
    leeres Archiv löst keinen erneuten Legacy-Import aus.
  - **Verifizierte Abnahme:** 100 unveränderte Polls erzeugen null
    Archivwrites. Ein simulierter Fehler bei `os.replace` erhält die vorherige
    Datei bytegenau und entfernt die temporäre Datei. Der nächste
    Persistenzversuch wird nicht unterdrückt.
  - **Noch umzusetzen:** Repräsentative, anonymisierte Archive und die real
    eingesetzten Pfade gemäß Datenbeschaffungs-Todo prüfen. Danach Zielpfad,
    Einmalmigration, Kollisionsregeln, Berechtigungen, Rollback und Verhalten
    bei gleichzeitig vorhandenem Quell- und Zielarchiv festlegen. Erst nach
    diesen Tests den Defaultpfad ändern. Kein Produktionspfad darf danach
    direkt nach `/config/.storage` schreiben.

### P1 – Enrichment-Queue kann alte Flüge dauerhaft verhungern lassen

- [ ] **Retry-Zeitpunkt und faire Queue-Reihenfolge implementieren.**
  - **Evidenz:** `retry_after_minutes` wird in
    `appdaemon/apps/overflight_monitor/engine/overflight_monitor.py:1478-1487`
    eingelesen, aber nicht zur Fälligkeit verwendet. Die Auswahl bei
    Zeile 1577-1587 sortiert mit negativem Zeitstempel, also neueste Flüge
    zuerst, und verarbeitet nur `max_per_cycle`.
  - **Laufzeitevidenz:** Im Snapshot waren nur 113 von 6.090 abgeschlossenen
    Flügen vollständig angereichert; 3.930 waren `partial`, 2.047 `pending`.
  - **Auswirkung:** Neue Kandidaten verdrängen alte dauerhaft. Fehlgeschlagene
    Einträge verbrauchen unnötig wiederholt API-Quota.
  - **Umsetzung:** Persistentes `next_enrichment_at`, exponentielles Backoff und
    terminalen Fehlerstatus einführen. Primär nach Fälligkeit und Alter
    sortieren. Alte Jobs benötigen eine garantierte Bearbeitungsgrenze.
  - **Abnahmekriterien:** Dauerhaft neue Jobs verhindern keinen alten fälligen
    Job. Vor `next_enrichment_at` erfolgt kein Request. Neustart erhält
    Queue-Reihenfolge und Retry-Zeitpunkte.

### P1 – Versandstatus kann nicht zwischen „versendet“, „simuliert“ und „übersprungen“ unterscheiden

- [x] **E-Mail-Zustände explizit modellieren und Serviceannahme verifizieren.**
  (`260810.01`, Zielbild umgesetzt)
  - **Umsetzung:** JSONL-Audit mit Statusen (`submitted`, `partial`,
    `failed_retryable`, `failed_terminal`, `suppressed`, …), Outbox,
    Retry/Backoff, kompakte HA-Ops-Sensoren. Legacy-`email_sent`-Boolean bleibt
    kompatibel am Flug; kanonische Wahrheit ist das Audit.
  - **Abnahme:** `tests/test_email_betrieb.py`; Details
    [email-betrieb-zielbild.md](./email-betrieb-zielbild.md) /
    [email-betrieb-implementation-handover.md](./email-betrieb-implementation-handover.md).
  - **Weiter offen (betrieblich):** Live-SMTP-/Notify-Vertrag und
    Mailbox-Append für Sent Items.

### P2 – Provider-Backoff und Logging sind unvollständig

- [ ] **Rate-Limits, DNS- und Timeoutfehler zentral mit Backoff und Logaggregation behandeln.**
  - **Evidenz:** OpenSky verwendet in der primären Engine bei Zeile 388-411
    einen festen Zeitraum nur für HTTP 429. `Retry-After` wird nicht gelesen;
    DNS-/TLS-/Timeoutfehler erhalten kein Backoff. adsb.lol bei Zeile 414-437
    besitzt keinen Rate-Limiter. `ErrorLog.write()` bei Zeile 262-270 hängt jede
    Meldung unbegrenzt an.
  - **Auswirkung:** Wiederholte Requests verschärfen Störungen und erzeugen
    tausende nahezu identische Logzeilen.
  - **Umsetzung:** Pro Provider Circuit Breaker, exponentielles Backoff mit
    Jitter, `Retry-After` und aggregierte Fehlermeldungen implementieren.
    Logrotation und Retention ergänzen.
  - **Abnahmekriterien:** Tests für 429/420/503, DNS, TLS und Read-Timeout.
    Kein Request vor Fälligkeit; Fehlerburst erzeugt eine Zusammenfassung.

### P2 – Config besitzt kein Schema und kann erst im Poll-Zyklus scheitern

- [ ] **Config vollständig beim Start validieren.**
  - **Evidenz:** `load_config()` bei
    `appdaemon/apps/overflight_monitor/engine/overflight_monitor.py:282-284`
    lädt nur JSON. Spätere Zugriffe erwarten Pflichtfelder und Typen. Fehler
    werden bei Zeile 1871-1891 pauschal im Poll abgefangen.
  - **Auswirkung:** Tippfehler, ungültige Intervalle, falsche Typen oder fehlende
    Schlüssel können jeden Poll erneut fehlschlagen lassen.
  - **Umsetzung:** Versioniertes Schema für Koordinaten, Intervalle, Schwellen,
    Mailfelder, Entity-IDs und Pfade. Ungültige Config vor Schedulerstart mit
    exaktem Feldpfad ablehnen; keine Secret-Werte loggen.
  - **Abnahmekriterien:** Beispielconfig besteht. Je ein negativer Test pro
    Regel erzeugt eine verständliche Startfehlermeldung und keinen Scheduler.

### P2 – Lokale Regressionstests vorhanden, CI fehlt

- [ ] **Die vorhandene lokale Testbasis in einer verpflichtenden CI
  automatisieren.**
  - **Aktueller Stand:** Lokale Tests decken Mail-Policy, ADS-B-Semantik,
    JSON-/SQLite-Archivpersistenz und Installer ab. Die Prüfkommandos sind
    dokumentiert. Eine CI-Konfiguration, die diese Prüfungen bei jedem Pull
    Request erzwingt, fehlt weiterhin.
  - **Auswirkung:** Tests können vor einem Merge oder Release versehentlich
    nicht ausgeführt werden. Noch nicht bearbeitete Queue-, Retry- und
    Migrationspfade besitzen weiterhin keine vollständige Abdeckung.
  - **Umsetzung:** CI für Python-Syntax, JSON-Validierung, Tests,
    Installer-Check, Mirror-Drift und Secret-Scan. Neue P0/P1-Fixes benötigen
    jeweils einen gezielten Regressionstest.
  - **Abnahmekriterien:** Pull Requests werden bei Fehlern blockiert; die
    jeweils aktuelle vollständige Suite läuft reproduzierbar ohne Home
    Assistant.

### P2 – Lokale sensible und generierte Dateien sind noch im Projektbaum

- [ ] **Review-/Source-Baum weiter von Runtime- und Secret-Dateien trennen.**
  - **Evidenz:** Im Workspace liegen weiterhin `appdaemon/secrets.yaml`, zwei
    echte `config.json`, Laufzeitdaten, Diagnosekopien und mehrere `.DS_Store`.
    `.gitignore` schützt viele davon, aber nur solange alle Änderungen über
    dieses Ignore-Setup erfolgen.
  - **Auswirkung:** Erhöhtes Risiko für versehentliche Veröffentlichung,
    falsche Diff-Reviews und veraltete Diagnosebefunde.
  - **Umsetzung:** Source-Git-Worktree, private Runtime-Config und temporäre
    Diagnosen in getrennten Verzeichnissen halten. `.DS_Store` entfernen und
    global ignorieren. Vor Commit und Deployment Secret-Scan ausführen.
  - **Abnahmekriterien:** Git-Worktree enthält nur Quellcode, generische
    Beispiele und Doku. Secret-/Runtime-Verzeichnisse sind außerhalb und
    automatisierte Scans finden keine privaten Werte.

## Konkrete Implementierungsanweisungen und Samples

Die folgenden Beispiele sind Übergabe-Samples für den umsetzenden KI-Agenten.
Sie sind noch nicht in den Produktivcode übernommen. Der Agent soll sie an den
dann aktuellen kanonischen Git-Stand anpassen und jeden Schritt zuerst durch
einen fehlschlagenden Regressionstest absichern.

### 1. Vorbereitung: kanonischen Stand festlegen

Ziel: Kein Fix darf parallel in `appdaemon/` und `apps/` implementiert werden.

Anweisung:

1. Einen echten Clone von `apographon/overflight-monitor` als Arbeitsverzeichnis
   verwenden.
2. Neuen Branch vom freigegebenen Commit erstellen.
3. Lokale Datei
   `appdaemon/apps/overflight_monitor/engine/overflight_monitor.py` gegen
   GitHubs `appdaemon/apps/overflight_monitor/engine.py` vergleichen.
4. Jede lokale Abweichung einzeln klassifizieren:
   - übernehmen;
   - durch GitHub-Version ersetzen;
   - bewusst verwerfen.
5. Erst danach die folgenden Fixes nur in der festgelegten Engine- und
   Wrapper-Datei umsetzen.
6. `apps/` später ausschließlich aus dem getesteten Build erzeugen.

Erforderlicher Nachweis im Pull Request:

```text
Base commit:
Canonical engine:
Canonical wrapper:
Absichtlich übernommene lokale Abweichungen:
Verworfene Altstände:
Erwarteter Deployment-Zielpfad:
```

### 2. Installer und Deployment

- [x] **Teil-Deployments durch Vorprüfung, Staging und Rollback verhindern.**
  - **Umgesetzt:** Der Installer unterstützt `--check`, `--dry-run`, sichere
    Zielprüfung, vollständige Source-Validierung, Staging, Code-Backup, atomaren
    Einzeldateiwechsel, Rollback und `DEPLOYED_VERSION`.
  - **Schutzgrenze:** AppDaemon muss während der Aktivierung gestoppt sein, weil
    mehrere Dateien einzeln atomar gewechselt werden.
  - **Nachweis:** Automatisierte Tests decken Erstinstallation, Idempotenz,
    Config-Erhalt, fehlende Quellen, unsichere Ziele, Rollback eines bestehenden
    Deployments und fehlgeschlagene Erstinstallation ab.
  - **Operative Quelle:** Bedienung, Transportweg, Exit-Codes, Deployment-Gates
    und manuelles Notfall-Rollback stehen ausschließlich in
    `installation-appdaemon.md`.
  - **Weiter offen:** CI und ShellCheck; sie sind Qualitätsausbau, aber kein
    offener Teil des behobenen Teil-Deployment-Findings.
  - **Dashboard:** Ein YAML-Dashboard kann optional nur mit gemeinsam gesetzter
    Quelle und explizitem Ziel eingebunden werden. Es durchläuft dasselbe
    Staging, Backup und Rollback. Ohne beide Parameter bleibt das Dashboard
    unberührt. Storage-Mode-Dashboards werden nicht direkt geschrieben.

### 3. E-Mail-Arbeitspakete ohne Datenmodelländerung

Die E-Mail-Weiterentwicklung wird bewusst in kleine, separat testbare Pakete
geteilt. Kein Paket in diesem Abschnitt verändert gespeicherte Überflüge.

#### Paket A – Kill-Switch und Guard-Sensor

- [x] zentrale Policy mit strukturiertem Ergebnis;
- [x] ausschließlich Switchzustand `on` erlaubt Versand;
- [x] `off`, unbekannte Zustände und Lesefehler blockieren fail-closed;
- [x] erneute Prüfung unmittelbar vor dem Serviceaufruf;
- [x] direkter Mailaufruf aus dem Alert-Pfad entfernt;
- [x] Mail-Service ohne Fallback auf Push-Service;
- [x] Health-Sensor `sensor.<prefix>_email_guard`;
- [x] Tests für Policy, manuellen Pfad und Race-Fall.

Der Health-Sensor schreibt nur Home-Assistant-Zustand und Attribute. Er
verändert weder Archiv noch bestehende Flug- oder E-Mail-Felder.

#### Paket B – Manuellen Feedbackpfad fachlich trennen

Dieses Paket ist in zwei getrennte Aufgaben geteilt. Zuerst wird ausschließlich
der Ist-Zustand erhoben. Erst nach Review dieser Daten darf eine
Implementierungsaufgabe formuliert werden.

##### Paket B0

> **Status `260804.06`:** Paket B0 **superseded** (Feedback implementiert + getestet). Checklisten nur noch historisch.
 – Read-only Datenerhebung durch Agent mit Home-Assistant-Zugriff

**Auftrag für den Agenten:** Analysiere read-only, wie das „zu laut“-Feedback
aktuell ausgelöst, einem Flug zugeordnet und gespeichert wird. Keine
Home-Assistant-Entity, Datei, Datenbank, Config oder Automation verändern.
Keinen Button testweise drücken, keinen Service auslösen, keine Mail senden und
nichts deployen. Vorhandene Daten und Historie nur lesen.

**Stop-Gates:**

- [x] Home-Assistant-Zugriff ist read-only oder alle verwendeten Aktionen sind
  nachweislich reine Lesezugriffe.
- [x] Es wird keine produktive Datei in dieses Repository kopiert.
- [x] Rohdaten mit Secrets oder personenbezogenen Werten werden nicht
  gespeichert.
- [x] Wenn eine benötigte Quelle nicht read-only erreichbar ist, wird sie als
  `nicht_erreichbar` dokumentiert und nicht durch einen Schreibtest ersetzt.

**Zu untersuchende Definitionen:**

- [x] Entity-ID und Domain des „zu laut“-Buttons oder Helpers ermitteln.
- [x] aktuellen Zustand und relevante Attribute erfassen.
- [x] Dashboard-Konfiguration, Automation, Script und AppDaemon-Listener
  identifizieren, die den Button referenzieren.
- [x] den statischen Ablauf von Button/Event über Callback, Sensor/Event,
  Persistenz und optionalen Mail-Service dokumentieren.
- [x] feststellen, ob `input_button`, `button`, `input_boolean`, Event oder ein
  anderer Mechanismus verwendet wird.

**Zu untersuchende Persistenzquellen:**

- [x] Overflight-Monitor-HA-Storage read-only untersuchen.
- [x] lokale `data/overflights.txt` untersuchen, falls vorhanden.
- [x] relevante Recorder-Zustände und Events untersuchen, falls Feedback nur
  dort sichtbar ist.
- [x] AppDaemon-Logs ausschließlich für bereits vergangene Feedbackvorgänge
  prüfen.
- [x] prüfen, ob Feedback nur als flüchtiger Sensorzustand existiert.
- [x] je Quelle dokumentieren: Pfad oder Entity, Format, Schema-Version,
  Schlüssel, Datentypen, Nullable-Felder und bekannte Wertevarianten.

**Benötigte anonymisierte Datenvarianten:**

- [x] ein aktiver Überflug;
- [x] ein abgeschlossener Überflug mit nachweisbarem Feedback;
- [x] ein abgeschlossener Überflug ohne Feedback;
- [x] der zuletzt alarmierte Überflug;
- [x] ein Eintrag aus `pending_verification`, falls vorhanden;
- [x] ein Legacy-Datensatz mit `email_sent=true`, falls vorhanden;
- [x] ein Legacy-Datensatz mit `email_sent=false`, falls vorhanden;
- [x] ein unvollständiger oder abweichender Datensatz, falls real vorhanden.

Es dürfen keine künstlichen Produktivdatensätze erzeugt werden. Wenn eine
Variante nicht existiert, wird dies als `nicht_gefunden` dokumentiert.

**Gezielt zu suchende Felder oder semantische Entsprechungen:**

```text
id
status
feedback
feedback_at
feedback_source
too_loud
disturbed
complaint
manual
email_sent
email_sent_at
email_status
triggered_rules
last_alert
overflight_id
overflight_start
overflight_end
created_at
updated_at
```

**Anonymisierungsregeln:**

- Namen, Anschriften, E-Mail-Adressen, Telefonnummern und Secrets vollständig
  durch generische Werte ersetzen.
- API-Schlüssel, Tokens, Cookies, Auth-Header und vollständige `secrets.yaml`
  niemals übernehmen.
- Koordinaten entfernen oder auf generische, erkennbar künstliche Werte
  setzen.
- ICAO24, Callsign und Registrierung durch stabile Platzhalter wie
  `ICAO_A`, `FLIGHT_A` und `REG_A` ersetzen. Derselbe Originalwert muss
  innerhalb aller Samples denselben Platzhalter erhalten.
- Zeitstempel dürfen erhalten bleiben, wenn sie keine private Anwesenheit
  offenlegen; sonst alle Zeitstempel mit demselben Offset verschieben.
- Entity-IDs dürfen anonymisiert werden, ihre Domain muss erhalten bleiben.
- Feldnamen, Datentypen, `null`-Werte und Beziehungen dürfen nicht verändert
  werden.
- Freitexte nur übernehmen, wenn sie für die Semantik erforderlich und sicher
  anonymisiert sind.

**Verbindlicher Ablageort:**

Nur anonymisierte Analyseergebnisse unter dem bereits ignorierten Pfad

```text
ha-diagnostics/feedback_data_analysis/YYYYMMDD-HHMMSS/
```

ablegen. Keine Rohdaten daneben speichern. Der Zeitstempel bezeichnet den
Beginn der Erhebung in Europe/Berlin.

**Verbindliche Dateistruktur:**

```text
ha-diagnostics/feedback_data_analysis/YYYYMMDD-HHMMSS/
├── manifest.json
├── summary.md
├── event_flow.md
├── entities.json
├── persistence_schema.md
├── sample_active.json
├── sample_completed_with_feedback.json
├── sample_completed_without_feedback.json
├── sample_last_alert.json
├── sample_pending_verification.json
├── sample_legacy_email_sent_true.json
├── sample_legacy_email_sent_false.json
└── open_questions.md
```

Für eine nicht vorhandene Datenvariante bleibt die Datei bestehen und enthält:

```json
{
  "availability": "nicht_gefunden",
  "reason": "Kurze, sachliche Begründung"
}
```

Für eine nicht erreichbare Quelle wird `availability` auf
`nicht_erreichbar` gesetzt. Keine leeren Dateien erzeugen.

**`manifest.json`:**

```json
{
  "analysis_version": 1,
  "created_at": "YYYY-MM-DDTHH:MM:SS+02:00",
  "timezone": "Europe/Berlin",
  "read_only": true,
  "home_assistant_version": "anonymisierte Versionsnummer oder unbekannt",
  "appdaemon_version": "anonymisierte Versionsnummer oder unbekannt",
  "source_categories": [
    "entity_registry",
    "state_machine",
    "recorder",
    "appdaemon_config",
    "app_storage",
    "logs"
  ],
  "anonymization": {
    "direct_identifiers_removed": true,
    "coordinates_removed_or_replaced": true,
    "stable_flight_placeholders": true,
    "secrets_included": false
  },
  "files": [
    {
      "path": "sample_active.json",
      "availability": "vorhanden",
      "sha256": "SHA-256 des anonymisierten Files"
    }
  ]
}
```

Alle tatsächlich erzeugten Dateien müssen in `files` stehen. Hashes werden erst
nach abgeschlossener Anonymisierung berechnet.

**`persistence_schema.md` muss pro Quelle beantworten:**

- Was ist die fachliche und technische Source of Truth?
- Welche Container existieren, zum Beispiel `active`, `completed`,
  `pending_verification`?
- Welcher Schlüssel identifiziert einen Überflug?
- Wie wird Feedback referenziert?
- Welche Felder werden dauerhaft, nur im Recorder oder nur im Speicher
  gehalten?
- Gibt es Schema- oder Versionsfelder?
- Welche E-Mail-Felder existieren wirklich in Bestandsdaten?
- Welche Abweichungen zwischen alten und neuen Datensätzen wurden gefunden?

**`event_flow.md` muss den beobachtbaren Ist-Ablauf beschreiben:**

```text
Button/Helper
  -> Home-Assistant-Event oder State Change
  -> Automation/Script/AppDaemon-Callback
  -> Auswahl des zugeordneten Überflugs
  -> Feedback-Persistenz oder nur Sensor/Event
  -> optionaler Mailpfad
```

Jeder Pfeil wird als `belegt`, `abgeleitet` oder `unklar` markiert. Für
`belegt` wird die anonymisierte Quelle genannt. Keine Vermutung als Tatsache
darstellen.

**`summary.md` muss eindeutig beantworten:**

- [x] Wird Feedback dauerhaft gespeichert: `ja`, `nein` oder `unklar`?
- [x] Was ist die verbindliche Source of Truth?
- [x] Wie wird Feedback einem Überflug zugeordnet?
- [x] Überlebt Feedback einen AppDaemon-Neustart?
- [x] Ist Feedback technisch mit dem Mailversand gekoppelt?
- [x] Was passiert laut vorhandener Evidenz bei Switch `off`?
- [x] Sind mehrere Feedbackaktionen pro Überflug darstellbar?
- [x] Welche realen Datenvarianten wurden gefunden?
- [x] Welche Quellen oder Fragen blieben offen?
- [x] Reicht die Evidenz für eine Implementierung ohne Datenmigration?

**Abschluss und Übergabe:**

- [x] JSON-Dateien lokal parsen und gültiges UTF-8 bestätigen.
- [x] Manifest gegen vorhandene Dateien und SHA-256-Hashes prüfen.
- [x] Stichprobe durchführen, dass keine Secrets, echten E-Mail-Adressen,
  Koordinaten oder direkten Personenkennzeichen enthalten sind.
- [x] In `open_questions.md` keine Lösung entwerfen, sondern nur fehlende
  Fakten und Unsicherheiten notieren.
- [x] Unter diesem Paket in `code_review_findings.md` ausschließlich den
  relativen Analysepfad, Erhebungszeitpunkt und Status ergänzen.
- [x] Keine Checkbox von Paket B1 oder späteren Datenmodell-Aufgaben abhaken.

Erwarteter Statuseintrag:

```text
Analyse B0:
- Status: vollständig | teilweise | blockiert
- Pfad: ha-diagnostics/feedback_data_analysis/YYYYMMDD-HHMMSS/
- Erhoben: YYYY-MM-DDTHH:MM:SS+02:00
- Read-only: ja
- Offene Quellen: keine | kommagetrennte Liste
```

##### Paket B1

> **Status `260804.06`:** Paket B1 **superseded** (Feedback-Persistenz + Tests vorhanden).
 – Umsetzung erst nach Review von B0

- [x] B0-Ergebnis prüfen und Source of Truth bestätigen.
- [x] kleinste Lösung ohne Migration und ohne Änderung alter Datensätze
  spezifizieren.
- [x] Feedback unabhängig vom Mailversand explizit speichern.
- [x] Rückgabestatus für „Feedback gespeichert, Mail blockiert“ definieren.
- [x] Tests für Feedback bei Switch `off`, `unknown` und `on` ergänzen.

Paket B1 darf nicht begonnen werden, solange B0 nicht vollständig ausgewertet
ist oder die Source of Truth unklar bleibt.

#### Paket C – Präsenzpolicy

- [x] vorhandene Präsenzargumente entweder vollständig implementieren oder aus
  Beispielen und produktiver Konfiguration entfernen;
  (**Status `260804.07`:** `evaluate_presence_policy` + `home_only`/`always`
  live; Tests in `test_email_slots`; Live-Default oft `always`)
- [x] Kill-Switch bleibt immer das erste und nicht übersteuerbare Gate;
- [x] Zustandsmatrix und Tests vor Codeänderung festlegen.

#### Abgrenzung

Automatischer Versand, `email_sent`-Ablösung, Retry-Fenster, Idempotenz und
Legacy-Migration gehören nicht zu diesen kleinen Paketen. Sie bleiben im
nachfolgenden Finding dokumentiert und benötigen vor Umsetzung repräsentative,
anonymisierte Bestandsdaten.

### Dashboard-Unterlagen – Read-only Auftrag für Agent mit Home-Assistant-Zugriff

**Ziel:** Das tatsächlich verwendete Lovelace-Dashboard so bereitstellen, dass
Entity-Referenzen, Sicherheitsdarstellung, Karten, Layout und Abhängigkeiten
offline geprüft werden können. Noch keine Dashboard-Änderung durchführen.

**Konkretes Umsetzungs-Todo nach Abschluss der Read-only-Analyse:**

- [x] **Einen eigenen E-Mail-Dry-Run-Schalter direkt neben dem
  Mail-Kill-Switch darstellen.**
  - **Entity:** Bevorzugt
    `input_boolean.overflight_monitor_email_dry_run`; die endgültige Entity-ID
    muss zur bestehenden Namenskonvention passen und in `apps.yaml` oder
    `config.json` explizit referenziert werden.
  - **Bedeutung:** `on` erzwingt ausschließlich die interne Zustellung an
    `observer@example.com`. `off` erlaubt allein noch keine externe Zustellung.
    Externe Kommunikation benötigt weiterhin zusätzlich den allgemeinen
    Mail-Kill-Switch und den separaten External-Communication-Helper.
  - **Fail-closed:** `unknown`, `unavailable`, fehlende Entity oder Lesefehler
    müssen wie Dry-Run `on` behandelt werden. Ein Dashboard- oder
    Home-Assistant-Neustart darf externe Empfänger nicht freigeben.
  - **Layout:** Beide Schalter in derselben Zeile oder unmittelbar
    nebeneinander: links „E-Mail aktiv“, rechts „Dry-Run: nur intern“. Auf
    Mobilgeräten dürfen sie direkt untereinander umbrechen, müssen aber als
    zusammengehöriger Sicherheitsblock erkennbar bleiben.
  - **Statusanzeige:** Der Dry-Run-Schalter zeigt klar `Nur intern` versus
    `Externe Kommunikation weiterhin separat gesperrt/freigegeben`. Keine
    externe E-Mail-Adresse im Dashboard anzeigen.
  - **Interaktion:** Keine Toggle-Aktion darf zugleich einen Mailversand
    auslösen. Für das Ausschalten des Dry-Runs ist eine Bestätigung erforderlich.
    Der External-Communication-Helper darf dadurch nicht automatisch geändert
    werden.
  - **Code-Anpassung:** Der Wrapper muss den Helperzustand unmittelbar vor dem
    Notify-Service lesen und in die bestehende Empfänger-Policy einspeisen.
    Die statische Einstellung `email.dry_run.enabled` bleibt als sichere
    Untergrenze beziehungsweise Fallback erhalten.
  - **Health-Sensor:** `sensor.overflight_monitor_email_guard` soll zusätzlich
    den effektiven Dry-Run-Zustand und einen stabilen Policy-Code bereitstellen,
    aber keine Empfängeradresse.
  - **Tests:** Zustände `on`, `off`, `unknown`, `unavailable`, fehlender Helper,
    Getterfehler und Wechsel `off` nach `on` unmittelbar vor Versand testen.
    `on` oder jeder unklare Zustand muss immer das interne Target ergeben.
  - **Abnahme:** Visuell direkt neben dem Kill-Switch, Desktop und Mobil
    geprüft; Dry-Run `on` sendet einen freigegebenen Test nur intern; Dry-Run
    `off` bei External-Communication `off` bleibt ebenfalls intern; kein
    Schalterwechsel sendet selbst eine Mail.

**Verbindliche Sicherheitsregeln:**

- [x] ausschließlich bestehende Dashboard-, Registry-, State- und
  Ressourceninformationen lesen;
- [x] keinen Button drücken und keine `tap_action`, `hold_action`,
  `double_tap_action`, Automation, Script oder Serviceaktion auslösen;
- [x] Dashboard nicht in den Bearbeitungsmodus versetzen, wenn bereits das
  Öffnen oder Verlassen Änderungen speichern könnte;
- [x] keine Lovelace-, Storage-, YAML-, Registry- oder Theme-Datei verändern;
- [x] keine produktive Rohdatei in das Projekt kopieren;
- [x] keine Secrets, Tokens, Cookies, privaten URLs oder personenbezogenen
  Werte speichern;
- [x] wenn ein sicherer read-only Export nicht möglich ist, die Quelle als
  `nicht_erreichbar` dokumentieren und nicht durch einen Schreibzugriff
  ersetzen.

**Zu identifizierender Dashboard-Umfang:**

- [x] Dashboard-Titel, URL-Pfad und Modus (`storage`, `yaml` oder unbekannt);
- [x] alle Views, Subviews und sichtbaren Bereiche des Overflight Monitor;
- [x] alle Karten, Badges, Chips, Sections und Conditional Cards, die
  Overflight-, Flug-, Mail-, Feedback- oder Map-Entities verwenden;
- [x] alle referenzierten Scripts, Automationen, Helpers und Services;
- [x] alle verwendeten Custom Cards, Frontend-Ressourcen und Themes inklusive
  Version, sofern read-only ermittelbar;
- [x] mobile und Desktop-Anordnung, soweit vorhanden;
- [x] Sichtbarkeitsregeln nach Benutzer, Bildschirmgröße oder Entity-Zustand.

**Entity-Abgleich:**

- [x] jede im Dashboard referenzierte Entity vollständig erfassen;
- [x] pro Entity Domain, anonymisierte Entity-ID, Existenzstatus, State-Typ und
  verwendete Attribute dokumentieren;
- [x] insbesondere gegen diese aktuellen Soll-Entities prüfen:
  - `sensor.overflight_monitor_active`
  - `sensor.overflight_monitor_last_run`
  - `sensor.overflight_monitor_completed`
  - `sensor.overflight_monitor_last_overflight`
  - `sensor.overflight_monitor_corridor`
  - `sensor.overflight_monitor_trend`
  - `sensor.overflight_monitor_last_alert`
  - `sensor.overflight_monitor_email_guard`
  - `device_tracker.<app_slug>_01` bis
    `device_tracker.<app_slug>_<map_slots>`
- [x] alte Referenzen mit `legacy-prefix`, nicht vorhandene Entities und
  inkonsistente Prefixe markieren;
- [x] technische Map-Slots von bewusst sichtbaren Dashboard-Entities
  unterscheiden; die Slots werden ausschließlich per `set_state` gepflegt,
  ohne deprecated `device_tracker.see`;
- [x] Mail-Kill-Switch, Mail-/Feedback-Button und deren aktuelle
  Sicherheitsaktionen gesondert erfassen.
- [x] vorhandenen oder fehlenden Dry-Run-Helper und dessen mögliche
  Platzierung direkt neben dem Mail-Kill-Switch gesondert erfassen.

**Anonymisierung:**

- Dashboard-Struktur, Kartentypen, Schlüssel, Entity-Domains und Beziehungen
  erhalten.
- Namen, Personen, Adressen, E-Mail-Adressen und interne Hostnamen durch
  generische Platzhalter ersetzen.
- Präzise Koordinaten, Zonen und private Kartenausschnitte entfernen oder
  erkennbar künstlich ersetzen.
- Geräte-, Personen- und Tracker-IDs stabil anonymisieren; gleiche
  Originalwerte verwenden überall denselben Platzhalter.
- Externe öffentliche Ressourcen-URLs dürfen als Domain plus Ressourcenpfad
  erhalten bleiben. Query-Tokens und private Basis-URLs entfernen.
- Screenshots müssen Benachrichtigungen, Namen, Adressen, genaue Kartenposition,
  Browserprofile und andere private Inhalte schwärzen.
- YAML-/JSON-Schlüssel, Einrückung, Kartennesting und Conditional-Logik nicht
  verändern.

**Verbindlicher Ablageort:**

```text
ha-diagnostics/dashboard_analysis/YYYYMMDD-HHMMSS/
```

Nur anonymisierte Ergebnisse dort ablegen. Keine Rohkopie außerhalb oder
innerhalb dieses Ordners speichern. Der Zeitstempel ist der Beginn der
Erhebung in Europe/Berlin.

**Verbindliche Dateistruktur:**

```text
ha-diagnostics/dashboard_analysis/YYYYMMDD-HHMMSS/
├── manifest.json
├── summary.md
├── dashboard.yaml
├── views_and_cards.md
├── entity_inventory.json
├── resource_inventory.json
├── action_inventory.json
├── dependency_inventory.md
├── screenshots/
│   ├── desktop_overview.png
│   └── mobile_overview.png
└── open_questions.md
```

`dashboard.yaml` enthält die vollständige anonymisierte Konfiguration des
betroffenen Dashboards. Falls Home Assistant nur JSON liefert, Inhalt
strukturgleich als YAML serialisieren und in `summary.md` die Originalform
`json` nennen. Keine Karten weglassen, weil Querverweise und Layout sonst nicht
prüfbar sind.

Falls ein Screenshot sicher nicht erzeugt werden kann, wird an seiner Stelle
eine gleichnamige JSON-Datei mit folgendem Inhalt erstellt:

```json
{
  "availability": "nicht_erreichbar",
  "reason": "Kurze, sachliche Begründung"
}
```

**`entity_inventory.json` Schema:**

```json
{
  "entities": [
    {
      "dashboard_reference": "sensor.overflight_monitor_active",
      "anonymized_entity_id": "sensor.overflight_monitor_active",
      "domain": "sensor",
      "exists": true,
      "state_type": "integer_as_string",
      "attributes_used_by_dashboard": [
        "status_line",
        "recent_traces"
      ],
      "views": [
        "overview"
      ],
      "cards": [
        "entities:0"
      ],
      "notes": ""
    }
  ]
}
```

Für anonymisierte Fremd-Entities darf
`dashboard_reference` beispielsweise `person.PERSON_A` enthalten. Eine nicht
vorhandene Referenz erhält `exists: false`; sie darf nicht still entfernt
werden.

**`resource_inventory.json` muss enthalten:**

- Core- oder Custom-Card-Name;
- Ressourcenpfad ohne Token;
- JavaScript-Modultyp;
- Version oder `unbekannt`;
- verwendende Views/Karten;
- Verfügbarkeit laut bestehender Konfiguration;
- erkennbare Abhängigkeit von HACS oder einem Theme.

**`action_inventory.json` muss jede Interaktion aufführen:**

```json
{
  "actions": [
    {
      "view": "overview",
      "card": "button:mail_feedback",
      "gesture": "tap_action",
      "action": "call-service",
      "target_domain": "input_button",
      "target_entity": "input_button.FEEDBACK_BUTTON",
      "confirmation_configured": false,
      "risk_note": "Löst potenziell einen Mailpfad aus; nicht getestet"
    }
  ]
}
```

Nur Konfiguration analysieren. Keine Action ausführen.

**`views_and_cards.md` muss pro View dokumentieren:**

- Reihenfolge und Verschachtelung der Karten;
- fachliches Ziel jeder Karte;
- verwendete Entities und Attribute;
- Conditional- und Visibility-Regeln;
- Desktop-/Mobilbesonderheiten;
- auffällige Duplikate;
- fehlende, unbekannte oder veraltete Entity-Referenzen;
- ob der Mail-Guard sichtbar ist;
- ob Mail-Kill-Switch und Dry-Run-Schalter direkt nebeneinander als
  Sicherheitsblock erkennbar sind;
- ob Kill-Switch, Dry-Run und Feedback-/Mail-Aktion fachlich klar getrennt sind;
- ob eine potenziell sendende Aktion eine Bestätigung besitzt.

**`summary.md` muss eindeutig beantworten:**

- [x] Ist das vollständige produktive Dashboard erfasst?
- [x] Welcher Dashboard-Modus wird verwendet?
- [x] Welche Overflight-Entities fehlen oder sind veraltet?
- [x] Existieren noch `legacy-prefix`-Referenzen?
- [x] Ist `sensor.overflight_monitor_email_guard` sichtbar?
- [x] Ist der Guard-Zustand vor einer Mail-/Feedbackaktion erkennbar?
- [x] Besitzt jede potenziell sendende Aktion eine Bestätigung?
- [x] Sind technische Map-Slots sinnvoll gekapselt?
- [x] Welche Custom Cards und Ressourcen sind für ein späteres Rendering nötig?
- [x] Welche Unterschiede bestehen zwischen Desktop und Mobil?
- [x] Welche drei kleinsten risikoarmen Dashboard-Verbesserungen sind durch
  Evidenz belegt?

Die drei Verbesserungen nur beschreiben und priorisieren, nicht implementieren.

**`manifest.json`:**

```json
{
  "analysis_version": 1,
  "created_at": "YYYY-MM-DDTHH:MM:SS+02:00",
  "timezone": "Europe/Berlin",
  "read_only": true,
  "dashboard_mode": "storage | yaml | unbekannt",
  "dashboard_path": "anonymisierter Pfad",
  "anonymization_complete": true,
  "actions_executed": false,
  "files": [
    {
      "path": "dashboard.yaml",
      "availability": "vorhanden",
      "sha256": "SHA-256 des anonymisierten Files"
    }
  ]
}
```

Alle Dateien und Screenshots müssen nach abgeschlossener Anonymisierung im
Manifest stehen. Fehlende oder nicht erreichbare Dateien werden mit Status und
Begründung aufgenommen.

**Abschlussprüfung:**

- [x] `dashboard.yaml`, alle JSON-Dateien und UTF-8-Dokumente lokal validieren.
- [x] Manifest gegen Dateien und SHA-256-Hashes prüfen.
- [x] alle Dashboard-Entity-Referenzen im Inventar wiederfinden.
- [x] alle `tap_action`, `hold_action` und `double_tap_action` im
  Action-Inventar wiederfinden.
- [x] Stichprobe auf Secrets, Tokens, echte E-Mail-Adressen, Namen,
  Koordinaten und private URLs durchführen.
- [x] bestätigen, dass keine Aktion ausgeführt und nichts gespeichert wurde.
- [x] unter diesem Abschnitt nur Status, relativen Pfad und Erhebungszeitpunkt
  ergänzen; keine Dashboard-Optimierung umsetzen.

Erwarteter Statuseintrag:

```text
Dashboard-Analyse:
- Status: vollständig | teilweise | blockiert
- Pfad: ha-diagnostics/dashboard_analysis/YYYYMMDD-HHMMSS/
- Erhoben: YYYY-MM-DDTHH:MM:SS+02:00
- Read-only: ja
- Aktionen ausgeführt: nein
- Offene Quellen: keine | kommagetrennte Liste
```

### 4. E-Mail-Zustand statt `email_sent`-Boolean

Kompatibilitätsziel: Alte Datensätze weiter lesen, neue Datensätze nur noch mit
einem eindeutigen Status schreiben.

Hilfsfunktion:

```python
EMAIL_STATUSES = {
    "pending",
    "suppressed",
    "skipped",
    "simulated",
    "submitted",
    "sent",
    "failed",
}


def mark_email_status(
    overflight: dict[str, Any],
    *,
    status: str,
    reason: str = "",
    at: str | None = None,
) -> None:
    if status not in EMAIL_STATUSES:
        raise ValueError(f"invalid email status: {status}")

    overflight["email_status"] = status
    overflight["email_status_reason"] = reason or None
    overflight["email_status_at"] = at or utc_now_iso()
    overflight["email_sent"] = status == "sent"
    overflight["email_sent_at"] = (
        overflight["email_status_at"] if status == "sent" else None
    )
    overflight["updated_at"] = utc_now_iso()
```

Der Sink soll einen expliziten Rückgabewert liefern:

```python
def send_email_poc(...) -> bool:
    if _email_sink is None:
        mark_email_status(
            overflight,
            status="simulated",
            reason="email_sink_not_configured",
        )
        return False

    accepted = bool(_email_sink(overflight, subject, body))
    if not accepted:
        raise RuntimeError("email service did not accept request")
    return True
```

Wrapper:

```python
def _on_email(...) -> bool:
    if not self.email_notify_service:
        return False

    # Service validieren und call_service ausführen.
    self.call_service(...)
    return True
```

Hinweis: Falls AppDaemon keine echte Zustellbestätigung liefert, darf der
Status maximal `submitted` heißen, nicht `sent`. `sent` ist nur zulässig, wenn
eine belastbare Bestätigung verfügbar ist.

Idempotency-Key:

```python
def email_idempotency_key(overflight: dict[str, Any], channel: str) -> str:
    flight_id = str(overflight.get("id") or "")
    recipient = str(overflight.get("email_recipient") or "")
    return f"{flight_id}:{channel}:{recipient}".lower()
```

Vor Versand prüfen, ob derselbe Key bereits `submitted` oder `sent` ist.

### 5. ADS-B-Providerfehler von „keine Flugzeuge“ trennen

Neue Rückgabeform:

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class AircraftFetchResult:
    ok: bool
    aircraft: list[dict[str, Any]]
    error_kind: str | None = None
    error_detail: str | None = None
```

Providerfunktion:

```python
def fetch_adsb_aircraft(
    config: dict[str, Any],
    error_log: ErrorLog | None = None,
) -> AircraftFetchResult:
    try:
        payload = http_get_json(build_adsb_url(config))
    except urllib.error.HTTPError as exc:
        return AircraftFetchResult(
            ok=False,
            aircraft=[],
            error_kind=f"http_{exc.code}",
        )
    except (urllib.error.URLError, TimeoutError) as exc:
        return AircraftFetchResult(
            ok=False,
            aircraft=[],
            error_kind="network",
            error_detail=str(getattr(exc, "reason", exc)),
        )

    aircraft = payload.get("ac") or payload.get("aircraft") or []
    if not isinstance(aircraft, list):
        return AircraftFetchResult(
            ok=False,
            aircraft=[],
            error_kind="invalid_payload",
        )
    return AircraftFetchResult(ok=True, aircraft=aircraft)
```

`run_once()` darf bei Fehler keine Detection mit leerer Liste durchführen:

```python
fetch_result = fetch_adsb_aircraft(config, error_log)
if not fetch_result.ok:
    log(f"POLL adsb.lol fehlgeschlagen: {fetch_result.error_kind}")
    return previous_icaos

return process_detection(
    config,
    store,
    fetch_result.aircraft,
    previous_icaos,
    opensky,
)
```

Falls `previous_icaos is None`, soll ein fehlgeschlagener Initial-Poll weiterhin
`None` zurückgeben. Dies verhindert, dass ein Fehler als erfolgreich
initialisierter leerer Luftraum gilt.

Regressionstest:

```python
def test_adsb_error_does_not_finalize_active_flight():
    store = {
        "active": {"abc123": make_active_overflight("abc123")},
        "candidates": {},
        "completed": [],
        "pending_verification": [],
    }
    previous = {"abc123"}

    result = run_once_with_fetch_result(
        AircraftFetchResult(ok=False, aircraft=[], error_kind="timeout"),
        store=store,
        previous_icaos=previous,
    )

    assert result == previous
    assert "abc123" in store["active"]
    assert store["completed"] == []
```

Separater Test mit `ok=True, aircraft=[]` muss den normalen Miss-/Exit-Pfad
ausführen.

### 6. Archivpfad migrieren (Persistenzabsicherung bereits umgesetzt)

Die folgenden Samples dokumentieren den ursprünglichen Lösungsansatz. Die
atomare Schreibfunktion, der SHA-256-Fingerprint und die Fehler-/Wiederanlauf-
Tests sind inzwischen produktionsseitig umgesetzt. **Nicht ungeprüft erneut
implementieren.** Offen ist nur die kontrollierte Pfadmigration.

Home Assistants `.storage` nicht als AppDaemon-Datenpfad auswählen:

```python
def _resolve_archive_path(self) -> Path:
    configured = str(self.args.get("archive_path") or "").strip()
    if configured:
        return Path(configured)
    return self.install_dir / "data" / f"{self.storage_basename}.json"
```

Atomare JSON-Funktion:

```python
import os
import tempfile


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(
        payload,
        indent=2,
        ensure_ascii=False,
        sort_keys=True,
    ) + "\n"

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
```

Dirty-State im Wrapper:

```python
def _archive_fingerprint(self) -> str:
    completed = self.runner.store.get("completed", [])
    return json.dumps(completed, sort_keys=True, separators=(",", ":"))


def _persist_archive_if_changed(self) -> None:
    current = self._archive_fingerprint()
    if current == self._last_archive_fingerprint:
        return
    self.engine.save_ha_storage(
        self.archive_path,
        list(self.runner.store.get("completed", [])),
    )
    self._last_archive_fingerprint = current
```

Für große Datenmengen besser einen Hash statt des vollständigen Strings
speichern. Noch besser ist ein explizites Dirty-Flag an allen mutierenden
Stellen. Wichtig: Fingerprint erst nach erfolgreichem Write aktualisieren.

Tests:

```python
def test_unchanged_archive_is_not_rewritten(...):
    app._persist_archive_if_changed()
    app._persist_archive_if_changed()
    assert save_mock.call_count == 1


def test_atomic_write_survives_replace_failure(...):
    # os.replace wirft; vorhandene Zieldatei muss unverändert und parsebar sein.
```

### 7. Faire Enrichment-Queue mit persistentem Retry

Bei jedem Versuch:

```python
def schedule_next_enrichment(
    overflight: dict[str, Any],
    config: dict[str, Any],
    *,
    now: datetime,
) -> None:
    attempts = int(overflight.get("enrichment_attempts") or 0)
    base_minutes = max(
        1,
        int(enrichment_settings(config)["retry_after_minutes"]),
    )
    delay_minutes = min(base_minutes * (2 ** max(0, attempts - 1)), 24 * 60)
    overflight["next_enrichment_at"] = (
        now + timedelta(minutes=delay_minutes)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
```

Fälligkeit:

```python
def enrichment_is_due(
    overflight: dict[str, Any],
    *,
    now: datetime,
) -> bool:
    raw = overflight.get("next_enrichment_at")
    if not raw:
        return True
    return parse_iso(str(raw)) <= now
```

Queue-Auswahl:

```python
def enrichment_sort_key(
    overflight: dict[str, Any],
) -> tuple[float, float, int]:
    due_raw = overflight.get("next_enrichment_at")
    created_raw = (
        overflight.get("overflight_end")
        or overflight.get("overflight_start")
    )
    due_ts = parse_iso(str(due_raw)).timestamp() if due_raw else 0.0
    created_ts = parse_iso(str(created_raw)).timestamp() if created_raw else 0.0
    attempts = int(overflight.get("enrichment_attempts") or 0)
    return (due_ts, created_ts, attempts)
```

Nur fällige Kandidaten sortieren. Kein negativer Timestamp; ältere Datensätze
sollen bei gleicher Fälligkeit zuerst kommen.

Terminaler Zustand:

```python
if attempts >= max_attempts:
    overflight["enrichment_status"] = "failed"
    overflight["enrichment_error"] = error_kind
    overflight["next_enrichment_at"] = None
```

Tests benötigen eine feste Uhr und prüfen:

- alter Job vor neuem Job;
- neue Jobs lassen alten Job nicht verhungern;
- kein Versuch vor Fälligkeit;
- Backoff bleibt nach Neustart erhalten;
- Max-Attempts führt genau einmal in `failed`.

### 8. Provider-Backoff und Circuit Breaker

Minimaler Providerzustand:

```python
@dataclass
class ProviderState:
    consecutive_failures: int = 0
    retry_at: float = 0.0
    circuit_open: bool = False
    last_error: str | None = None
```

Backoff:

```python
def compute_backoff_seconds(
    failures: int,
    *,
    retry_after: int | None = None,
    base: int = 30,
    maximum: int = 30 * 60,
) -> float:
    if retry_after is not None:
        return float(max(1, min(retry_after, maximum)))
    exponential = min(maximum, base * (2 ** max(0, failures - 1)))
    jitter = random.uniform(0.8, 1.2)
    return exponential * jitter
```

HTTP 429:

```python
retry_header = exc.headers.get("Retry-After")
retry_after = int(retry_header) if retry_header and retry_header.isdigit() else None
state.consecutive_failures += 1
state.retry_at = time.time() + compute_backoff_seconds(
    state.consecutive_failures,
    retry_after=retry_after,
)
```

DNS, TLS, Timeout und HTTP 5xx müssen denselben Providerzustand aktualisieren.
HTTP 4xx außer 408/420/429 sind normalerweise terminal für diesen Request und
sollen nicht blind wiederholt werden.

Vor jedem Request:

```python
if time.time() < state.retry_at:
    raise ProviderBackoffActive(state.retry_at)
```

Nach Erfolg:

```python
state.consecutive_failures = 0
state.retry_at = 0.0
state.circuit_open = False
state.last_error = None
```

Keine `sleep()`-Aufrufe im AppDaemon-Callback verwenden. Der nächste erlaubte
Zeitpunkt wird gespeichert und bei späteren Polls geprüft.

### 9. Config-Schema und Startvalidierung

Minimal ohne zusätzliche Bibliothek:

```python
def require_number(
    config: dict[str, Any],
    path: tuple[str, ...],
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    current: Any = config
    for key in path:
        if not isinstance(current, dict) or key not in current:
            raise ValueError(f"missing config field: {'.'.join(path)}")
        current = current[key]
    if not isinstance(current, (int, float)) or isinstance(current, bool):
        raise ValueError(f"expected number: {'.'.join(path)}")
    value = float(current)
    if minimum is not None and value < minimum:
        raise ValueError(f"value below minimum: {'.'.join(path)}")
    if maximum is not None and value > maximum:
        raise ValueError(f"value above maximum: {'.'.join(path)}")
    return value
```

Startvalidator:

```python
def validate_config(config: dict[str, Any]) -> None:
    require_number(config, ("location", "latitude"), minimum=-90, maximum=90)
    require_number(config, ("location", "longitude"), minimum=-180, maximum=180)
    require_number(config, ("detection", "radius_km"), minimum=0.1)
    require_number(
        config,
        ("detection", "poll_interval_seconds"),
        minimum=5,
    )

    email_cfg = config.get("email") or {}
    if email_cfg.get("enabled") and not email_cfg.get("kill_switch_entity"):
        raise ValueError(
            "email.kill_switch_entity is required when email.enabled is true"
        )
```

Im Runner:

```python
self.config = load_config(config_path)
validate_config(self.config)
```

Dies muss vor `run_every()` und vor externen Requests geschehen. Fehlermeldungen
dürfen keine Config-Werte enthalten, nur Feldpfade und Regel.

### 10. Empfohlene Teststruktur

```text
tests/
├── conftest.py
├── test_adsb_failure_semantics.py
├── test_archive_persistence.py
├── test_config_validation.py
├── test_email_policy.py
├── test_email_status.py
├── test_enrichment_queue.py
├── test_installer.sh
└── test_provider_backoff.py
```

Minimale Reihenfolge pro Finding:

1. Regressionstest schreiben.
2. Test ausführen und erwartetes Fehlschlagen dokumentieren.
3. Kleinsten isolierten Fix implementieren.
4. Betroffenen Test und komplette Suite ausführen.
5. Keine Config- oder Deployment-Änderung im selben Commit.
6. Review gegen Abnahmekriterien aus dem Finding.
7. Erst danach separaten Staging-Deploy vorbereiten.

### 11. Commit- und Rollback-Schnitt

Empfohlene getrennte Commits:

```text
test: reproduce broken installer and mail kill switch
fix: make legacy installer path opt-in
fix: enforce central email policy
test: distinguish ADS-B failure from empty result
fix: preserve active flights during provider outages
test: cover atomic archive persistence
fix: persist archive only when dirty
test: cover enrichment fairness and provider backoff
fix: schedule fair enrichment retries
chore: add config validation and CI
```

Nicht mehrere P0/P1-Fixes in einen großen Commit mischen. Jeder Fix muss einzeln
revertierbar sein. Ein Rollback darf niemals private Config oder Laufzeitdaten
überschreiben.

## Gegenüber dem vorigen Review verbessert

- Der Installer besitzt Vorprüfung, Check, Dry-Run, Staging, Rollback und
  Release-Metadaten.
- Der E-Mail-Kill-Switch arbeitet fail-closed und ist als Health-Sensor sichtbar.
- Die lokalen Regressionstests decken Mail-Policy, ADS-B-Semantik,
  JSON-/SQLite-Archivpersistenz und Installer ab.
- Einzige Code-Quelle: `appdaemon/` (Root-`apps/`-Mirror entfernt `260804.05`).
- Permanente Doku-Dubletten unter `docs/` und `git-docs/` wurden entfernt.
- GitHub: `apographon/overflight-monitor`; `.cursor/` lokal/gitignored;
  persönliche Site-Dateien gitignored + `test_no_pii`.
- Diese Datei ist die einzige verbindliche Aufgabenliste; operative
  Deployment-Schritte stehen ausschließlich in `installation-appdaemon.md`.

## Empfohlene Reihenfolge

1. Aktuellen Stand durch den zweiten Agent prüfen und zunächst mit
   `long_term_storage.enabled=false` nach `installation-appdaemon.md`
   installieren und beobachten.
2. Reale Snapshot-Pfade, Home-Assistant-Backup zur Synology und Restore
   nachweisen; erst danach SQLite separat im Parallelbetrieb aktivieren.
3. Git-Worktree ist `apographon/overflight-monitor` (`main`); Releases weiter
   über `DEPLOYED_VERSION` / README-Tabelle.
4. Vollständige YAML-Validierung des Installers beheben.
5. Deployment-Evidenz auswerten und Feedback-/Dashboard-Istzustand erfassen.
6. Config-Validierung als eigenständiges, datenmodellneutrales Paket umsetzen.
7. Restart-Zustände sowie Skalierung von JSON-Persistenz und Dashboardscans
   lösen.
8. ~~Detection-Miss-Toleranz~~ (`260810.02` erledigt); Enrichment und
   Provider-Backoff weiter stabilisieren; optional `seen`/`seen_pos`.
9. Wetter, Feedback und Versandstatus schrittweise mit anonymisierten
   Bestandsdaten befüllen.
10. Push-Entscheidung (bereits: gestrichen), CI und Source-/Runtime-Trennung
    abschließen.

## Deployment-Validierung

Der Deploy-Agent ergänzt pro Release genau einen Unterabschnitt
`### Deployment-Validierung – <RELEASE_ID>` in diesem Abschnitt. Das
verbindliche Todo-Schema, die Prioritäten, Monitoring-Zeitfenster und
Evidenzstruktur stehen ausschließlich in `installation-appdaemon.md`.

### Deployment-Validierung – 260814.01

Der Code- und Dashboard-Deploy wurde am 14.08.2026 gemaess
`installation-appdaemon.md` ausgefuehrt. Release-Sensor, Zielhashes,
Site-Konfiguration, Archivintegritaet, Storage-Dashboard und 15-Minuten-Startlog
sind unter `ha-diagnostics/deployment_validation/260814.01/` belegt. Der im
Smoke-Test gefundene Dashboard-Fehler fuer leere Statistikwochen wurde vor
Abschluss behoben, mit 209 Tests und direkten HA-Jinja-Renderings abgenommen
und erneut per Dashboard-API deployt.

- [ ] **[P1] Poll-Laufzeit unter das Intervall und die AppDaemon-Warnschwelle bringen**
  - **Status:** offen
  - **Beobachtet:** Im 15-Minuten-Smoke-Test waren 62 von 62 ADS-B-Polls
    erfolgreich und die AppDaemon-Queue blieb bei 0. Gleichzeitig meldete
    AppDaemon fuer alle 62 Poll-Callbacks `Excessive time spent`; gemessene
    Laufzeiten lagen wiederholt bei etwa 12 bis 16 Sekunden und damit teils
    ueber dem konfigurierten 15-Sekunden-Pollintervall.
  - **Erwartet:** Ein regulaerer Poll bleibt reproduzierbar unter 10 Sekunden,
    baut auch bei Providerlatenz keine Callback-Queue auf und behaelt die
    dokumentierte 15-Sekunden-Abdeckung bei.
  - **Reproduktion:** AppDaemon mit Archivbestand von mindestens 9.600
    Datensaetzen starten, 15 Minuten Supervisor-Log sichern und
    `Excessive time`, `Queue size` sowie Poll-Abdeckung zaehlen. Keine
    Mail-Helper aktivieren.
  - **Evidenz:**
    `ha-diagnostics/deployment_validation/260814.01/appdaemon_startup_15m.log`,
    `entity_states.json` und `deployment_summary.md`.
  - **Auswirkung:** Steigt Provider- oder Archivlatenz weiter, koennen Polls
    hintereinander geraten; dann werden Flugpositionen verspaetet verarbeitet
    und Korridor-/Exit-Entscheidungen zeitlich ungenau.
  - **Vorgeschlagene Änderung:** Poll-Profiling nach ADS-B-Abruf,
    Routen-Enrichment, Archiv-/Statistikarbeit und HA-State-Publikation
    aufteilen. Bereits offene Skalierungsarbeit unter
    `P1 – Polling und Archiv-Änderungserkennung skalieren nicht für Langzeitdaten`
    damit zusammenfuehren; keine blinde Erhoehung des Pollintervalls.
  - **Abnahme:** Mindestens 100 aufeinanderfolgende Polls mit gleicher oder
    groesserer Archivmenge, 0 `Excessive time`, 0 Queue-Warnungen,
    0 ausgefallene Polls und keine geaenderte fachliche Flug-/Mailentscheidung.

- [ ] **[P2] Beobachtungsfenster T+1h und T+24h nachziehen**
  - **Status:** offen, noch nicht faellig
  - **Beobachtet:** Das 15-Minuten-Gate ist bestanden. Das 1h-Fenster ist ab
    14.08.2026 17:35:45 CEST, das 24h-Fenster ab 15.08.2026 16:35:45 CEST
    vollstaendig auswertbar.
  - **Erwartet:** Beide Zeitfenster werden aus der tatsaechlichen
    AppDaemon-Logquelle gesichert und gegen Polling, Queue, Providerfehler,
    Archivintegritaet, Sensoren und Kommunikationsschutz geprueft.
  - **Reproduktion:** Zu den genannten Zeitpunkten die in
    `installation-appdaemon.md` definierten Beobachtungslogs exportieren und
    Archiv-/Entity-Metadaten erneut read-only erheben.
  - **Evidenz:**
    `ha-diagnostics/deployment_validation/260814.01/manifest.json`.
  - **Auswirkung:** Langfristige Rueckstau-, Provider- oder Archivprobleme sind
    durch den 15-Minuten-Smoke-Test allein nicht ausgeschlossen.
  - **Vorgeschlagene Änderung:** Reine DevOps-Nachpruefung; keine Code- oder
    Configaenderung ohne neues Finding.
  - **Abnahme:** Beide Dateien sind mit realen Zeitfenstern vorhanden, Archiv
    hat keine verlorenen IDs, Polling bleibt aktuell, Queue bleibt 0 und der
    Guard wechselt nicht unerwartet auf `external_allow`.

### Deployment-Validierung – 2026-07-28-workspace-sync

- [ ] **[P0] Tatsächlich laufenden Codepfad und Kommunikationsschutz klären**
  - **Status:** blockiert
  - **Beobachtet:** `entity_states.json` zeigt bis 23:09 Uhr aktualisierte
    15-Sekunden-Polls und einen um 23:06 Uhr publizierten Flug. Gleichzeitig
    erklärt `deployment_summary.md`, AppDaemon sei nach dem Deployment noch
    nicht neu gestartet worden. Der vorhandene Helper
    `input_boolean.overflight_monitor_e_mail_aktiv` steht auf `on`;
    `sensor.overflight_monitor_email_guard` ist `not_found`. Der deployte
    Wrapper würde den Guard vor jedem Poll publizieren. Im Workspace
    existieren außerdem zwei App-Konfigurationen mit unterschiedlichen
    Laufzeitpfaden: `/config/appdaemon/apps/overflight_monitor` und der
    Legacy-Pfad `/config/apps/overflight_monitor`.
  - **Erwartet:** Genau eine App-Instanz läuft aus dem deployten Releasepfad.
    Ihr Startlog nennt Wrapper-, Projekt- und Enginepfad. Der Guard existiert
    und zeigt bei ausgeschaltetem Kill-Switch `blocked/internal`.
  - **Sofortmaßnahme:** E-Mail-Kill-Switch auf `off` setzen, External-
    Communication ebenfalls `off` lassen und keinen E-Mail-Smoke-Test
    auslösen. SQLite bleibt deaktiviert.
  - **Reproduktion:** Tatsächlichen AppDaemon-Apps-Pfad aus der laufenden
    AppDaemon-Konfiguration lesen. AppDaemon kontrolliert neu starten und das
    rohe Startlog ab fünf Minuten vor Start sichern. Nach
    `OVERFLIGHT_INIT`, `Source:`, `install_dir=`, `project_dir=` und
    `engine_dir=` suchen. Danach Entity-Zustände erneut erheben.
  - **Evidenz:**
    `ha-diagnostics/deployment_validation/2026-07-28-workspace-sync/entity_states.json`,
    `deployment_summary.md` und die beiden lokalen `apps.yaml`.
  - **Auswirkung:** Ohne geklärten Pfad kann ein alter Codezustand weiterlaufen,
    während ein anderer Pfad erfolgreich installiert wurde. Sicherheits-,
    Archiv- und Dashboardaussagen wären dann dem falschen Release zugeordnet.
  - **Vorgeschlagene Änderung:** Noch keine Codeänderung. Zuerst aktive
    AppDaemon-Quelle bestimmen und genau einen kanonischen Laufzeitpfad
    festlegen. Erst danach Legacy-Pfad kontrolliert stilllegen.
  - **Abnahme:** Startlog zeigt ausschließlich den freigegebenen Pfad,
    `DEPLOYED_VERSION` stimmt, `email_guard=blocked`,
    `delivery_mode=internal`, Kill-Switch und External-Helper sind `off`.

- [ ] **[P1] Nachvollziehbare Betriebsansicht im Dashboard bereitstellen**
  - **Status:** Dashboard-Altlasten bereinigt (29.07.2026); Live-Abnahme und
    Smoke-Test weiter offen
  - **Beobachtet:** Die Anwendung wird im Dashboard als laufend angezeigt,
    weitere Betriebsabläufe sind dort inzwischen weitgehend nachvollziehbar.
    Das Dashboard liegt unter `dashboard/overflight-monitor.yaml` lokal vor:
    syntaktisch gültiges YAML mit einer `Live`-View. `dashboard_smoke_test.md`
    enthält weiterhin nur `noch_nicht_faellig` und keinen echten Test der
    sichtbaren Karten.
  - **Entity-Abgleich:** Das Dashboard referenziert kanonisch
    `sensor.overflight_monitor_*` plus Kommunikations-Helper. Live-Prüfung
    29.07.2026: keine `sensor.<legacy>_*`-Entities in HA vorhanden.
  - **Konkrete Abweichungen:**
    - ~~`sensor.<legacy>_email_log` / `sensor.<legacy>_last_feedback`~~
      **erledigt 29.07.2026 / nachgezogen 04.08.2026:** tote Legacy-`sensor`/`button`--
      Dashboard-Referenzen entfernt. Kachel „E-Mails heute“ → Mail-Status aus
      `email_guard`; E-Mail-Log-Sektion erklärt Datei-Protokoll
      `data/emails.log` (kein HA-E-Mail-Log-Sensor). Feedback-Status:
      `sensor.overflight_monitor_last_feedback` ist im Dashboard unter dem
      Melde-Button sichtbar (`260804.09`). Alarmliste weiter über
      `sensor.overflight_monitor_last_alert`.
    - ~~Feedback-Schaltfläche unter Legacy-Entity~~ **erledigt:** kanonisch
      `input_button.overflight_monitor_hat_gestort` (Dashboard, Example-`apps.yaml`,
      Wrapper-Default); Guard-Test `tests/test_entity_naming.py`.
    - Release-ID, ADS-B-Providerstatus, Archivwrite-Status und SQLite-Zustand
      sind im Dashboard zwar als Diagnosebereich vorgesehen, aber live noch
      nicht vollständig durch die vorhandene Laufzeitevidenz abgesichert.
  - **Erwartet:** Eine eigene Betriebsansicht zeigt ohne Logzugriff mindestens
    Poll-Aktualität, aktive und heute abgeschlossene Flüge, letzten Überflug,
    Kandidaten/Pending, Korridor/Trend, Kommunikationsschutz und aktive
    Kartenpositionen.
  - **Vorhandene Entities:** Zuerst read-only Existenz, Zustand und Attribute
    folgender Entities erfassen:
    - `sensor.overflight_monitor_active`
    - `sensor.overflight_monitor_last_run`
    - `sensor.overflight_monitor_completed`
    - `sensor.overflight_monitor_last_overflight`
    - `sensor.overflight_monitor_corridor`
    - `sensor.overflight_monitor_trend`
    - `sensor.overflight_monitor_last_alert`
    - `sensor.overflight_monitor_email_guard`
    - `sensor.overflight_monitor_flight`
    - `device_tracker.overflight_monitor_01` bis `_16`
  - **Dashboard-Zielbild:**
    1. Kopfzeile mit Betriebsstatus, letztem Poll und Alter des letzten Polls;
    2. Kennzahlen für aktiv, heute abgeschlossen, Kandidaten und Pending;
    3. letzter Überflug mit Zeit, Route, Höhe und Distanz;
    4. heutiger Korridor und 7-/30-Tage-Trend;
    5. Karte mit ausschließlich aktiven Flug-Slots;
    6. Sicherheitszeile mit Mail-Kill-Switch, External-Communication und
       `email_guard`;
    7. Diagnosekarte für Release, ADS-B-Status, Archivstatus und SQLite-Status.
  - **Fehlende Health-Daten im Code:** Eigene, direkt darstellbare Zustände für
    deployte Release-ID, letzten ADS-B-Erfolg/Fehler, letzten erfolgreichen
    Archivwrite, Archivfehler und SQLite-Modus existieren noch nicht. Diese
    Lücke nicht durch fragile Log-Scraping-Karten kaschieren, sondern als
    kleines separates Codepaket spezifizieren.
  - **Vorgeschlagene Änderung:** Zuerst den bestehenden Dashboard-Modus und die
    noch fehlenden Entity-Zustände nach dem bereits dokumentierten read-only
    Dashboard-Auftrag sichern. Danach `dashboard/overflight-monitor.yaml` in einem
    getrennten Paket korrigieren und mit den expliziten Installerparametern in
    Staging bringen. Keine direkte Änderung von `.storage`.
  - **Lokal umgesetzt am 28.07.2026:**
    - Versionsanzeige über `sensor.overflight_monitor_version` ergänzt und aus
      `DEPLOYED_VERSION` publiziert;
    - Kommunikationsschutz mit Mail-Kill-Switch, Dry-Run, External-Helper und
      Guard dargestellt;
    - Letzter Überflug, Korridor, Trend, Betriebsstatus und Diagnosekarten
      lokal ergänzt;
    - Map-Slots auf `device_tracker.overflight_monitor_01` bis `_16`
      korrigiert und ohne deprecated `device_tracker.see` nur noch per
      `set_state` gepflegt;
    - Mail-Sicherheitsblock mit
      `input_boolean.overflight_monitor_e_mail_aktiv` und
      `input_boolean.overflight_monitor_external_communication_helper`
      ergänzt;
    - `sensor.overflight_monitor_email_guard` als sichtbares Badge ergänzt;
    - Feedbackbutton auf allen Interaktionen deaktiviert und fachlich als
      `Noch nicht freigegeben` gekennzeichnet;
    - syntaktische YAML-Prüfung, UTF-8-/NUL-Prüfung, Referenzprüfung und
      Installer-Dry-Run erfolgreich.
  - **Nachgezogen am 29.07.2026:**
    - Phantom-Refs `sensor.<legacy>_email_log` und
      `sensor.<legacy>_last_feedback` aus `dashboard/overflight-monitor.yaml` entfernt;
    - Badge „E-Mail“ entfernt; Heute-Kachel zeigt Mail-Status aus
      `sensor.overflight_monitor_email_guard`;
    - E-Mail-Log-Sektion ohne Phantom-Sensor, Hinweis auf `data/emails.log`;
    - Legacy-Button (alte Entity) entfernt/umbenannt
      (siehe Abweichungen oben).
  - **Evidenz:** Installer:
    `ha-diagnostics/deployment_validation/2026-07-28-workspace-sync/installer_install.log`;
    Dashboard: `dashboard/overflight-monitor.yaml`; Zustände:
    `ha-diagnostics/deployment_validation/2026-07-28-workspace-sync/entity_states.json`.
  - **Auswirkung:** Der Prozess kann technisch laufen, aber Providerstillstand,
    veraltete Polls, Archivprobleme und falsch gesetzte Kommunikationsschalter
    bleiben für den Nutzer unsichtbar.
  - **Abnahme:** `dashboard_smoke_test.md` belegt alle sieben Bereiche,
    keine fehlende Entity, Poll-Alter aktualisiert sich, inaktive Map-Slots
    bleiben unsichtbar, externe Kommunikation wird nie fälschlich als
    freigegeben dargestellt.

- [ ] **[P1] Laufzeitvalidierung des installierten Releases nachholen**
  - **Status:** blockiert
  - **Beobachtet:** Installer-Check, Dry-Run und Installation sind erfolgreich.
    Die Dateien `appdaemon_startup_15m.log`,
    `appdaemon_observation_1h.log` und `appdaemon_observation_24h.log`
    enthalten nur Platzhalter `noch_nicht_faellig`, keine Logzeilen.
    `archive_integrity.json` enthält keine Messwerte. Entity-Zustände sind
    vorhanden, widersprechen aber der Aussage „AppDaemon nicht neu gestartet“.
  - **Erwartet:** Gate 2 bis Gate 6 aus `installation-appdaemon.md` sind mit
    aktuellem AppDaemon-/Overflight-Log, Entity-Zuständen und
    Archivmetadaten nachvollziehbar belegt.
  - **Reproduktion:** Vor dem Start E-Mail-Kill-Switch und External-Helper auf
    `off`, Dry-Run auf `true` sowie
    `long_term_storage.enabled=false` bestätigen. AppDaemon starten und die
    dokumentierten Beobachtungsfenster vollständig exportieren.
  - **Evidenz:** `ha-diagnostics/deployment_validation/2026-07-28-workspace-sync/`
  - **Auswirkung:** Installation ist bewiesen, Startfähigkeit, Polling,
    Archivschutz und Kommunikationsschutz des Releases aber noch nicht.
  - **Vorgeschlagene Änderung:** Keine Codeänderung. Fehlende Laufzeit-Evidenz
    exakt nach „Konkrete Anleitung zur Log-Prüfung und Sicherung“ in
    `installation-appdaemon.md` aus den tatsächlich konfigurierten
    AppDaemon-/Add-on-Logs bereitstellen.
  - **Abnahme:** Alle Pflichtdateien sind vorhanden oder im Manifest begründet;
    15 Minuten ohne Import-, Config-, Permission- oder Traceback-Fehler,
    reguläre Polls, SQLite deaktiviert und E-Mail-Guard `blocked/internal`.

- [ ] **[P2] Evidenzpaket auf Release und Projekt begrenzen**
  - **Status:** offen
  - **Beobachtet:** `log-errors-and-fixes.md` beschreibt ältere
    Home-Assistant-Logs vom 14.03.2026 zu Luftdaten, Sonos, DWD, Anker und
    weiteren fachfremden Integrationen. Es enthält keinen aktuellen
    Overflight-Startnachweis und behauptet eine nicht zu diesem Deployment
    gehörende Configänderung. `manifest.json`, `deployment_summary.md` und
    `commands_and_exit_codes.txt` fehlen.
  - **Erwartet:** Das Evidenzpaket enthält ausschließlich das aktuelle
    Release-Zeitfenster und kennzeichnet fehlende Daten im Manifest.
  - **Reproduktion:** Dateien und Zeitstempel im genannten Evidenzordner
    auflisten und gegen die Pflichtstruktur aus `installation-appdaemon.md`
    vergleichen.
  - **Evidenz:** `ha-diagnostics/deployment_validation/2026-07-28-workspace-sync/log-errors-and-fixes.md`
  - **Auswirkung:** Fachfremde Altlogs können zu falscher Release-Freigabe oder
    unnötigen Änderungen außerhalb des Overflight-Projekts führen.
  - **Vorgeschlagene Änderung:** Datei als fachfremd markieren oder aus dem
    Release-Evidenzpaket entfernen; keine der dort genannten Änderungen als
    Teil dieses Deployments werten.
  - **Abnahme:** Manifest ordnet jede Evidenz eindeutig Release, Zeitraum,
    Quelle und Verfügbarkeit zu; keine fachfremde Configänderung.

## Review 2026-07-31 – `email.altitude_policy` (7k immer / 7–9k Stichprobe / max 4/h)

**Scope:** `prepare_slot_email`, Höhen-Tier-Helfer, Quotenzähler, Wrapper
`_attach_slot_email_pick` / Mail-Button, `config.site.json`, Tests
`tests/test_altitude_email_policy.py`. Live-Version
`2026-07-31-altitude-policy`.

**Sollverhalten:**
- `< 7000 ft` → Auto-Mail immer (keine Stunden-/Slot-Quote)
- `7000–9000 ft` inkl. → Stichprobe, max. 4/Stunde, max. 1 je 15-Min-Fenster
- `> 9000 ft` → kein Auto-Mail (`altitude_high`)

### P1 – Mail-Button unterliegt der Höhen-Policy

- [x] **Manuelle Meldung darf nicht an `altitude_high` / Stichproben-Skip
  scheitern.**
  - **Status:** erledigt 2026-07-31
  - **Umsetzung:** `prepare_slot_email(..., enforce_disposition=False)` und
    Wrapper `_send_email_for_overflight` setzt
    `enforce_disposition=(origin == "Auto-Mail")` explizit. Button wählt nur
    noch Slot-Text/Ton, ohne `rule_never` / Stunden-Quote / `altitude_high`.
  - **Tests:** `test_button_bypasses_never`,
    `test_button_bypasses_legacy_altitude_high`.

### P1 – Legacy-Submitted ohne `email_altitude_tier` belasten Mid-Band-Quote

- [x] **Quote nur echte Stichproben-Mails der neuen Policy zählen.**
  - **Status:** erledigt 2026-07-31
  - **Umsetzung:** `_sample_band_mail` zählt ausschließlich
    `email_disposition` / `email_altitude_tier == "sample"` — kein
    Altitude-Inference-Fallback mehr für Legacy-`submitted`.
  - **Tests:** `test_legacy_submitted_without_tier_ignored_by_hour_quota`.

### P2 – Stunden-Quote an Überflugzeit, nicht an Sendezeit

- [x] **Dokumentieren oder an `email_due_at` / `email_sent_at` koppeln.**
  - **Status `260804.07`:** bewusst belassen und in [email-texte.md](./email-texte.md)
    dokumentiert (Quote = Ereignis-Stunde, nicht Wanduhr-Versand).

### P2 – `slots_disabled` umgeht die Höhen-Policy komplett

- [x] **Altitude-/Rule-Disposition auch ohne Daypart-Slots durchsetzen.**
  - **Status `260804.06`:** Behoben — Presence + Disposition laufen vor dem
    Early-Return `slots_disabled`. `rule_never` greift auch bei `slots=[]`.
  - Tests: `test_empty_slots_still_enforces_rule_never`,
    `test_empty_slots_always_may_send_without_template`.

### P2 – Doppelter Aufrufpfad Auto-Mail (`process_emails` + `_attach_slot_email_pick`)

- [ ] **Sticky `email_pick` verhindert zweite Quotenprüfung im Deliver.**
  - **Beobachtet:** `process_emails` ruft `prepare_slot_email` +
    `apply_email_pick` auf; `_deliver_auto_email` →
    `_send_email_for_overflight` → `_attach_slot_email_pick` bricht ab, sobald
    `email_pick` schon gesetzt ist (`return None`), ohne Quote erneut zu
    prüfen.
  - **Auswirkung:** Im Normalfall ok (ein Flug). Bei parallelen Deliverys
    oder späterem Refactor riskant; Logik ist schwer nachvollziehbar.
  - **Vorgeschlagene Änderung:** Entweder nur einmal entscheiden (Deliver
    ohne erneutes Pick), oder Pick erst nach erfolgreicher finaler
    Quotenreservierung setzen. Ideal: atomare Reservierung im Store.

### P2 – Fehlgeschlagener Versand hinterlässt `email_altitude_tier`

- [x] **Bei Deliver-Fail Tier und Pick gemeinsam zurückrollen.**
  - **Beobachtet:** Bei `ok=False` wird nur `email_pick` entfernt;
    `email_altitude_tier` bleibt gesetzt, `email_sent` bleibt False.
  - **Auswirkung:** Derzeit zählt der Zähler nur `email_sent` + Erfolg —
    funktional meist harmlos. Verwirrende Archivzustände und falsche
    Auswertung, falls Zähllogik später nur auf Tier prüft.
  - **Vorgeschlagene Änderung:** Bei Fail auch
    `overflight.pop("email_altitude_tier", None)`.

### P2 – Keine Validierung `always_below_ft` vs. `sample_max_ft`

- [x] **Misconfig abfangen, wenn Always-Schwelle ≥ Sample-Max.**
  - **Status `260804.07`:** `altitude_policy_settings` hebt `sample_max_ft`
    auf `always_below_ft` an und loggt eine Warnung.
  - **Tests:** `test_misconfig_always_above_sample_max_is_clamped`.

### P3 – `closest_altitude_ft` nur `int`, Floats → `no_altitude`

- [x] **Float-Höhen wie übrige Engine als Zahl akzeptieren.**
  - **Status:** bereits `isinstance(alt, (int, float))` + `int(alt)`;
    Regressionstest `test_float_altitude_is_classified` (`260804.07`).

### P3 – Default-`probability` 0.5 vs. Site 1.0

- [x] **Default angleichen, wenn Policy ohne `probability` aktiviert wird.**
  - **Status:** Default ist `1.0` in `sample_quota_settings`;
    Test `test_probability_defaults_to_one` (`260804.07`).

### P3 – Bereits mit `slot_quota` markierte Low-Flüge werden nicht nachgeholt

- [x] **Kein Backfill für `<7000` mit Status `slot_quota`.**
  - **Status `260804.07`:** bewusst kein Backfill (Mail-Flut-Risiko);
    Cutover kommuniziert — Altflüge bleiben `nicht gemeldet · Slot-Quote`.

### Abgedeckt / positiv geprüft

- Always-Band umgeht Stunden- und Distribute-Quote (Test vorhanden).
- Mid-Band: max. 1 je 15-Min-Fenster und max. 4/h (Tests).
- `>9000` → `altitude_high` (Test).
- Skip-Labels `zu hoch` / `Stunden-Quote` / `Stunden-Verteilung` angebunden.
- Legacy-Slot-Quota-Pfad bleibt aktiv, wenn `altitude_policy` aus ist
  (`tests/test_email_slots.py` grün).
- Same-Cycle: `process_emails` markiert nach Deliver vor dem nächsten
  Kandidaten → zweite Mid-Band-Mail im gleichen Bucket wird unterdrückt,
  sofern Deliver erfolgreich war.
- Höhen in Archiv-Stichprobe durchgängig `int`.

### Testlücken

- ~~Kein Test: Mail-Button vs. `altitude_high`.~~ (erledigt)
- ~~Kein Test: Legacy-Submitted ohne Tier vs. Stunden-Quote.~~ (erledigt)
- ~~Kein Test: Deliver-Fail und zurückbleibendes `email_altitude_tier`.~~ (erledigt `260804.06`)
- ~~Kein Test: `slots=[]` umgeht Disposition.~~ (behoben + Tests `260804.06`)
- Optional: mehrere due Sample-Flüge in einem `process_emails`-Lauf.

## Update 2026-07-31 – Regel-`email_action` ersetzt reine Höhen-Policy

**Umgesetzt lokal (+ Deploy `2026-07-31-rule-email-actions`):**
- Site-Regeln mit `email_action`: loud near/low → `always`; corridor +
  very close (7000–10000 ft) → `sample`; large (`altitude_ft_gt` 8000) →
  `never`.
- Priorität bei Mehrfach-Treffer: **always > never > sample**.
- Sample weiter: max. 4/h, 15-Min-Verteilung (`email.sampling`).
- Tonalität: `random_tone: true` (Zufall über Slot-Texte + Legacy-Templates).
- Mail-Button: `enforce_disposition=False` → keine Auto-Skips.
- Legacy-Quote-Kontamination: nur noch explizites `email_disposition=sample`
  zählt.
- Deliver-Fail räumt `email_altitude_tier` / `email_disposition` mit auf.

**Annahme Very close:** `>` als Untergrenze (7000–10000 ft), nicht Cruise.
Falls anders gemeint, Schwellen nachziehen.
