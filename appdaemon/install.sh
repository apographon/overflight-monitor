#!/usr/bin/env bash
# Overflight Monitor -> Home Assistant AppDaemon
#
# Transport: appdaemon/ als versioniertes Paket per File Share oder SCP auf den
# HA-Host kopieren. Dieses Skript anschließend lokal auf dem HA-Host ausführen.
# Es startet oder stoppt AppDaemon nicht.

set -euo pipefail

MODE="install"
DEST="/config/appdaemon"
RELEASE_ID="${OVERFLIGHT_RELEASE_ID:-unknown}"
POSITIONAL_DEST_SEEN=0
DASHBOARD_SOURCE=""
DASHBOARD_TARGET=""

usage() {
  cat <<'EOF'
Aufruf:
  bash install.sh [ABSOLUTES_ZIEL]
  bash install.sh [--check|--dry-run] [--dest ABSOLUTES_ZIEL] [--release-id ID]
                  [--dashboard-source DATEI --dashboard-target ABSOLUTES_ZIEL]

Optionen:
  --check       Nur Quellen und Argumente prüfen; keinerlei Schreibzugriff.
  --dry-run     Geplante Änderungen zeigen; keinerlei Schreibzugriff.
  --dest PATH   AppDaemon-Basisverzeichnis, Standard: /config/appdaemon.
  --release-id  Release für DEPLOYED_VERSION im Format YYMMDD.NN
                (z. B. 260804.01; NN = Tageslauf 01–99).
  --dashboard-source PATH
                Optionales Dashboard-Artefakt; relativ zu install.sh oder absolut.
  --dashboard-target PATH
                Explizites Dashboard-Ziel unterhalb des Config-Roots.
EOF
}

