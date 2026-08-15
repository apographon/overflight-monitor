# Übergabe an Build & Deploy

Stand: 28.07.2026 (historischer Snapshot)

**Status:** Nicht als aktuelle Deployment-Anleitung verwenden. Testzahlen,
Dateispiegel und Deploy-Status bilden ausschließlich den damaligen Stand ab.
Verbindlich sind
[installation-appdaemon.md](installation-appdaemon.md) und der konsolidierte
Backlog
[implementation-audit-todo.md](implementation-audit-todo.md)
(`260815.06`).

## Stop-Gate

**SQLite noch nicht produktiv aktivieren.** Die feste 90-Tage-Löschung ist
behoben und lokal mit historischen Datensätzen getestet. Der erste geprüfte
Code-Start erfolgt trotzdem mit `long_term_storage.enabled=false`. Erst wenn
der reale Snapshot-Pfad im Home-Assistant-Backup zur Synology nachgewiesen und
ein Restore erfolgreich war, darf SQLite in einem separaten Schritt aktiviert
werden. JSON bleibt dabei weiterhin die verbindliche Quelle.

Die verbindliche Bedienung des Installers, Deployment-Gates, Exit-Codes und
Rollback stehen ausschließlich in
[`installation-appdaemon.md`](installation-appdaemon.md).

## Lieferumfang

- transaktionaler Installer mit `--check`, `--dry-run`, Staging, Code-Backup,
  atomarem Einzeldateiwechsel, Rollback und `DEPLOYED_VERSION`;
- optionales YAML-Dashboard mit expliziter Quelle und explizitem Ziel im selben
  Staging-/Rollback-Verbund;
- fail-closed E-Mail-Kill-Switch;
- zweites fail-closed Gate für externe Kommunikation; Dry-Run oder jeder nicht
  eindeutig freigegebene Zustand erzwingt das interne Ziel, ein fehlendes
  internes Ziel blockiert den Serviceaufruf;
- read-only Health-Sensor `sensor.overflight_monitor_email_guard`;
- typisierte ADS-B-Fetch-Ergebnisse; Providerfehler verändern keine aktiven
  Flüge oder Kandidaten;
- korrekte Umrechnung des konfigurierten Kilometer-Radius in den ganzzahligen
  API-Radius in nautischen Meilen sowie exakter lokaler Kilometerfilter;
- atomare Archivwrites mit `fsync` und Austausch im selben Dateisystem;
- SHA-256-basierte Änderungserkennung: unveränderte Archive werden nicht
  geschrieben, fehlgeschlagene Writes werden erneut versucht;
- strikte Archivvalidierung statt stiller Umwandlung beschädigter Daten in
  ein leeres Archiv;
- keine automatische Löschung abgeschlossener historischer Flüge und keine
  Umbenennung der Legacy-Quelle;
- standardmäßig deaktiviertes SQLite-Langzeitarchiv mit Schema-Version,
  atomarer Erstanlage, idempotentem Import, vollständigem Legacy-Payload und
  konsistentem Snapshot über die SQLite-Backup-API;
- lokale Regressionstests ohne Home-Assistant-Zugriff.

Die Änderung am E-Mail-Thema verändert weiterhin kein bestehendes E-Mail-
Laufzeitmodell. Das neue SQLite-Schema enthält vorbereitete, derzeit noch nicht
aus dem Produktivpfad befüllte Felder für Wetter, Feedback und externen
Versandstatus. Unklare Altbestände werden ausdrücklich als `legacy_unknown`
importiert und nicht fachlich geraten.

## Verifikation

Lokal bestanden:

- 57 Unit- und Installer-Tests im damaligen Workspace; der Deploy-Agent
  dokumentiert die dann aktuelle Anzahl erneut;
- Shell-Syntax;
- `--check` und `--dry-run` ohne Zieländerung;
- Erstinstallation und idempotenter Zweitlauf;
- Erhalt lokaler `config.json` und `apps.yaml`;
- Ablehnung unsicherer Ziele und fehlender Quellen;
- Rollback eines bestehenden Deployments;
- Dashboard-Aktivierung und gemeinsames Code-/Dashboard-Rollback;
- fehlgeschlagene Erstinstallation ohne Teil-Deployment;
- 100 unveränderte Polls ohne Archivwrite;
- Erhalt des alten Archivs bei simuliertem Austauschfehler und erneuter
  Schreibversuch danach;
- Ablehnung strukturell ungültiger Archive;
- SQLite-Import mit Datensätzen älter als 90 Tage und ein Jahr;
- idempotente und atomare SQLite-Erstanlage, Snapshot und Restore;
- Import oberhalb der historischen SQLite-Grenze von 999 Parametern;
- temporärer Probelauf mit 6.090 von 6.090 lokalen Datensätzen, identischer
  Quell-Datei und erfolgreichem `integrity_check`;
- damals bytegleiche Wrapper-, Engine- und SQLite-Modul-Spiegel unter
  `appdaemon/` und `apps/`; der Root-`apps/`-Spiegel wurde später entfernt.

Es wurde nichts nach Home Assistant deployed und keine produktive Config,
Secrets oder Laufzeitdaten wurden verändert.

Der verbindliche Ablauf, die Beobachtungsfenster und das Rückgabeformat stehen
nur in `installation-appdaemon.md`. Externe Kommunikation bleibt für dieses
Release gesperrt.
