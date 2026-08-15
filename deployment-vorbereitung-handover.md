# Coding-Agent-Auftrag: Deployment vorbereiten, noch nicht deployen

**Scope:** Overflight Monitor / dieses Repository
**Phase:** Read-only Preflight und belastbare Deployment-Übergabe  
**Status:** historischer Arbeitsauftrag; nicht als aktuelle operative Anleitung
verwenden. Verbindlich sind
[installation-appdaemon.md](./installation-appdaemon.md) und der offene
P1-Pfadvertrag IA-001 in
[implementation-audit-todo.md](./implementation-audit-todo.md).
**Wichtig:** Diese Aufgabe autorisiert weder Installation noch Neustart, Commit,
Push, E-Mail-Versand oder SQLite-Aktivierung.

## Ziel

Den aktuell geprüften Arbeitsstand so vorbereiten und dokumentieren, dass das
anschließende Produktiv-Deployment mit einem eindeutigen Release-Artefakt,
bekannten Zielpfaden, geprüften Schutzschaltern und einem konkreten
Rollback-Plan ausgeführt werden kann.

Die einzige verbindliche operative Referenz ist `installation-appdaemon.md`.
Diese Datei ist nur ein temporärer Arbeitsauftrag. Bei Abweichungen gilt immer
`installation-appdaemon.md`. Die dortigen Gates dürfen nicht verkürzt oder
durch Annahmen ersetzt werden.

## Harte Sicherheitsgrenzen

Während dieser Vorbereitungsaufgabe:

- keine Datei unter `/config`, `/Volumes/config` oder auf dem HA-Host verändern;
- AppDaemon und Home Assistant weder stoppen noch starten noch neu laden;
- keinen Installer ohne `--check` oder `--dry-run` ausführen;
- keine Helper oder Entity-Zustände verändern;
- keinen Notify-Service und keinen manuellen Mail-Button aufrufen;
- keine interne oder externe E-Mail senden;
- `long_term_storage.enabled` nicht aktivieren;
- keine SQLite-Datei erzeugen oder migrieren;
- kein Dashboard schreiben oder über die Storage-API verändern;
- keinen Commit und keinen Push erstellen;
- keine Secrets, E-Mail-Adressen oder vollständige produktive Config in Logs,
  Diffs oder Berichte kopieren.

Bei einem nicht read-only lösbaren Punkt: als Blocker dokumentieren und stoppen,
nicht improvisieren.

## 1. Ausgangsstand und Scope erfassen

1. Repository-Root und Branch dokumentieren.
2. `git status --short` und `git diff --stat` erfassen.
3. Alle uncommitted und untracked Dateien nach folgenden Kategorien ordnen:
   - Bestandteil des vorgesehenen Releases;
   - Dokumentation/Test, nicht vom Installer übertragen;
   - fremd oder nicht sicher zuordenbar.
4. Prüfen, welche Dateien `appdaemon/install.sh` tatsächlich installiert.
5. Bestätigen, dass mindestens folgende Laufzeitdateien gemeinsam aus demselben
   Stand kommen:
   - Wrapper `overflight_monitor.py`;
   - Engine `engine/overflight_monitor.py`;
   - `engine/email_audit.py`;
   - `engine/long_term_storage.py`;
   - `__init__.py`;
   - `config.base.json` und die Example-Dateien;
   - `DEPLOYED_VERSION`.
6. Keine lokale Site-Konfiguration, Secrets, Runtime-Daten oder Archive in das
   Release-Artefakt aufnehmen.

## 2. Lokale Qualitätsprüfung

Im Repository-Root ausführen und vollständige Exit-Codes dokumentieren:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -q
bash -n appdaemon/install.sh
bash appdaemon/install.sh --check \
  --dest /Volumes/addon_configs/a0d7b954_appdaemon