while (($#)); do
  case "$1" in
    --check)
      [[ "${MODE}" == "install" ]] || {
        echo "FEHLER: --check und --dry-run sind nicht kombinierbar" >&2
        exit 2
      }
      MODE="check"
      ;;
    --dry-run)
      [[ "${MODE}" == "install" ]] || {
        echo "FEHLER: --check und --dry-run sind nicht kombinierbar" >&2
        exit 2
      }
      MODE="dry-run"
      ;;
    --dest)
      shift
      [[ $# -gt 0 ]] || {
        echo "FEHLER: --dest benötigt einen Pfad" >&2
        exit 2
      }
      DEST="$1"
      POSITIONAL_DEST_SEEN=1
      ;;
    --release-id)
      shift
      [[ $# -gt 0 ]] || {
        echo "FEHLER: --release-id benötigt einen Wert" >&2
        exit 2
      }
      RELEASE_ID="$1"
      ;;
    --dashboard-source)
      shift
      [[ $# -gt 0 ]] || {
        echo "FEHLER: --dashboard-source benötigt einen Pfad" >&2
        exit 2
      }
      DASHBOARD_SOURCE="$1"
      ;;
    --dashboard-target)
      shift
      [[ $# -gt 0 ]] || {
        echo "FEHLER: --dashboard-target benötigt einen Pfad" >&2
        exit 2
      }
      DASHBOARD_TARGET="$1"
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    --*)
      echo "FEHLER: unbekannte Option: $1" >&2
      exit 2
      ;;
    *)
      if [[ "$1" != /* || "${POSITIONAL_DEST_SEEN}" -eq 1 ]]; then
        echo "FEHLER: unbekanntes oder relatives Argument: $1" >&2
        exit 2
      fi
      DEST="$1"
      POSITIONAL_DEST_SEEN=1
      ;;
  esac
  shift
done

if [[ -z "${DEST}" || "${DEST}" != /* || "${DEST}" == "/" ]]; then
  echo "FEHLER: unsicherer Zielpfad: ${DEST:-<leer>}" >&2
  exit 2
fi
if [[ -z "${RELEASE_ID}" || "${RELEASE_ID}" == *$'\n'* ]]; then
  echo "FEHLER: ungültige Release-ID" >&2
  exit 2
fi
if [[ "${RELEASE_ID}" != "unknown" && ! "${RELEASE_ID}" =~ ^[0-9]{6}\.[0-9]{2}$ ]]; then
  echo "FEHLER: Release-ID muss YYMMDD.NN sein (z. B. 260804.01), war: ${RELEASE_ID}" >&2
  exit 2
fi
if [[ -n "${DASHBOARD_SOURCE}" && -z "${DASHBOARD_TARGET}" ]] \
  || [[ -z "${DASHBOARD_SOURCE}" && -n "${DASHBOARD_TARGET}" ]]; then
  echo "FEHLER: Dashboard-Quelle und -Ziel müssen gemeinsam gesetzt werden" >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -n "${DASHBOARD_SOURCE}" && "${DASHBOARD_SOURCE}" != /* ]]; then
  if [[ "${DASHBOARD_SOURCE}" == *".."* ]]; then
    echo "FEHLER: Dashboard-Quelle darf kein '..' enthalten" >&2
    exit 2
  fi
  DASHBOARD_SOURCE="${SCRIPT_DIR}/${DASHBOARD_SOURCE}"
fi
APP_DIR="${DEST}/apps/overflight_monitor"
ENGINE_DIR="${APP_DIR}/engine"
SRC_APP="${SCRIPT_DIR}/apps/overflight_monitor"
SRC_ENGINE="${SRC_APP}/engine"
EXAMPLE_CFG="${SRC_ENGINE}/config.json.example"
BASE_CFG="${SRC_ENGINE}/config.base.json"
SITE_EXAMPLE_CFG="${SRC_ENGINE}/config.site.json.example"
TEXTS_EXAMPLE="${SRC_ENGINE}/email_texts.json.example"
APPS_EXAMPLE="${SCRIPT_DIR}/apps.yaml.example"

WRAPPER_TARGET="${APP_DIR}/overflight_monitor.py"
INIT_TARGET="${APP_DIR}/__init__.py"
ENGINE_TARGET="${ENGINE_DIR}/overflight_monitor.py"
LONG_TERM_STORAGE_TARGET="${ENGINE_DIR}/long_term_storage.py"
EMAIL_AUDIT_TARGET="${ENGINE_DIR}/email_audit.py"
IMAP_SENT_TARGET="${ENGINE_DIR}/imap_sent.py"
IMAP_INBOX_RECEIPTS_TARGET="${ENGINE_DIR}/imap_inbox_receipts.py"
SMTP_SEND_TARGET="${ENGINE_DIR}/smtp_send.py"
VERSION_TARGET="${APP_DIR}/DEPLOYED_VERSION"
CONFIG_TARGET="${ENGINE_DIR}/config.json"
BASE_TARGET="${ENGINE_DIR}/config.base.json"
SITE_TARGET="${ENGINE_DIR}/config.site.json"
SITE_EXAMPLE_TARGET="${ENGINE_DIR}/config.site.json.example"
TEXTS_EXAMPLE_TARGET="${ENGINE_DIR}/email_texts.json.example"
TEXTS_SITE_TARGET="${ENGINE_DIR}/email_texts.site.json"
APPS_TARGET="${DEST}/apps.yaml"
DATA_DIR="${APP_DIR}/data"
CONFIG_ROOT="$(dirname "${DEST}")"
DASHBOARD_ENABLED=0
if [[ -n "${DASHBOARD_SOURCE}" ]]; then
  DASHBOARD_ENABLED=1
  if [[ "${DASHBOARD_TARGET}" != /* || "${DASHBOARD_TARGET}" == "/" ]]; then
    echo "FEHLER: unsicherer Dashboard-Zielpfad: ${DASHBOARD_TARGET}" >&2
    exit 2
  fi
  if ! DASHBOARD_TARGET="$(
    python3 -c \
      'from pathlib import Path; import sys; root=Path(sys.argv[1]).resolve(); target=Path(sys.argv[2]).resolve(); target.relative_to(root); assert target != root and target.suffix.lower() in {".yaml", ".yml"}; print(target)' \
      "${CONFIG_ROOT}" \
      "${DASHBOARD_TARGET}"
  )"; then
    echo "FEHLER: Dashboard-Ziel muss kanonisch unter ${CONFIG_ROOT} liegen und .yaml/.yml verwenden" >&2
    exit 2
  fi
fi

echo "Ziel: ${APP_DIR}"
echo "Modus: ${MODE}"

# Vollständige read-only Vorprüfung vor jedem Ziel-Write.
REQUIRED_SOURCES=(
  "${SRC_APP}/overflight_monitor.py"
  "${SRC_APP}/__init__.py"
  "${SRC_ENGINE}/overflight_monitor.py"
  "${SRC_ENGINE}/long_term_storage.py"
  "${SRC_ENGINE}/email_audit.py"
  "${SRC_ENGINE}/imap_sent.py"
  "${SRC_ENGINE}/imap_inbox_receipts.py"
  "${SRC_ENGINE}/smtp_send.py"
  "${EXAMPLE_CFG}"
  "${BASE_CFG}"
  "${SITE_EXAMPLE_CFG}"
  "${TEXTS_EXAMPLE}"
  "${APPS_EXAMPLE}"
)
for source_file in "${REQUIRED_SOURCES[@]}"; do
  if [[ ! -f "${source_file}" || ! -r "${source_file}" ]]; then
    echo "FEHLER: Pflichtquelle fehlt oder ist nicht lesbar: ${source_file}" >&2
    exit 3
  fi
done
if [[ "${DASHBOARD_ENABLED}" -eq 1 ]]; then
  if [[ ! -f "${DASHBOARD_SOURCE}" || ! -r "${DASHBOARD_SOURCE}" ]]; then
    echo "FEHLER: Dashboard-Quelle fehlt oder ist nicht lesbar: ${DASHBOARD_SOURCE}" >&2
    exit 3
  fi
  if ! python3 -c \
    'import pathlib, sys; data=pathlib.Path(sys.argv[1]).read_bytes(); data.decode("utf-8"); assert data and b"\0" not in data' \
    "${DASHBOARD_SOURCE}"; then
    echo "FEHLER: Dashboard-Artefakt ist leer oder kein gültiges UTF-8-YAML" >&2
    exit 4
  fi
  if [[ -e "${DASHBOARD_TARGET}" && ! -f "${DASHBOARD_TARGET}" ]]; then
    echo "FEHLER: bestehendes Dashboard-Ziel ist keine reguläre Datei" >&2
    exit 2
  fi
fi

if ! python3 -c \
  'import ast, pathlib, sys; [ast.parse(pathlib.Path(p).read_text(encoding="utf-8"), filename=p) for p in sys.argv[1:]]' \
  "${SRC_APP}/overflight_monitor.py" \
  "${SRC_ENGINE}/overflight_monitor.py" \
  "${SRC_ENGINE}/long_term_storage.py" \
  "${SRC_ENGINE}/email_audit.py" \
  "${SRC_ENGINE}/imap_sent.py" \
  "${SRC_ENGINE}/imap_inbox_receipts.py" \
  "${SRC_ENGINE}/smtp_send.py"; then
  echo "FEHLER: Python-Syntaxprüfung fehlgeschlagen" >&2
  exit 4
fi

if ! python3 -c \
  'import json, pathlib, sys; [json.loads(pathlib.Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:]]' \
  "${EXAMPLE_CFG}" \
  "${BASE_CFG}" \
  "${SITE_EXAMPLE_CFG}" \
  "${TEXTS_EXAMPLE}"; then
  echo "FEHLER: Config-/Text-Example ist kein gültiges JSON" >&2
  exit 4
fi

if [[ "${MODE}" == "check" ]]; then
  echo "Prüfung erfolgreich; keine Datei geändert."
  exit 0
fi

if [[ "${MODE}" == "dry-run" ]]; then
  echo "Würde atomar aktualisieren:"
  echo "  ${WRAPPER_TARGET}"
  echo "  ${INIT_TARGET}"
  echo "  ${ENGINE_TARGET}"
  echo "  ${LONG_TERM_STORAGE_TARGET}"
  echo "  ${EMAIL_AUDIT_TARGET}"
  echo "  ${IMAP_SENT_TARGET}"
  echo "  ${SMTP_SEND_TARGET}"
  echo "  ${VERSION_TARGET} (${RELEASE_ID})"
  echo "  ${BASE_TARGET}"
  echo "  ${SITE_EXAMPLE_TARGET}"
  echo "  ${TEXTS_EXAMPLE_TARGET}"
  echo "  ${EXAMPLE_CFG##*/} -> ${ENGINE_DIR}/config.json.example"
  [[ -e "${APPS_TARGET}" ]] || echo "Würde neu anlegen: ${APPS_TARGET}"
  if [[ ! -e "${SITE_TARGET}" ]]; then
    echo "HINWEIS: ${SITE_TARGET} fehlt – Runtime-Guard sperrt ADS-B bis Site-Config angelegt ist."
    echo "         Vorlage: config.site.json.example (wird NICHT still als Produktiv-Config kopiert)."
  fi
  if [[ ! -e "${TEXTS_SITE_TARGET}" ]]; then
    echo "HINWEIS: ${TEXTS_SITE_TARGET} fehlt – bitte aus email_texts.json.example ableiten."
  fi
  echo "Würde NICHT anlegen/überschreiben: config.json, config.site.json, email_texts.site.json"
  if [[ "${DASHBOARD_ENABLED}" -eq 1 ]]; then
    echo "Würde Dashboard atomar aktualisieren:"
    echo "  Quelle: ${DASHBOARD_SOURCE}"
    echo "  Ziel:   ${DASHBOARD_TARGET}"
  else
    echo "Dashboard: nicht Teil dieses Deployments."
  fi
  echo "Bestehende Site-Configs, Legacy-config.json, apps.yaml und data/ bleiben erhalten."
  exit 0
fi

if [[ "${RELEASE_ID}" == "unknown" ]]; then
  echo "WARNUNG: keine Release-ID gesetzt; DEPLOYED_VERSION wird 'unknown'." >&2
fi

DEST_EXISTED=0
APPS_DIR_EXISTED=0
APP_DIR_EXISTED=0
ENGINE_DIR_EXISTED=0
DATA_DIR_EXISTED=0
WRAPPER_EXISTED=0
INIT_EXISTED=0
ENGINE_EXISTED=0
LONG_TERM_STORAGE_EXISTED=0
EMAIL_AUDIT_EXISTED=0
IMAP_SENT_EXISTED=0
IMAP_INBOX_RECEIPTS_EXISTED=0
SMTP_SEND_EXISTED=0
VERSION_EXISTED=0
CONFIG_EXISTED=0
BASE_EXISTED=0
SITE_EXAMPLE_EXISTED=0
TEXTS_EXAMPLE_EXISTED=0
EXAMPLE_CFG_EXISTED=0
APPS_FILE_EXISTED=0
DASHBOARD_EXISTED=0
DASHBOARD_PARENT_EXISTED=0

[[ -d "${DEST}" ]] && DEST_EXISTED=1
[[ -d "${DEST}/apps" ]] && APPS_DIR_EXISTED=1
[[ -d "${APP_DIR}" ]] && APP_DIR_EXISTED=1
[[ -d "${ENGINE_DIR}" ]] && ENGINE_DIR_EXISTED=1
[[ -d "${DATA_DIR}" ]] && DATA_DIR_EXISTED=1
[[ -e "${WRAPPER_TARGET}" ]] && WRAPPER_EXISTED=1
[[ -e "${INIT_TARGET}" ]] && INIT_EXISTED=1
[[ -e "${ENGINE_TARGET}" ]] && ENGINE_EXISTED=1
[[ -e "${LONG_TERM_STORAGE_TARGET}" ]] && LONG_TERM_STORAGE_EXISTED=1
[[ -e "${EMAIL_AUDIT_TARGET}" ]] && EMAIL_AUDIT_EXISTED=1
[[ -e "${IMAP_SENT_TARGET}" ]] && IMAP_SENT_EXISTED=1
[[ -e "${IMAP_INBOX_RECEIPTS_TARGET}" ]] && IMAP_INBOX_RECEIPTS_EXISTED=1
[[ -e "${SMTP_SEND_TARGET}" ]] && SMTP_SEND_EXISTED=1
[[ -e "${VERSION_TARGET}" ]] && VERSION_EXISTED=1
[[ -e "${CONFIG_TARGET}" ]] && CONFIG_EXISTED=1
[[ -e "${BASE_TARGET}" ]] && BASE_EXISTED=1
[[ -e "${SITE_EXAMPLE_TARGET}" ]] && SITE_EXAMPLE_EXISTED=1
[[ -e "${TEXTS_EXAMPLE_TARGET}" ]] && TEXTS_EXAMPLE_EXISTED=1
[[ -e "${ENGINE_DIR}/config.json.example" ]] && EXAMPLE_CFG_EXISTED=1
[[ -e "${APPS_TARGET}" ]] && APPS_FILE_EXISTED=1
if [[ "${DASHBOARD_ENABLED}" -eq 1 ]]; then
  [[ -e "${DASHBOARD_TARGET}" ]] && DASHBOARD_EXISTED=1
  [[ -d "$(dirname "${DASHBOARD_TARGET}")" ]] && DASHBOARD_PARENT_EXISTED=1
fi

mkdir -p "${DEST}" || exit 5
STAGE_DIR="$(mktemp -d "${DEST}/.overflight-stage.XXXXXX")" || exit 5
BACKUP_DIR="$(mktemp -d "${DEST}/.overflight-backup.XXXXXX")" || {
  rmdir "${STAGE_DIR}" 2>/dev/null || true
  exit 5
}

safe_remove_temp_dir() {
  local path="$1"
  local parent
  local base
  parent="$(dirname "${path}")"
  base="$(basename "${path}")"
  if [[ "${parent}" != "${DEST}" ]]; then
    echo "WARNUNG: temporärer Pfad außerhalb des Ziels bleibt erhalten: ${path}" >&2
    return 1
  fi
  case "${base}" in
    .overflight-stage.*|.overflight-backup.*)
      rm -rf -- "${path}"
      ;;
    *)
      echo "WARNUNG: unerwarteter temporärer Pfad bleibt erhalten: ${path}" >&2
      return 1
      ;;
  esac
}

