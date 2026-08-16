# Installation und Deployment

Stand: 16.08.2026 (`260816.01` live; Extern bis kontrollierter Testmail `off`)

Dieses Dokument ist die einzige operative Anleitung für Build, Transport,
Installation und Rollback. Findings und offene Weiterentwicklungen stehen in
`implementation-audit-todo.md`.

## DevOps-Prozessmodell

Dieser Abschnitt beschreibt den grundsätzlich verbindlichen Release- und
Deployment-Prozess. Releases dürfen die Phasen nicht zusammenziehen oder
überspringen. Die konkrete read-only Vorbereitung eines Releases ist in
[`deployment-vorbereitung-handover.md`](deployment-vorbereitung-handover.md)
beschrieben.

### 1. Änderung und Review

1. Änderungen ausschließlich im Repository entwickeln; produktive Site-Dateien,
   Secrets, Archive und Runtime-Daten nicht in den Source-Bestand übernehmen.
2. Scope und betroffene Laufzeitdateien dokumentieren.
3. Neue oder geänderte Fehlerpfade mit deterministischen Regressionstests
   absichern.
4. Review-Findings vor der Release-Vorbereitung schließen oder ausdrücklich als
   akzeptierten Restpunkt dokumentieren.
5. In dieser Phase erfolgen kein Zugriff auf produktive Zustände, kein
   Serviceaufruf und kein Deployment.

### 2. Build und lokaler Qualitätsnachweis

1. Vollständige Testsuite, Syntaxprüfung, Installer-Check und
   `git diff --check` ausführen.
2. Installer-Quellen auf Vollständigkeit prüfen. Wrapper, Engine, Zusatzmodule,
   Basis-/Example-Konfigurationen und Versionsdatei müssen aus demselben Stand
   stammen.
3. Das Release bei irgendeinem Fehler blockieren; Teilmengen grüner Tests sind
   kein Release-Nachweis.
4. Testanzahl, Befehle, Exit-Codes und bekannte Einschränkungen dokumentieren.

### 3. Read-only Deployment-Preflight

1. Source- und Zielstand lesen, ohne den HA-Host zu verändern.
2. Neue, noch nicht verwendete Release-ID im Format `YYMMDD.NN` bestimmen.
3. Manifest und SHA-256 der zu installierenden Dateien erstellen.
4. Zielpfade, vorhandene Release-ID, Archivmetadaten und zu erhaltende lokale
   Dateien prüfen.
5. Kommunikationsschutz und Storage-Modus read-only prüfen.
6. Installer ausschließlich mit `--dry-run` und den späteren endgültigen
   Parametern ausführen.
7. Ergebnis als `DEPLOYMENT_BEREIT` oder `DEPLOYMENT_BLOCKIERT` dokumentieren.

Ein Dirty-Worktree ist kein automatisch freigegebenes Release. Jede deployte
Datei muss im Manifest enthalten und dieser konkrete Stand ausdrücklich
freigegeben sein. Ein separater Release-Commit ist für Nachvollziehbarkeit und
Rollback vorzuziehen.

### 4. Freigabe

Vor dem ersten produktiven Schreibzugriff müssen Benutzer beziehungsweise
Release-Verantwortlicher explizit freigeben:

- Release-ID und Manifest;
- Zielsystem und Zielpfade;
- Backup- und Rollback-Plan;
- Kommunikationsschutz;
- Dashboard-Entscheidung;
- bekannte Restpunkte.

Die Freigabe des Code-Deployments ist keine Freigabe für externe E-Mails,
SQLite-Cutover, Dashboard-Umbauten oder andere unabhängige Betriebsänderungen.

### 5. Backup und kontrollierte Installation

1. AppDaemon kontrolliert stoppen.
2. Externes Backup der vorhandenen App, lokalen Konfiguration, `apps.yaml` und
   des kanonischen Archivs erstellen.
3. Backup-Vollständigkeit und Prüfsummen bestätigen.
4. Schutzschalter unmittelbar vor dem Ziel-Write erneut prüfen.
5. Installer mit exakt denselben Parametern wie im akzeptierten Dry-Run
   ausführen.
6. Nur Exit-Code `0` als erfolgreiche Installation behandeln.
7. Installierte Release-ID und Dateihashes gegen das freigegebene Manifest
   prüfen.

Der Installer verändert kein Storage-Mode-Dashboard. YAML-Dashboards werden nur
mit expliziter Quelle und explizitem Ziel als Teil desselben Rollback-Verbunds
installiert.

### 6. Start und Smoke-Test

1. AppDaemon erst nach erfolgreicher Installation und Hashprüfung starten.
2. Mindestens 15 Minuten beobachten: Start, Imports, Polling, Providerfehler,
   Entitäten, Archivintegrität und Kommunikationsschutz.
3. Ein Providerfehler darf keine aktiven Flüge abschließen.
4. `long_term_storage.enabled=false` und das Ausbleiben einer neuen
   SQLite-Datei bestätigen, solange kein separater Cutover freigegeben wurde.
5. Dashboard nur read-only prüfen; fehlende Entities oder YAML-Fehler sind
   Releasefehler.

### 7. Kommunikations- und Funktionstests

Ein interner Mailtest benötigt eine eigene Freigabe nach bestandenem
Code-Smoke-Test. Externe Kommunikation bleibt dabei gesperrt. Ein externer
SMTP-/Notify-Test benötigt eine weitere ausdrückliche Freigabe und einen vorher
abgenommenen Empfänger-/Headervertrag.

Keine Smoke-Test-Freigabe darf automatisch einen Helper umschalten oder einen
Notify-Service auslösen.

### 8. Beobachtung und Abschluss

1. Nach dem Smoke-Test bis T+60 Minuten engmaschig beobachten.
2. Bis T+6 Stunden mindestens stündlich prüfen.
3. Nach T+24 Stunden Archivintegrität, Polling, Fehlerstatus, Sensoren und
   Kommunikationsschutz abschließend bewerten.