git diff --check
```

Erwartung:

- vollständige Testsuite grün; dokumentierter Stand `260815.06`: 212 Tests;
- Shellsyntax erfolgreich;
- Installer-Check erfolgreich;
- `git diff --check` ohne Fehler.

Bei jeder Abweichung: keine Deployment-Empfehlung aussprechen.

## 3. Release-ID nur vorschlagen

1. Lokale `appdaemon/apps/overflight_monitor/DEPLOYED_VERSION` lesen.
2. Falls der SMB-/HA-Pfad read-only erreichbar ist, die aktuell installierte
   `/Volumes/addon_configs/a0d7b954_appdaemon/apps/overflight_monitor/DEPLOYED_VERSION`
   lesen.
3. Wegen IA-001 Root-`apps.yaml` und aktive `apps/apps.yaml` getrennt prüfen.
4. Eine neue, noch nicht verwendete Release-ID im Format `YYMMDD.NN`
   vorschlagen.
5. Keine bestehende oder fehlgeschlagene Release-ID wiederverwenden.
6. Die vorgeschlagene ID in dieser Phase nirgendwo live schreiben.

Wenn nicht sicher feststellbar ist, ob die ID bereits verwendet wurde, ist das
ein Blocker für das Deployment.

## 4. Release-Artefakt und Integrität planen

Read-only feststellen und im Bericht dokumentieren:

- exakte Quellliste des Installers;
- SHA-256 jeder zu installierenden Laufzeitdatei;
- kombinierter SHA-256 oder ein Manifest des vollständigen Pakets;
- erwarteter Zielpfad jeder Datei;
- welche lokalen Zieldateien laut Installer bewusst erhalten bleiben;
- ob das Arbeitsverzeichnis dirty ist.

Ein Dirty-Worktree darf nur deployt werden, wenn jede deployte Datei im Manifest
enthalten ist und der Benutzer diesen konkreten Stand ausdrücklich freigibt.
Der Agent darf nicht selbst committen. Er soll empfehlen, ob vor dem Deployment
ein separater Release-Commit sinnvoll beziehungsweise erforderlich ist.

## 5. Live-Ziel read-only prüfen

Nur soweit der Zugriff bereits vorhanden ist:

1. Existenz und Lesbarkeit der erwarteten AppDaemon-Zielpfade prüfen.
2. Aktuelle installierte Release-ID erfassen.
3. Vorhandene Laufzeitdateien und ihre SHA-256-Werte erfassen.
4. Existenz, Größe, Anzahl abgeschlossener Flüge und SHA-256 des kanonischen
   JSON-Archivs erfassen, ohne Archivinhalt in den Bericht zu kopieren.
5. Prüfen, ob `config.json`, `config.site.json`, `apps.yaml`, Runtime-Daten und
   Archive durch den Installer erhalten bleiben.
6. Feststellen, ob das Dashboard Storage-Mode oder YAML-Mode verwendet.
   Das aktuelle Overflight-Dashboard soll bei Storage-Mode nicht über
   `--dashboard-source`/`--dashboard-target` deployt werden.
7. Nur Existenz und Ergebnis der Backup-Möglichkeit dokumentieren; noch kein
   Backup erstellen oder überschreiben.

Fehlt der SMB-/HA-Zugriff, die notwendigen späteren Prüfkommandos exakt
vorbereiten und den Punkt als offen markieren.

## 6. Kommunikationsschutz read-only verifizieren

Nur Werte prüfen, niemals verändern. Im Bericht ausschließlich
`bestanden`, `fehlgeschlagen` oder `nicht prüfbar` sowie Entity-IDs nennen;
keine Adressen oder Secrets ausgeben.

Vor dem späteren ersten Start müssen gelten:

1. `email.enabled=false`;
2. Mail-Master/Kill-Switch `off`;
3. External-Communication-Helper `off`;
4. `email.dry_run.enabled=true`;
5. Dry-Run-Ziel ausschließlich die freigegebene interne Testadresse;
6. Dry-Run-BCC leer;
7. `long_term_storage.enabled=false`;
8. keine automatische externe Mailfreigabe durch Startup oder Dashboard.

Statische Configwerte allein ersetzen nicht die Prüfung der aktuellen
HA-Helperzustände. Sind die Entity-Zustände nicht read-only abrufbar, muss der
Agent dies als Deployment-Blocker markieren.

## 7. Installer-Dry-Run vorbereiten

Mit der vorgeschlagenen Release-ID und dem realen Ziel ausschließlich
`--dry-run` ausführen, wenn dies nachweislich keine Schreibzugriffe verursacht.
Beispiel:

```bash
bash appdaemon/install.sh \
  --dry-run \
  --dest /Volumes/addon_configs/a0d7b954_appdaemon \
  --release-id YYMMDD.NN