cleanup() {
  safe_remove_temp_dir "${STAGE_DIR}" || true
  safe_remove_temp_dir "${BACKUP_DIR}" || true
  if [[ "${DEST_EXISTED}" -eq 0 ]]; then
    rmdir "${DEST}" 2>/dev/null || true
  fi
}
trap cleanup EXIT

STAGED_APP="${STAGE_DIR}/app"
STAGED_ENGINE="${STAGE_DIR}/engine"
STAGED_DASHBOARD="${STAGE_DIR}/dashboard.yaml"
mkdir -p "${STAGED_APP}" "${STAGED_ENGINE}" || exit 5
cp "${SRC_APP}/overflight_monitor.py" "${STAGED_APP}/overflight_monitor.py" || exit 5
cp "${SRC_APP}/__init__.py" "${STAGED_APP}/__init__.py" || exit 5
cp "${SRC_ENGINE}/overflight_monitor.py" "${STAGED_ENGINE}/overflight_monitor.py" || exit 5
cp "${SRC_ENGINE}/long_term_storage.py" "${STAGED_ENGINE}/long_term_storage.py" || exit 5
cp "${SRC_ENGINE}/email_audit.py" "${STAGED_ENGINE}/email_audit.py" || exit 5
cp "${SRC_ENGINE}/imap_sent.py" "${STAGED_ENGINE}/imap_sent.py" || exit 5
cp "${SRC_ENGINE}/imap_inbox_receipts.py" "${STAGED_ENGINE}/imap_inbox_receipts.py" || exit 5
cp "${SRC_ENGINE}/smtp_send.py" "${STAGED_ENGINE}/smtp_send.py" || exit 5
cp "${BASE_CFG}" "${STAGED_ENGINE}/config.base.json" || exit 5
cp "${SITE_EXAMPLE_CFG}" "${STAGED_ENGINE}/config.site.json.example" || exit 5
cp "${TEXTS_EXAMPLE}" "${STAGED_ENGINE}/email_texts.json.example" || exit 5
cp "${EXAMPLE_CFG}" "${STAGED_ENGINE}/config.json.example" || exit 5
printf '%s\n' "${RELEASE_ID}" >"${STAGED_APP}/DEPLOYED_VERSION" || exit 5