4. Evidenzpaket und endgültige Entscheidung dokumentieren.
5. Erst dann das Release als betrieblich abgeschlossen kennzeichnen.

### 9. Rollback

Bei Startunfähigkeit, Datenkorruption, unerwarteter Kommunikation,
abweichenden Hashes oder Installer-Exit `6`/`7` gilt:

1. AppDaemon gestoppt lassen beziehungsweise kontrolliert stoppen.
2. Keine weiteren Installationsversuche auf einem gemischten Zielstand
   durchführen.
3. Vorherige App-Version aus dem geprüften externen Backup wiederherstellen.
4. Lokale Site-Konfiguration und Archiv nur aus ihren eigenen geprüften Backups
   wiederherstellen; niemals durch Repo-Beispiele ersetzen.
5. Wiederhergestellte Version, Hashes und Archivintegrität read-only prüfen.
6. Ursache dokumentieren und für einen neuen Versuch eine neue Release-ID
   verwenden.

### 10. Verantwortlichkeiten und Nachweise

| Rolle | Verantwortung |
| --- | --- |
| Coding Agent | Implementierung, Tests, Manifest und nachvollziehbare Übergabe |
| Review | Scope, Datenintegrität, Kommunikations- und Rollback-Risiken prüfen |
| Deployment-Agent | Gates strikt ausführen, keine stillen Scope-Erweiterungen |
| Benutzer/Release-Verantwortlicher | Schreibzugriff, Neustart und unabhängige Betriebsfreigaben autorisieren |

Für jedes Deployment bleiben mindestens erhalten:

- Release-ID und Zeitstempel;
- Source- und Zielmanifest mit SHA-256;
- Test-, Check- und Dry-Run-Ergebnisse;
- Backup-Nachweis;
- Installer- und Smoke-Test-Ergebnis;
- redigierte Schutzprüfung ohne Secrets oder Empfängeradressen;
- Rollback-Entscheidung und offene Restpunkte.

## Aktuelles Stop-Gate

**Die SQLite-Aktivierung ist gesperrt, nicht der unabhängige Build-Check.**
Die 90-Tage-Löschung ist behoben. Der erste kontrollierte Code-Start erfolgt
mit `long_term_storage.enabled=false`. SQLite darf erst in einem separaten
Schritt aktiviert werden, nachdem das Home-Assistant-Backup zur Synology und
ein Restore des konsistenten Snapshots nachgewiesen sind. JSON bleibt bis zu
einer späteren ausdrücklichen Cutover-Entscheidung die verbindliche Quelle.

## Wiederanlauf nach fehlgeschlagenem Deployment vom 28.07.2026

Der fehlgeschlagene Lauf endete mit Exit-Code 7, weil das frühere Tempfile
`.__init__.py.*` auf dem Apple-/SMB-Volume abgewiesen wurde und derselbe
Mechanismus den Rollback blockierte. AppDaemon bleibt deshalb gestoppt, bis der
folgende Wiederanlauf vollständig erfolgreich ist.

1. Vor dem Fehler erstelltes externes Backup lokalisieren und nicht
   überschreiben.
2. Das korrigierte vollständige `appdaemon/`-Paket erneut auf den Host
   übertragen. Nicht nur `install.sh` einzeln austauschen.
3. Neue Release-ID vergeben; die fehlgeschlagene Release-ID nicht
   wiederverwenden.
4. `--check` und danach `--dry-run` mit den endgültigen Parametern ausführen.
5. Installation ausführen. Der korrigierte Installer verwendet
   `.overflight-tmp.<basename>.*` und damit kein reserviertes `._`-Muster.
6. Nur bei Exit-Code 0 prüfen, dass Wrapper, `__init__.py`, Engine,
   `email_audit.py`, `long_term_storage.py` und `DEPLOYED_VERSION` aus
   derselben Release stammen.
7. Bei erneutem Fehler AppDaemon gestoppt lassen. Weil der vorherige
   Installer-Rollback bereits fehlgeschlagen war, im Zweifel das externe
   Backup von vor dem ersten Fehlversuch verwenden, nicht den gemischten
   Zielstand als gute Rückfallversion.
8. Erst danach mit Gate 4 und weiterhin
`long_term_storage.enabled=false` starten.

Der korrigierte Wiederanlauf für Release `260728.01` (früher
`2026-07-28-workspace-sync`) ist laut gesichertem Installer-Log erfolgreich
abgeschlossen. Die Installation ist damit abgenommen; AppDaemon-Start und
Monitoring sind weiterhin separat nach Gate 2 bis Gate 6 nachzuweisen.

Release-IDs: Format `YYMMDD.NN` (siehe README „Releases“). Historische
Diagnose-Ordner können noch alte Slug-Namen tragen.

## Deployment-Weg

Das freigegebene `appdaemon/`-Verzeichnis wird als versioniertes Paket per File
Share oder SCP auf den Home-Assistant-Host übertragen. Dort wird
`install.sh` lokal ausgeführt.

Für die aktuelle Home-Assistant-App gilt dabei verbindlich:

- Host-/SMB-Ziel: `/Volumes/addon_configs/a0d7b954_appdaemon`;
- Container-Config-Root: `/config`;
- App-Pfad im Container: `/config/apps/overflight_monitor`;
- App-Pfad auf dem gemounteten Host:
  `/Volumes/addon_configs/a0d7b954_appdaemon/apps/overflight_monitor`.

Die alten Spiegel `/Volumes/config/apps` und `/Volumes/config/appdaemon` sind
keine Deployment-Ziele. `apps.yaml` muss `project_dir`, `app_dir` und `config`
unter `/config/apps/overflight_monitor` referenzieren.