```

Keine Dashboard-Parameter verwenden, solange das produktive Dashboard im
Storage-Mode liegt.

Der Dry-Run muss bestätigen:

- korrekten AppDaemon-Zielpfad;
- vollständige gemeinsame Installation aller Laufzeitmodule;
- Erhalt lokaler Config- und Runtime-Dateien;
- keine Dashboard-Änderung;
- keine unsicheren oder außerhalb des Config-Roots liegenden Ziele.

## 8. Backup- und Rollback-Plan erstellen

Noch nichts sichern oder zurückspielen. Für die spätere Deployment-Aufgabe
konkret festlegen:

- welche App-/Config-/Archivdateien vor dem Ziel-Write extern gesichert werden;
- wohin das Backup geschrieben wird;
- wie Vollständigkeit und SHA-256 geprüft werden;
- wie die vorherige Release-ID wiederhergestellt wird;
- wie AppDaemon bei Installer-Exit 6 oder 7 gestoppt bleibt;
- welche read-only Prüfungen nach einem Rollback erfolgen;
- dass Archiv- und Site-Config niemals durch Repo-Beispiele ersetzt werden.

## 9. Konkreten späteren Deployment-Ablauf liefern

Der Abschlussbericht muss die exakten, noch nicht auszuführenden Schritte für
die spätere Deployment-Freigabe enthalten:

1. finale Freigabe des Manifests und der Release-ID;
2. AppDaemon kontrolliert stoppen;
3. externes Backup erstellen und prüfen;
4. Schutzschalter nochmals read-only verifizieren;
5. Installer mit denselben Parametern wie im Dry-Run ausführen;
6. Exit-Code, installierte Version und Dateihashes prüfen;
7. AppDaemon starten;
8. 15-Minuten-Smoke-Test nach Gate 4 aus `installation-appdaemon.md`;
9. vor einem internen Mailtest stoppen und separate Benutzerfreigabe einholen;
10. External-Communication-Helper weiterhin `off`, Dry-Run weiterhin `true`;
11. Beobachtungsfenster und Rollback-Schwellen dokumentieren.

## 10. Abbruchkriterien

Keine Deployment-Empfehlung bei:

- irgendeinem Test-, Syntax-, Installer-Check- oder Dry-Run-Fehler;
- unklarer oder bereits verwendeter Release-ID;
- nicht vollständig zuordenbarem Release-Scope;
- fehlendem oder nicht prüfbarem Backup-/Rollback-Pfad;
- nicht prüfbarem beziehungsweise nicht sicherem Kommunikationsschutz;
- `long_term_storage.enabled=true`;
- geplanter SQLite-Aktivierung;
- Zielpfaden außerhalb des vorgesehenen Config-Roots;
- Gefahr, Site-Config, Archiv, Runtime-Daten oder Storage-Dashboard zu
  überschreiben;
- nicht erklärbarer Abweichung zwischen Source- und Zielmanifest.

## Erwartete Lieferung

Keine weitere Dokumentationsdatei anlegen. Den Abschlussbericht direkt in der
Agentenantwort liefern, mit:

- Zeitstempel und geprüfter Repository-Stand;
- Scope-Klassifizierung aller Änderungen;
- Ergebnissen und Exit-Codes aller lokalen Prüfungen;
- vorgeschlagener Release-ID;
- Source- und, soweit lesbar, Zielmanifest mit SHA-256;
- ausschließlich redigierten Ergebnissen der Schutzprüfungen;
- Dashboard-Entscheidung;
- Backup- und Rollback-Plan;
- exaktem späteren Installationskommando, aber ohne Ausführung;
- offenen Punkten und klarer Entscheidung
  `DEPLOYMENT_BEREIT` oder `DEPLOYMENT_BLOCKIERT`;
- Bestätigung: kein Commit, kein Push, kein Deployment, kein Neustart, keine
  E-Mail und keine SQLite-Aktivierung durchgeführt.