cmp -s "${SRC_APP}/overflight_monitor.py" "${STAGED_APP}/overflight_monitor.py" || exit 5
cmp -s "${SRC_APP}/__init__.py" "${STAGED_APP}/__init__.py" || exit 5
cmp -s "${SRC_ENGINE}/overflight_monitor.py" "${STAGED_ENGINE}/overflight_monitor.py" || exit 5
cmp -s "${SRC_ENGINE}/long_term_storage.py" "${STAGED_ENGINE}/long_term_storage.py" || exit 5
cmp -s "${SRC_ENGINE}/email_audit.py" "${STAGED_ENGINE}/email_audit.py" || exit 5
cmp -s "${SRC_ENGINE}/imap_sent.py" "${STAGED_ENGINE}/imap_sent.py" || exit 5
cmp -s "${SRC_ENGINE}/imap_inbox_receipts.py" "${STAGED_ENGINE}/imap_inbox_receipts.py" || exit 5
cmp -s "${SRC_ENGINE}/smtp_send.py" "${STAGED_ENGINE}/smtp_send.py" || exit 5
cmp -s "${BASE_CFG}" "${STAGED_ENGINE}/config.base.json" || exit 5
cmp -s "${SITE_EXAMPLE_CFG}" "${STAGED_ENGINE}/config.site.json.example" || exit 5
cmp -s "${TEXTS_EXAMPLE}" "${STAGED_ENGINE}/email_texts.json.example" || exit 5
cmp -s "${EXAMPLE_CFG}" "${STAGED_ENGINE}/config.json.example" || exit 5
if [[ "${DASHBOARD_ENABLED}" -eq 1 ]]; then
  cp "${DASHBOARD_SOURCE}" "${STAGED_DASHBOARD}" || exit 5
  cmp -s "${DASHBOARD_SOURCE}" "${STAGED_DASHBOARD}" || exit 5