**Offener P1-Pfadvertrag (`IA-001`, Stand `260815.06`):** AppDaemon lädt bei
`app_dir=/config/apps` die App-Definition aus `apps/apps.yaml`. Der Installer
und die bisherige lokale Vorlage behandeln dagegen noch die Root-Datei
`apps.yaml`. Auf dem Live-System existieren beide Dateien; die aktive
`apps/apps.yaml` enthält noch alte Fach-Overrides. Bis IA-001 umgesetzt und
getestet ist, muss jeder Preflight beide Dateien getrennt prüfen und sichern.
Ein weiteres Deployment darf die bereinigte Root-Datei nicht als Beweis für
die tatsächlich aktive Konfiguration werten.

Der **beabsichtigte Vertrag** seit `260815.03` lautet: Die aktive `apps.yaml`
enthält ausschließlich AppDaemon-Wiring, Notify-Services und Secrets. Polling,
Pfade, Helper-Entities, Präsenz und alle weiteren fachlichen Parameter stehen
in `config.base.json` plus lokaler `config.site.json`; siehe
[config-reference.md](./config-reference.md). Alte `apps.yaml`-Overrides
versteht der Wrapper nur noch zur Abwärtskompatibilität. Produktiv ist dieser
Vertrag wegen IA-001 noch nicht vollständig durchgesetzt.

MCP ist nicht Teil des Deployment-Wegs. Der Installer funktioniert damit ohne
Codex, ohne verbundenen Home-Assistant-Zugriff und ohne Git auf dem Zielsystem.
Er startet oder stoppt AppDaemon nicht selbst.

## Build-Prüfung

Im Projekt-Root:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
bash -n appdaemon/install.sh
bash appdaemon/install.sh --check \
  --dest /Volumes/addon_configs/a0d7b954_appdaemon
```

`--check` prüft Argumente, Pflichtquellen, Python-Syntax und Beispiel-JSON
read-only. Das Ziel wird nicht angelegt oder verändert.

## Dry-Run

Nach dem Transport auf dem Home-Assistant-Host:

```bash
bash appdaemon/install.sh \
  --dry-run \
  --dest /Volumes/addon_configs/a0d7b954_appdaemon \
  --release-id RELEASE_ID
```

Der Dry-Run zeigt die geplanten Dateien, schreibt aber nichts.

## Dashboard

Das produktive Overflight-Dashboard verwendet Storage-Mode. Deshalb werden
bei produktiven Installationen **keine** `--dashboard-source`- oder
`--dashboard-target`-Parameter verwendet; Änderungen erfolgen über die
Home-Assistant-Storage-API und werden parallel im lokalen Dashboard-Mirror
nachgezogen.

Der Installer besitzt weiterhin einen generischen YAML-Artefaktpfad für
Test-/Sonderziele. Dieser prüft aktuell nur Pfad, Dateiendung, UTF-8,
Nicht-Leere und NUL-Bytes, aber noch keine YAML-Syntax oder Dashboard-Struktur
(`IA-009`). Er ist daher kein ausreichendes Freigabegate für ein produktives
Dashboard.

Ein ausschließlich lokales Testbeispiel mit gemeinsamem Config-Root:

```bash
bash install.sh \
  --dry-run \
  --dest /tmp/overflight-config/appdaemon \
  --release-id RELEASE_ID \
  --dashboard-source ../dashboard/overflight-monitor.yaml \
  --dashboard-target /tmp/overflight-config/lovelace/overflight_monitor.yaml
```

Nach erfolgreichem Dry-Run werden dieselben Dashboard-Parameter beim
Installationslauf verwendet. Eine relative Quelle wird relativ zum Verzeichnis
von `install.sh` aufgelöst. Das Ziel muss absolut, unterhalb des Config-Roots
und eine `.yaml`- oder `.yml`-Datei sein.

Das Dashboard wird:

- read-only auf vorhandene, nicht leere UTF-8-Daten geprüft;
- in das Installer-Staging kopiert und bytegleich verglichen;
- bei bestehendem Ziel separat gesichert;
- atomar je Datei aktiviert;
- bei jedem späteren Aktivierungsfehler zusammen mit dem Code zurückgerollt.

Wichtig:

- Erst die Dashboard-Analyse aus `implementation-audit-todo.md` (Anhang /
  historische Evidenz) abschließen.
- Das anonymisierte Diagnose-Export nicht deployen. Aus der Analyse muss ein
  separat geprüftes Ziel-Dashboard als Build-Artefakt entstehen; es darf keine
  Secrets oder personenbezogenen Inhalte enthalten.
- Storage-Mode-Dashboards nicht direkt unter `.storage` schreiben. Für sie muss
  zuerst ein freigegebener YAML-/Include-Deployment-Weg festgelegt werden.
- Aktuelles Overflight-Monitor-Dashboard: Storage-Mode unter URL-Pfad `overflight-monitor`
  (Sidebar-Titel: Overflight Monitor). Repo-Spiegel: `dashboard/overflight-monitor.yaml`.
  E-Mail-Protokoll: Subview `/overflight-monitor/email-log` via Sensor
  `sensor.overflight_monitor_email_log`. Feedback-Button:
  `input_button.overflight_monitor_hat_gestort` (nie die alte Legacy-Entity —
  Guard `tests/test_entity_naming.py`).
  Updates laufen über den
  Home-Assistant-Dashboard-API-Weg (nicht über `--dashboard-target` auf
  `.storage`). Der Installer-Dashboard-Pfad bleibt für YAML-Mode-Ziele.

- Ohne beide Dashboard-Parameter bleibt das bestehende Dashboard unverändert.

## Produktive Installation

Voraussetzungen:

- AppDaemon ist kontrolliert gestoppt;
- ein externes Backup des bisherigen App-Verzeichnisses ist vorhanden;
- der Build ist grün;
- die Release-ID ist bekannt;
- für den ersten Start ist `email.enabled=false`;
- für den ersten Start ist `long_term_storage.enabled=false`;
- der Freigabe-Schalter („E-Mail aktiv“ / `kill_switch_entity`) steht auf
  `off` (Versand gesperrt; Versand braucht später explizit `on`);
- `email.dry_run.enabled=true`;
- `email.dry_run.to` enthält ausschließlich `observer@example.com`
  (bzw. die lokale interne Testadresse aus `config.site.json`);
- `email.dry_run.bcc` ist leer;
- der Helper aus `email.external_communication_entity` beziehungsweise
  `email_external_communication_entity` ist ein `input_boolean` und steht auf
  `off`.

Hinweis zur Semantik: Der Schalter heißt intern oft „Kill-Switch“, in der UI
**Master (Kill Switch)** unter **eMail Notifier**. **`on` = Versand erlaubt**,
`off` = gesperrt. Daneben: **Extern (Externe eMails)** und **Intern (BCC)** —
Intern allein sendet die Test/Protokollkopie mit Betreff `Nur Intern:`;
bei Extern+Intern zusätzlich BCC `[Protokoll Extern]`. Details und Matrix:
[email-texte.md](./email-texte.md).

Solange die externe Kommunikation nicht ausdrücklich freigegeben ist, darf der
External-Communication-Helper weder während noch nach dem Deployment auf `on`
gesetzt werden. Mit nur Intern (Extern `off`) bleiben Behördenempfänger
unberührt.

Installation über den gemounteten App-Config-Pfad:

```bash
bash appdaemon/install.sh \
  --dest /Volumes/addon_configs/a0d7b954_appdaemon \
  --release-id RELEASE_ID
