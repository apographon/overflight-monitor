# Handover: Umsetzung E-Mail-Betrieb laut `email-betrieb-zielbild.md`

**Status:** Historische Umsetzungsübergabe. `260810.01` und die nachfolgende
Miss-Toleranz wurden in späteren Releases produktiv übernommen; Aussagen zu
offenem Deploy, Commit und damaliger Testzahl gelten nur für den Snapshot vom
10.08.2026. Aktueller Betrieb:
[projektstatus.md](./projektstatus.md); aktuelle offene Punkte:
[implementation-audit-todo.md](./implementation-audit-todo.md).
**Stand:** 10.08.2026 (historischer Snapshot)
**Arbeitsverzeichnis damals:** Overflight Monitor / dieses Repo (uncommitted,
kein Deploy, kein Commit, kein externer Mailversand)

## Release / Doku

| Artefakt | Status |
| --- | --- |
| README Releases | `260810.01` (Mail), `260810.02` (Miss-Toleranz) |
| `DEPLOYED_VERSION` | `260810.02` (enthält Mail + Miss) |
| Status / Anforderungen / Technik | nachgezogen |
| Findings | Mailbetrieb + Miss-Toleranz als geschlossen markiert |

## Behobene Review-Punkte (Mail)

| Thema | Fix | Status |
| --- | --- | --- |
| Outbox nach Extern → Endlos-Poll | Outbox vor Notify; Missing → Terminal | ✅ |
| Outbox-Write-Retry | wie `notify_failed` (`test_32`) | ✅ |
| Typinkompatibles JSONL | Schema-Validierung fail-closed (`test_31`) | ✅ |
| Protokoll-Terminal / Payload / Rebuild / Pending | `test_25`–`test_29` | ✅ |

## Tests (Stand nach `260810.02`)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -q
```

| Lauf | Ergebnis |
| --- | --- |
| Volle Suite | **191/191 OK** |
| Echter Notify / Deploy / Commit | nein |

## Restpunkte (betrieblich / Folge)

- Staging-SMTP-/Backup-Restore
- Prod-Deploy
- Enrichment-Queue, Neustart-Persistenz, CI (Findings)