fi

backup_if_present() {
  local source_path="$1"
  local backup_name="$2"
  if [[ -e "${source_path}" ]]; then
    cp -p "${source_path}" "${BACKUP_DIR}/${backup_name}" || return 1
  fi
}

backup_if_present "${WRAPPER_TARGET}" "wrapper.py" || exit 5
backup_if_present "${INIT_TARGET}" "init.py" || exit 5
backup_if_present "${ENGINE_TARGET}" "engine.py" || exit 5
backup_if_present "${LONG_TERM_STORAGE_TARGET}" "long_term_storage.py" || exit 5
backup_if_present "${EMAIL_AUDIT_TARGET}" "email_audit.py" || exit 5
backup_if_present "${IMAP_SENT_TARGET}" "imap_sent.py" || exit 5
backup_if_present "${IMAP_INBOX_RECEIPTS_TARGET}" "imap_inbox_receipts.py" || exit 5
backup_if_present "${SMTP_SEND_TARGET}" "smtp_send.py" || exit 5
backup_if_present "${VERSION_TARGET}" "DEPLOYED_VERSION" || exit 5
backup_if_present "${BASE_TARGET}" "config.base.json" || exit 5
backup_if_present "${SITE_EXAMPLE_TARGET}" "config.site.json.example" || exit 5
backup_if_present "${TEXTS_EXAMPLE_TARGET}" "email_texts.json.example" || exit 5
backup_if_present "${ENGINE_DIR}/config.json.example" "config.json.example" || exit 5
if [[ "${DASHBOARD_ENABLED}" -eq 1 ]]; then
  backup_if_present "${DASHBOARD_TARGET}" "dashboard.yaml" || exit 5