```

Wenn ein freigegebenes YAML-Dashboard Teil desselben Releases ist, werden die
beiden im vorherigen Abschnitt geprüften Dashboard-Parameter unverändert
ergänzt.

Der Installer:

1. validiert das Paket vor dem ersten Ziel-Write;
2. erstellt Staging und Code-Backup auf demselben Dateisystem;
3. ersetzt Wrapper, Engine, SQLite-Modul, `__init__.py`,
   `DEPLOYED_VERSION` und generische Basis-/Example-Dateien atomar;
4. erhält bestehende `config.site.json`, `email_texts.site.json`,
   Legacy-`config.json`, Root-`apps.yaml` und `data/`; bis IA-001 muss die
   aktive `apps/apps.yaml` separat gesichert und geprüft werden;
5. seedet **niemals** Example-Dateien still als Produktiv-Site
   (`config.json` / `config.site.json` / `email_texts.site.json`);
6. legt `apps.yaml` nur bei einer Erstinstallation aus dem generischen
   Beispiel an;
7. stellt bei einem Aktivierungsfehler den vorherigen Codezustand wieder her;
8. nimmt ein explizites YAML-Dashboard in denselben Rollback-Verbund auf;
9. liefert eindeutige Exit-Codes.

Danach AppDaemon manuell starten und prüfen:

- `sensor.overflight_monitor_site` ist `ok` (sonst ADS-B gesperrt);
- `sensor.overflight_monitor_active` ist verfügbar;
- `sensor.overflight_monitor_email_guard` ist bei deaktivierter Mail oder
  Switch `off` im Zustand `blocked`;
- dessen Attribut `delivery_mode` ist bei vollständig gesperrtem Master
  `none`; erst bei freigegebenem Master und ausschließlich aktivem
  Intern-Kanal ist es `internal`;
- `external_policy_code` ist nicht `external_allow`;
- normale Alerts erzeugen keine Beschwerde-Mail;
- AppDaemon meldet keine Import- oder Configfehler;
- Startlog bestätigt `SQLite-Langzeitarchiv: deaktiviert`;
- `DEPLOYED_VERSION` enthält die erwartete Release-ID.

## Verbindlicher Deployment-Ablauf

Der Deploy-Agent arbeitet die folgenden Gates in Reihenfolge ab. Bei einem
Fehler nicht zum nächsten Gate gehen.

### Gate 1 – Release und Backup

1. Release-ID und SHA-256 des transportierten Pakets dokumentieren.
2. Die vollständigen lokalen Tests und `install.sh --check` ausführen; Anzahl
   und Ergebnis dokumentieren.
3. AppDaemon kontrolliert stoppen.
4. Externes Backup von Code, `config.json`, Root-`apps.yaml`, aktiver
   `apps/apps.yaml`, Archiv und optionalem Dashboard erstellen.
5. Vorherige `DEPLOYED_VERSION`, Archivgröße, Archiv-SHA-256 und Anzahl
   abgeschlossener Flüge erfassen. Keine Archiv-Rohdaten zurückkopieren.

Abbruch: Testfehler, unvollständiges Backup, unbekannte Release-ID oder nicht
parsebares Ausgangsarchiv.

### Gate 2 – Kommunikationsschutz

Vor jedem Ziel-Write prüfen und im Evidenzpaket nur als Ergebnis
`bestanden/fehlgeschlagen` dokumentieren:

1. Kill-Switch `off`;
2. External-Communication-Helper `off`;
3. `email.dry_run.enabled=true`;
4. effektives internes Ziel exakt die lokale Dry-Run-Adresse
   (Beispiel: `observer@example.com`);
5. keine weitere Adresse in Dry-Run-`to` oder Dry-Run-`bcc`;
6. der verwendete SMTP-/Notify-Dienst akzeptiert
   die Dry-Run-Adresse als Empfänger (moderne SMTP-Notify-Entity via
   `notify.send_message` + `entity_id`);
7. SMTP-`sender_name` im Home-Assistant-Config-Entry entspricht dem gewünschten
   sichtbaren Absendernamen (From/Reply-To); AppDaemon-`from_name` allein setzt
   diesen Header nicht.

Keine komplette produktive Config und keine E-Mail-Adresse außer dem internen
Testziel in Logs oder Evidenz kopieren.

### Gate 3 – Dry-Run und Installation

1. Installer mit endgültigen Parametern und `--dry-run` ausführen.
2. Zielpfade, Dashboard-Entscheidung und Release-ID prüfen.
3. Installation mit exakt denselben Parametern ohne `--dry-run` ausführen.
4. Exit-Code `0`, `DEPLOYED_VERSION` und erhaltene lokale Dateien prüfen.
5. Bei Exit-Code `6` oder `7` nach dem Abschnitt „Rollback“ abbrechen.

### Gate 4 – Start und 15-Minuten-Smoke-Test

AppDaemon starten und für 15 Minuten prüfen:

- genau ein erfolgreicher Start des Overflight Monitor;
- keine Import-, Syntax-, Config-, Permission- oder Traceback-Fehler;
- regelmäßige Polls im konfigurierten Intervall;
- ADS-B-Erfolg oder sauber klassifizierter Providerfehler;
- Providerfehler erzeugt keinen künstlichen Flugabschluss;
- alle erwarteten Sensoren sind verfügbar;
- E-Mail-Guard ist zunächst `blocked`, `delivery_mode=none`; erst der separate
  interne E-Mail-Smoke in Gate 5 darf den Master kurz freigeben und
  `delivery_mode=internal` herstellen;
- Archiv ist weiterhin parsebar; ohne Datenänderung bleibt dessen SHA-256
  unverändert;
- Dashboard lädt ohne fehlende Entities oder YAML-Fehler;
- Startlog bestätigt weiterhin, dass SQLite deaktiviert ist; es wurde keine
  neue `.sqlite`-Datei angelegt.

### Gate 5 – Ein interner E-Mail-Smoke-Test

Erst nach bestandenem Gate 4:

1. External-Communication-Helper nochmals auf `off` prüfen.
2. `email.dry_run.enabled=true` nochmals prüfen.
3. Freigabe-Schalter „E-Mail aktiv“ kurz auf `on` setzen.
4. Genau einen manuellen, eindeutig erkennbaren Test auslösen
   **oder** einen neuen Alarm-Flug mit abgelaufener Delay-Zeit abwarten
   (Auto-Mail-Pfad im Poll; Präsenz `home_only` beachten).
5. Prüfen, dass der Serviceaufruf `notify.overflight_monitor_intern`
   trifft und die Logs `delivery_mode=internal` sowie den internen
   Empfänger zeigen (kein Behörden-`to`).
6. Eingang bei der internen Testadresse und Nichtzustellung an externe Empfänger
   bestätigen.
7. Freigabe-Schalter „E-Mail aktiv“ nach dem Test wieder auf `off` setzen, sofern kein
   dauerhafter interner Auto-Betrieb gewünscht ist.

Jede externe Zustellung ist ein P0 und führt zu sofortigem Stopp und Rollback
des Mailbetriebs.

### Gate 6 – Beobachtung nach Freigabe

- **T+15 bis T+60 Minuten:** Logs alle 15 Minuten prüfen.
- **T+1 bis T+6 Stunden:** mindestens stündlich prüfen.
- **T+24 Stunden:** Abschlussprüfung mit Archivintegrität, Polling,
  Providerfehlern, Sensorverfügbarkeit und E-Mail-Guard.

Während der gesamten Beobachtung bleiben External-Communication-Helper `off`
und Dry-Run `true`. Externe Kommunikation wird in diesem Release nicht
freigegeben.

## Separate Aktivierung des SQLite-Langzeitarchivs

Dieser Abschnitt ist ein eigener Änderungsschritt nach vollständig bestandenem
Code-Deployment und darf nicht mit dessen Erststart kombiniert werden.

Voraussetzungen:

1. Der tatsächliche Projektpfad und damit die aufgelösten Pfade
   `data/overflights.sqlite` und
   `data/backup/overflights-snapshot.sqlite` sind dokumentiert.
2. Es ist nachgewiesen, dass mindestens der Snapshot-Pfad Bestandteil des
   Home-Assistant-Backups ist, das zur Synology übertragen wird.
3. Ein aktuelles Backup der unveränderten JSON-/HA-Storage-Quelle ist
   vorhanden; SHA-256, Anzahl und vollständige ID-Menge wurden intern erfasst.
4. E-Mail-Kill-Switch und External-Communication-Helper stehen auf `off`.

Aktivierung:

1. AppDaemon kontrolliert stoppen.
2. In der lokalen `config.json` ausschließlich
   `long_term_storage.enabled` auf `true` setzen; Pfade und
   `snapshot_interval_hours` vorher explizit prüfen.
3. AppDaemon starten. Bei fehlender Datenbank wird zunächst eine temporäre
   SQLite-Datei erstellt, geprüft und erst danach atomar aktiviert.
4. Das Startlog muss `SQLite-Langzeitarchiv bereit` mit erwarteter Anzahl und
   Snapshotpfad zeigen. Traceback, Permissionfehler oder abweichende Anzahl
   führen zum Stopp; JSON bleibt unverändert.
5. Auf Datenbank und Snapshot jeweils `PRAGMA integrity_check` ausführen.
   Anzahl, minimale/maximale Zeit und anonymisierte bekannte Test-IDs mit der
   Quelle vergleichen. Keine Rohdatensätze in die Evidenz kopieren.
6. Einen zweiten AppDaemon-Neustart ausführen. Der Import muss idempotent sein,
   die Anzahl darf nicht sinken und es dürfen keine doppelten `flight_id`
   entstehen.
7. Ein Home-Assistant-Backup zur Synology erzeugen. Dieses Backup in ein
   temporäres, nicht produktives Ziel restoren und den enthaltenen Snapshot
   erneut mit `integrity_check`, Anzahl und bekannten IDs prüfen.
8. Erst nach erfolgreichem Restore bleibt der Schalter auf `true`. Bei einem
   Fehler AppDaemon stoppen, Schalter auf `false` setzen und mit JSON
   weiterarbeiten. JSON-Quelle, SQLite-Datei und Snapshot nicht löschen oder
   umbenennen.

Dies ist Parallelbetrieb, kein Cutover: Der vorhandene JSON-/HA-Storage-Pfad
wird weiterhin zuerst geschrieben. Ein SQLite-Synchronisationsfehler wird
protokolliert und darf nicht durch Löschen oder Kürzen der JSON-Quelle
„repariert“ werden.

Sofort abbrechen beziehungsweise AppDaemon stoppen bei:

- unerwarteter externer E-Mail;
- wiederholten Tracebacks oder Neustartschleife;
- nicht parsebarem oder verkleinertem Archiv ohne fachliche Erklärung;
- aktiven Flügen, die zeitgleich mit Providerfehlern abgeschlossen werden;
- deutlich schneller als Poll- oder Datenänderungsrate wachsenden Archivwrites;
- falscher Release-ID oder fehlgeschlagenem Rollback.

## Rückgabe an den Review-Agent

Der Deploy-Agent legt ausschließlich anonymisierte Evidenz unter folgendem
Pfad im Projekt ab:

```text
ha-diagnostics/deployment_validation/<RELEASE_ID>/
├── manifest.json
├── deployment_summary.md
├── commands_and_exit_codes.txt
├── installer_check.log
├── installer_dry_run.log
├── installer_install.log
├── appdaemon_startup_15m.log
├── appdaemon_observation_1h.log
├── appdaemon_observation_24h.log
├── overflight_errors.log
├── home_assistant_overflight_15m.log
├── entity_states.json
├── archive_integrity.json
├── long_term_archive_integrity.json
├── synology_restore_test.md
├── email_smoke_test.md
└── dashboard_smoke_test.md
```

## Log-Checkliste für den DevOps-Agenten

Nach jedem Deploy, Neustart oder auf ausdrückliche Nachfrage sind diese
Dateien zuerst zu sichern und dann zu prüfen:

- `installer_check.log`
- `installer_dry_run.log`
- `installer_install.log`
- `deployment_summary.md`
- `commands_and_exit_codes.txt`
- `appdaemon_startup_15m.log`
- `appdaemon_observation_1h.log`
- `appdaemon_observation_24h.log`
- `overflight_errors.log`
- `home_assistant_overflight_15m.log`
- `entity_states.json`
- `archive_integrity.json`
- `long_term_archive_integrity.json`
- `synology_restore_test.md`
- `email_smoke_test.md`
- `dashboard_smoke_test.md`

Die Dateien gehören immer in
`ha-diagnostics/deployment_validation/<RELEASE_ID>/`.
Wenn ein Zeitfenster noch nicht abgelaufen ist, wird die Datei nicht
gefälscht oder leer angelegt, sondern im Manifest als `noch_nicht_faellig`
dokumentiert.

Prüfregeln:

- `OVERFLIGHT_INIT` muss im Startlog erscheinen.
- `Source:` muss auf den tatsächlich deployten App-Pfad zeigen.
- `DEPLOYED_VERSION` muss im Start- oder Deployment-Kontext sichtbar sein.
- `sensor.overflight_monitor_version` muss im State-Export vorhanden sein.
- `sensor.overflight_monitor_email_guard` muss `blocked` oder mindestens
  nachvollziehbar begründet sein.
- `delivery_mode` darf nie stillschweigend auf `external` springen.
- `external_policy_code` darf nur bei expliziter Freigabe `external_allow`
  sein.
- Keine unerwarteten `Traceback`, `ImportError`, `SyntaxError`,
  `Permission denied`, Neustartschleifen oder `external_allow` ohne
  Freigabe.
- Providerfehler dürfen aktive Flüge nicht wie leeren Himmel abschließen.
- Archivanzahl, Status und SHA-256 müssen zu den exportierten Evidenzen
  passen.

## Konkrete Anleitung zur Log-Prüfung und Sicherung

### 1. Zeitfenster und Release eindeutig festhalten

Vor dem Start in `deployment_summary.md` dokumentieren:

```text
Release-ID:
DEPLOYED_VERSION:
AppDaemon-Start lokal:
AppDaemon-Start UTC:
Zeitzone:
Ende 15-Minuten-Fenster:
Ende 1-Stunden-Fenster:
Ende 24-Stunden-Fenster:
long_term_storage.enabled:
E-Mail aktiv (Freigabe-Schalter):
External-Communication-Helper:
Dry-Run:
```

Die Logauszüge beginnen jeweils fünf Minuten vor dem AppDaemon-Start. Keine
alten Logzeilen ohne Zeitbezug in das Releasepaket mischen.

### 2. Tatsächliche Logquellen zuerst ermitteln

Keine Pfade raten. In `manifest.json` für jede Quelle dokumentieren:

- Art der Quelle: AppDaemon-Add-on-Log, konfigurierte Logdatei,
  Home-Assistant-Core-Log oder `paths.error_log`;
- aufgelöster Hostpfad oder UI-Quelle in anonymisierter Form;
- erster und letzter enthaltener Zeitstempel;
- Exportmethode;
- SHA-256 der gesicherten Datei.

Wenn AppDaemon als Home-Assistant-Add-on läuft, den Logexport aus der
tatsächlichen Add-on-Logansicht verwenden. Wenn eine Datei konfiguriert ist,
genau diese Datei verwenden. Für `overflight_errors.log` den effektiven Pfad
aus `paths.error_log` auflösen und nur das relevante Zeitfenster exportieren.

### 3. Startlog für 15 Minuten sichern

`appdaemon_startup_15m.log` enthält den vollständigen AppDaemon-/Overflight-
Zeitraum von fünf Minuten vor Start bis mindestens 15 Minuten danach.

Folgende Muster müssen gesucht und mit Zeitstempel im Log vorhanden sein:

```text
OVERFLIGHT_INIT
Source:
Overflight Monitor gestartet
SQLite-Langzeitarchiv: deaktiviert
POLL
```

Der Start gilt nur als bestanden, wenn:

- `OVERFLIGHT_INIT` genau zum erwarteten Release-Start erscheint;
- Wrapper- und Enginepfad auf das deployte Paket
  `…/apps/overflight_monitor` unter dem AppDaemon-Dest zeigen
  (Repo-Quelle: `appdaemon/apps/overflight_monitor/`);
- der Start eine plausible Anzahl geladener Flüge nennt;
- `SQLite-Langzeitarchiv: deaktiviert` erscheint;
- mehrere Poll-Zyklen im konfigurierten Abstand sichtbar sind;
- ein ADS-B-Providerfehler sauber klassifiziert wird und keine
  Neustartschleife auslöst.

Nach folgenden kritischen Mustern case-insensitive suchen:

```text
Traceback
initialize failed
ImportError
SyntaxError
Permission denied
Config
Archiv speichern fehlgeschlagen
SQLite-Langzeitarchiv synchronisieren fehlgeschlagen
Rollback
external_allow
```

Jeder Treffer wird mit fünf Zeilen davor und danach geprüft. Ein Treffer ist
nicht automatisch ein Fehler, muss aber in `deployment_summary.md` erklärt
werden. Traceback, Import-/Syntaxfehler, Permissionfehler, Neustartschleife
oder unerwartetes `external_allow` blockieren die Freigabe.

### 4. Beobachtungslogs sichern

- `appdaemon_observation_1h.log`: Zeitraum T+15 bis mindestens T+60 Minuten.
- `appdaemon_observation_24h.log`: Zeitraum T+1 Stunde bis T+24 Stunden.

In beiden Dateien prüfen:

- Polls laufen ungefähr im konfigurierten Intervall weiter;
- keine wiederholten Tracebacks oder App-Neustarts;
- Providerfehler und erfolgreiche Antworten sind unterscheidbar;
- Providerfehler schließen keine aktiven Flüge künstlich ab;
- Archivfehler wiederholen sich nicht;
- Anzahl abgeschlossener Flüge sinkt niemals;
- keine externe E-Mail-Freigabe und kein unerwarteter Mail-Serviceaufruf;
- SQLite bleibt beim ersten Release deaktiviert.

Wenn ein Zeitfenster noch nicht abgelaufen ist, Datei nicht leer anlegen.
Stattdessen im Manifest `availability: "noch_nicht_faellig"` mit geplantem
Zeitpunkt dokumentieren.

### 5. Overflight-Fehlerlog sichern

`overflight_errors.log` enthält ausschließlich das relevante Zeitfenster aus
dem tatsächlich aufgelösten `paths.error_log`. Prüfen auf:

```text
Unerwarteter Fehler im Poll-Zyklus
adsb.lol
OpenSky
Archiv
SQLite
E-Mail
Traceback
```

Eine unveränderte oder leere Quelldatei wird im Manifest als
`nicht_angefallen` dokumentiert. Keine künstliche leere Datei erzeugen.

### 6. Home-Assistant-Core-Log begrenzen

`home_assistant_overflight_15m.log` enthält nur das Startfenster und nur Zeilen
mit Bezug zu:

```text
overflight_monitor
appdaemon
sensor.overflight_monitor
input_boolean.*email*
notify
```

Allgemeine Fehler anderer Integrationen wie Luftdaten, Sonos, Drucker, DWD,
Anker oder Nabu Casa gehören nicht in dieses Releasepaket. Gibt es keine
relevante Core-Logzeile, im Manifest `nicht_angefallen` dokumentieren; keine
leere `home-assistant.log.fault` als Nachweis verwenden.

### 7. Entity-Zustände sichern

`entity_states.json` wird nach 15 Minuten und nochmals nach 60 Minuten
read-only erhoben. Je Entity nur Zustand, Zeitpunkt und nicht sensible
Guard-/Health-Attribute speichern:

```text
sensor.overflight_monitor_active
sensor.overflight_monitor_last_run
sensor.overflight_monitor_completed
sensor.overflight_monitor_last_alert
sensor.overflight_monitor_email_guard
Mail-Kill-Switch
External-Communication-Helper
```

Abnahme:

- `active` und `last_run` sind verfügbar und aktuell;
- `completed` ist numerisch und nicht kleiner als vor dem Deployment;
- E-Mail-Guard ist `blocked`;
- `delivery_mode` ist `internal`;
- `external_policy_code` ist nicht `external_allow`;
- beide Kommunikations-Helper stehen auf `off`.

Keine Empfängerlisten, Nachrichtentexte, Koordinaten oder vollständigen
Flugkennungen exportieren.

### 8. Archivintegrität dokumentieren

`archive_integrity.json` enthält keine Flugdaten, sondern:

```json
{
  "checked_at": "ISO-8601",
  "source_type": "ha_storage | json",
  "parseable_before": true,
  "parseable_after_15m": true,
  "parseable_after_1h": true,
  "sha256_before": "HASH",
  "sha256_after_15m": "HASH",
  "sha256_after_1h": "HASH",
  "size_before": 0,
  "size_after_15m": 0,
  "size_after_1h": 0,
  "completed_before": 0,
  "completed_after_15m": 0,
  "completed_after_1h": 0,
  "unique_ids_before": 0,
  "unique_ids_after_1h": 0,
  "minimum_timestamp_before": "ISO-8601",
  "minimum_timestamp_after_1h": "ISO-8601",
  "unexpected_decrease": false,
  "source_file_modified_by_read_check": false
}
```

Ein veränderter SHA-256 ist bei neuen oder angereicherten Flügen möglich. Er
ist nur zusammen mit Anzahl, ID-Menge, Zeitbereich und Logereignissen zu
bewerten. Kleinere Anzahl, weniger eindeutige IDs oder ein jüngerer minimaler
Zeitstempel sind ein P0 und führen zum Stopp.

`long_term_archive_integrity.json` enthält beim ersten Start nur:

```json
{
  "status": "deaktiviert",
  "configured_enabled": false,
  "database_created_by_release": false,
  "snapshot_created_by_release": false
}
```

Nach einer späteren separaten SQLite-Aktivierung enthält diese Datei zusätzlich
nur Schema-Version, `integrity_check`, Datensatz-/ID-Anzahl, Zeitbereich,
Snapshot-SHA-256 und Ergebnis des idempotenten Neustarts.
`synology_restore_test.md` dokumentiert Backup-ID, temporäres Restore,
Prüfergebnis und Bereinigung ohne Flugdaten.

### 9. Installer- und Releasekonsistenz sichern

Die bereits vorhandenen drei Installerlogs bleiben erhalten. Zusätzlich
enthält `commands_and_exit_codes.txt` für jeden ausgeführten Befehl:

```text
Zeitpunkt | Zweck | anonymisierter Befehl | Exit-Code
```

`deployment_summary.md` bestätigt die SHA-256-Werte von Wrapper,
`__init__.py`, Engine, `email_audit.py`, `long_term_storage.py` und
`DEPLOYED_VERSION` und dass alle genannten Dateien aus demselben Paket stammen.
Config, Secrets und Laufzeitdaten nicht hashen oder kopieren, wenn dadurch
sensible Pfade oder Inhalte offengelegt würden.

### 10. Manifest und Datenschutz

`manifest.json` enthält für jede erwartete Datei:

```json
{
  "path": "appdaemon_startup_15m.log",
  "availability": "vorhanden | nicht_angefallen | noch_nicht_faellig | nicht_erreichbar",
  "reason": "",
  "source": "anonymisierte Quelle",
  "period_start": "ISO-8601",
  "period_end": "ISO-8601",
  "sha256": "HASH"
}
```

Vor Ablage entfernen oder maskieren:

- Tokens, Passwörter, API-Schlüssel und Cookies;
- externe E-Mail-Adressen;
- private IP-Adressen, wenn sie für den Fehler nicht erforderlich sind;
- genaue Koordinaten und Anschriften;
- vollständige Callsigns, Registrierungen und ICAO24-Kennungen;
- personenbezogene Entity-Attribute.

`emails.log` und `track.jsonl` niemals vollständig kopieren. Nur
anonymisierte, für einen konkreten Fehler erforderliche Zeilen in das passende
Smoke-Test-Dokument übernehmen.

Zeitstempel, Log-Level, Modul-/Funktionsname, Release-ID, Fehlerklasse und
technische Statuscodes bleiben erhalten. Ohne diese Angaben ist die Evidenz
nicht analysierbar.

## Wie der Deploy-Agent neue Todos dokumentiert

Alle umsetzungsrelevanten Punkte werden ausschließlich in
`implementation-audit-todo.md` unter dem aktuellen Backlog bzw. bei Deploy-
Validierung unter `Deployment-Validierung – <RELEASE_ID>` ergänzt. Keine zweite
Todo-Liste anlegen. Jedes Todo verwendet dieses Schema:

```markdown
- [ ] **[P0|P1|P2] Kurzer, eindeutiger Titel**
  - **Status:** offen | blockiert | erneut-zu-prüfen
  - **Beobachtet:** Tatsächliches Verhalten mit Zeitstempel.
  - **Erwartet:** Eindeutiges Sollverhalten.
  - **Reproduktion:** Minimale, sichere Schritte ohne Secrets.
  - **Evidenz:** Relativer Pfad und relevante Zeilen/Zeitfenster im
    deployment_validation-Ordner.
  - **Auswirkung:** Betroffene Daten, Kommunikation oder Verfügbarkeit.
  - **Vorgeschlagene Änderung:** Konkrete Datei, Funktion oder Config-Stelle.
  - **Abnahme:** Messbares Kriterium und benötigter Test.
