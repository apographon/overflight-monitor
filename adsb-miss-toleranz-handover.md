# Coding-Agent-Auftrag: ADS-B-Miss-Toleranz

**Status:** ✅ erledigt (`260810.02`, Bootstrap-Fix `260810.03`, 10.08.2026)  
**Priorität:** P1 – Datenintegrität  
**Scope:** Overflight Monitor / dieses Repository  
**Ausgangspunkt:** Die vollständige Testsuite war vor diesem Paket grün (181/181 Tests).  
**Ergebnis:** Suite **196/196 OK**; Tests `AdsbMissToleranceTests` in
`tests/test_adsb_fetch.py` (inkl. Bootstrap A–E).

## Ziel

Ein einzelner erfolgreicher, aber leerer oder unvollständiger ADS-B-Snapshot darf
aktive Überflüge und Kandidaten nicht sofort abschließen. Ein Flug gilt erst nach
einer konfigurierbaren Zahl aufeinanderfolgender erfolgreicher Snapshots ohne
diesen Flug als beendet.

Betroffene Hauptdatei:

`appdaemon/apps/overflight_monitor/engine/overflight_monitor.py`

In den Beispielkonfigurationen:

```json
"detection": {
  "exit_miss_polls": 3
}
```

**Umgesetzt:** `exit_miss_polls` wird ausgewertet (`exit_miss_polls()`);
ungültige Werte fallen auf Default **3** zurück.

## Gewünschtes Verhalten — Abnahme

| # | Anforderung | Status |
| --- | --- | --- |
| 1 | Felder `last_seen_at` / `missed_polls` | ✅ |
| 2 | Bei Sichtung: `last_seen_at` setzen, `missed_polls=0`, gleicher Datensatz | ✅ |
| 3 | Bei erfolgreichem Snapshot ohne Flug: Miss zählen, Limit abschließen | ✅ |
| 4 | Abschluss: `overflight_end = last_seen_at`, ein Datensatz, Archive/Mail wie bisher | ✅ |
| 5 | Wiederauftauchen vor Limit: fortsetzen, kein Dedup | ✅ |
| 6 | Gilt für `active` und `candidates` | ✅ |
| — | Providerfehler erhöhen keine Miss-Zähler | ✅ |
| — | Config Default 3, Abwärtskompatibilität fehlender Felder | ✅ |

## Verpflichtende Regressionstests — Abnahme

| # | Szenario | Test | Status |
| --- | --- | --- | --- |
| 1 | Ein leerer Success → aktiv, `missed_polls==1` | `test_01_…` | ✅ |
| 2 | Zwei Misses bei Limit 3 | `test_02_…` | ✅ |
| 3 | Dritter Miss → ein Abschluss, `overflight_end==last_seen_at` | `test_03_…` | ✅ |
| 4 | Weitere leere Snapshots ohne zweiten Abschluss | `test_04_…` | ✅ |
| 5 | Wiederauftauchen nach Misses | `test_05_…` | ✅ |
| 6 | Candidate kurz weg / wieder da | `test_06_…` | ✅ |
| 7 | Candidate erreicht Limit | `test_07_…` | ✅ |
| 8 | Providerfehler ändert Zähler nicht | `test_08_…` | ✅ |
| 9 | leerer Success = Miss; Fetch-Fehler ≠ Miss | `test_09_…` | ✅ |
| 10 | `exit_miss_polls=1` + ungültige Werte | `test_10_…` | ✅ |
| A | Legacy-Active beim Initial-Poll | `test_11a_…` | ✅ `260810.03` |
| B | Legacy-Candidate beim Initial-Poll | `test_11b_…` | ✅ `260810.03` |
| C | Active fehlt im Initial-Snapshot → kein Miss | `test_11c_…` | ✅ `260810.03` |
| D | Unbekanntes Flugzeug nur Baseline | `test_11d_…` | ✅ `260810.03` |
| E | Init-Sichtung → Miss-Limit → `overflight_end` | `test_11e_…` | ✅ `260810.03` |

## Nicht Bestandteil dieses Pakets (weiterhin offen)

- keine Neustart-Persistenz;
- keine Enrichment-Queue;
- keine Maillogik;
- keine SQLite-Aktivierung;
- keine Statistikdefinitionen;
- Bewertung von `seen`/`seen_pos` als Folgepaket.

## Abnahme-Befehle (ausgeführt)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_adsb_fetch -q
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -q
git diff --check
```

Doku/Release: `README` `260810.02`, `DEPLOYED_VERSION`, `technikkonzept.md`,
`projektstatus.md`, `anforderungen.md` F-13, Findings geschlossen.