fi

install_atomic() {
  local staged_file="$1"
  local target_file="$2"
  local target_dir
  local temp_file
  target_dir="$(dirname "${target_file}")"
  mkdir -p "${target_dir}" || return 1
  # A basename-derived prefix turns __init__.py into .__init__.py.*, which
  # starts with the AppleDouble-reserved "._" pattern on macOS/SMB volumes.
  temp_file="$(
    mktemp "${target_dir}/.overflight-tmp.$(basename "${target_file}").XXXXXX"
  )" || return 1
  if ! cp "${staged_file}" "${temp_file}"; then
    rm -f -- "${temp_file}"
    return 1
  fi
  chmod 0644 "${temp_file}" || {
    rm -f -- "${temp_file}"
    return 1
  }
  mv -f -- "${temp_file}" "${target_file}"
}

restore_or_remove() {
  local existed_before="$1"
  local backup_name="$2"
  local target_file="$3"
  if [[ "${existed_before}" -eq 1 ]]; then
    install_atomic "${BACKUP_DIR}/${backup_name}" "${target_file}"
  else
    rm -f -- "${target_file}"
  fi
}

rollback() {
  local failed=0
  set +e
  restore_or_remove "${WRAPPER_EXISTED}" "wrapper.py" "${WRAPPER_TARGET}" || failed=1
  restore_or_remove "${INIT_EXISTED}" "init.py" "${INIT_TARGET}" || failed=1
  restore_or_remove "${ENGINE_EXISTED}" "engine.py" "${ENGINE_TARGET}" || failed=1
  restore_or_remove \
    "${LONG_TERM_STORAGE_EXISTED}" \
    "long_term_storage.py" \
    "${LONG_TERM_STORAGE_TARGET}" || failed=1
  restore_or_remove \
    "${EMAIL_AUDIT_EXISTED}" \
    "email_audit.py" \
    "${EMAIL_AUDIT_TARGET}" || failed=1
  restore_or_remove \
    "${IMAP_SENT_EXISTED}" \
    "imap_sent.py" \
    "${IMAP_SENT_TARGET}" || failed=1
  restore_or_remove \
    "${IMAP_INBOX_RECEIPTS_EXISTED}" \
    "imap_inbox_receipts.py" \
    "${IMAP_INBOX_RECEIPTS_TARGET}" || failed=1
  restore_or_remove \
    "${SMTP_SEND_EXISTED}" \
    "smtp_send.py" \
    "${SMTP_SEND_TARGET}" || failed=1
  restore_or_remove "${VERSION_EXISTED}" "DEPLOYED_VERSION" "${VERSION_TARGET}" || failed=1
  restore_or_remove "${BASE_EXISTED}" "config.base.json" "${BASE_TARGET}" || failed=1
  restore_or_remove \
    "${SITE_EXAMPLE_EXISTED}" \
    "config.site.json.example" \
    "${SITE_EXAMPLE_TARGET}" || failed=1
  restore_or_remove \
    "${TEXTS_EXAMPLE_EXISTED}" \
    "email_texts.json.example" \
    "${TEXTS_EXAMPLE_TARGET}" || failed=1
  restore_or_remove \
    "${EXAMPLE_CFG_EXISTED}" \
    "config.json.example" \
    "${ENGINE_DIR}/config.json.example" || failed=1
  # Site-Dateien und Legacy-config.json werden vom Installer nie geschrieben.
  if [[ "${APPS_FILE_EXISTED}" -eq 0 ]]; then
    rm -f -- "${APPS_TARGET}" || failed=1
  fi
  if [[ "${DASHBOARD_ENABLED}" -eq 1 ]]; then
    restore_or_remove \
      "${DASHBOARD_EXISTED}" \
      "dashboard.yaml" \
      "${DASHBOARD_TARGET}" || failed=1
    if [[ "${DASHBOARD_PARENT_EXISTED}" -eq 0 ]]; then
      rmdir "$(dirname "${DASHBOARD_TARGET}")" 2>/dev/null || true
    fi
  fi
  [[ "${DATA_DIR_EXISTED}" -eq 1 ]] || rmdir "${DATA_DIR}" 2>/dev/null || true
  [[ "${ENGINE_DIR_EXISTED}" -eq 1 ]] || rmdir "${ENGINE_DIR}" 2>/dev/null || true
  [[ "${APP_DIR_EXISTED}" -eq 1 ]] || rmdir "${APP_DIR}" 2>/dev/null || true
  [[ "${APPS_DIR_EXISTED}" -eq 1 ]] || rmdir "${DEST}/apps" 2>/dev/null || true
  [[ "${DEST_EXISTED}" -eq 1 ]] || rmdir "${DEST}" 2>/dev/null || true
  set -e
  return "${failed}"
}