```

P0 sind externe Kommunikation, Datenverlust/-korruption, fehlgeschlagener
Rollback oder Startunfähigkeit. P1 sind falsche Flugzustände, dauerhafte
Provider-/Persistenzprobleme oder wesentliche Funktionsausfälle. P2 sind
beobachtbare, aber nicht betriebsgefährdende Probleme.

## Exit-Codes

| Code | Bedeutung |
|---:|---|
| 0 | Prüfung, Dry-Run oder Installation erfolgreich |
| 2 | ungültige Argumente oder unsicheres Ziel |
| 3 | Pflichtquelle fehlt oder ist nicht lesbar |
| 4 | Python- oder JSON-Validierung fehlgeschlagen |
| 5 | Staging oder Backup fehlgeschlagen |
| 6 | Aktivierung fehlgeschlagen, Rollback erfolgreich |
| 7 | Aktivierung und Rollback fehlgeschlagen; manueller Eingriff nötig |

## Rollback

Bei einem Fehler während der Aktivierung läuft das Code-Rollback automatisch.
Bei Exit-Code `6` bleibt AppDaemon gestoppt, bis die Ursache geklärt ist.

Bei Exit-Code `7`:

1. AppDaemon gestoppt lassen;
2. externes Backup von
   `/Volumes/addon_configs/a0d7b954_appdaemon/apps/overflight_monitor`
   wiederherstellen;
3. bestehende `config.json`, Root-`apps.yaml`, aktive `apps/apps.yaml` und
   `data/` nicht unkontrolliert ersetzen;
4. Kill-Switch auf `off` belassen;
5. Build erneut prüfen und erst danach AppDaemon starten.

## Sicherheitsgrenzen

- Das kurze Zeitfenster zwischen atomaren Einzeldateiwechseln wird durch das
  verpflichtende Stoppen von AppDaemon abgesichert.
- Der Installer verändert keine laufende Home-Assistant-Instanz.
- Secrets, produktive E-Mail-Adressen, Standortdaten und Laufzeitdaten gehören
  nicht in das Deployment-Paket.
- Der interne Testschalter `OVERFLIGHT_INSTALL_TEST_FAIL_AFTER` ist nur für die
  automatisierte Rollback-Prüfung bestimmt und darf beim Deployment nicht
  gesetzt sein.