activate() {
  mkdir -p "${APP_DIR}" "${ENGINE_DIR}" "${DATA_DIR}" || return 1
  install_atomic "${STAGED_APP}/overflight_monitor.py" "${WRAPPER_TARGET}" || return 1
  [[ "${OVERFLIGHT_INSTALL_TEST_FAIL_AFTER:-}" != "wrapper" ]] || return 1
  install_atomic "${STAGED_APP}/__init__.py" "${INIT_TARGET}" || return 1
  install_atomic "${STAGED_ENGINE}/overflight_monitor.py" "${ENGINE_TARGET}" || return 1
  install_atomic \
    "${STAGED_ENGINE}/long_term_storage.py" \
    "${LONG_TERM_STORAGE_TARGET}" || return 1
  install_atomic \
    "${STAGED_ENGINE}/email_audit.py" \
    "${EMAIL_AUDIT_TARGET}" || return 1
  install_atomic \
    "${STAGED_ENGINE}/imap_sent.py" \
    "${IMAP_SENT_TARGET}" || return 1
  install_atomic \
    "${STAGED_ENGINE}/imap_inbox_receipts.py" \
    "${IMAP_INBOX_RECEIPTS_TARGET}" || return 1
  install_atomic \
    "${STAGED_ENGINE}/smtp_send.py" \
    "${SMTP_SEND_TARGET}" || return 1
  [[ "${OVERFLIGHT_INSTALL_TEST_FAIL_AFTER:-}" != "engine" ]] || return 1
  install_atomic "${STAGED_APP}/DEPLOYED_VERSION" "${VERSION_TARGET}" || return 1
  install_atomic "${STAGED_ENGINE}/config.base.json" "${BASE_TARGET}" || return 1
  install_atomic \
    "${STAGED_ENGINE}/config.site.json.example" \
    "${SITE_EXAMPLE_TARGET}" || return 1
  install_atomic \
    "${STAGED_ENGINE}/email_texts.json.example" \
    "${TEXTS_EXAMPLE_TARGET}" || return 1
  install_atomic \
    "${STAGED_ENGINE}/config.json.example" \
    "${ENGINE_DIR}/config.json.example" || return 1
  # Niemals config.json / config.site.json / email_texts.site.json aus Examples seeden.
  if [[ ! -e "${SITE_TARGET}" ]]; then
    echo "WARNUNG: ${SITE_TARGET} fehlt." >&2
    echo "         Bitte aus config.site.json.example anlegen (Standort, Absender, Texte)." >&2
    echo "         Ohne Site-Config sperrt der Runtime-Guard ADS-B." >&2
  fi
  if [[ ! -e "${TEXTS_SITE_TARGET}" && -e "${SITE_TARGET}" ]]; then
    echo "WARNUNG: ${TEXTS_SITE_TARGET} fehlt – texts_file in der Site-Config prüfen." >&2
  fi
  if [[ "${APPS_FILE_EXISTED}" -eq 0 ]]; then
    install_atomic "${APPS_EXAMPLE}" "${APPS_TARGET}" || return 1
  fi
  if [[ "${DASHBOARD_ENABLED}" -eq 1 ]]; then
    install_atomic "${STAGED_DASHBOARD}" "${DASHBOARD_TARGET}" || return 1
    [[ "${OVERFLIGHT_INSTALL_TEST_FAIL_AFTER:-}" != "dashboard" ]] || return 1
  fi
}

if ! activate; then
  echo "FEHLER: Aktivierung fehlgeschlagen; Rollback wird ausgeführt." >&2
  if rollback; then
    echo "Rollback erfolgreich; vorheriger Codezustand wiederhergestellt." >&2
    exit 6
  fi
  echo "KRITISCH: Rollback fehlgeschlagen; manueller Eingriff nötig." >&2
  exit 7
fi

echo "Installation erfolgreich."
echo "Release: ${RELEASE_ID}"
echo "Erhalten: config.site.json, email_texts.site.json, Legacy-config.json, apps.yaml und data/"
echo "Aktualisiert: config.base.json und Example-Vorlagen (kein stilles Site-Seeding)."
if [[ "${DASHBOARD_ENABLED}" -eq 1 ]]; then
  echo "Dashboard installiert: ${DASHBOARD_TARGET}"
else
  echo "Dashboard nicht verändert (keine explizite Quelle/Ziel-Kombination)."
fi
echo "AppDaemon wurde nicht neu gestartet."
echo "Nächste Prüfung: sensor.overflight_monitor_site, sensor.overflight_monitor_active, sensor.overflight_monitor_email_guard"
