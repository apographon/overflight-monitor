#!/usr/bin/env bash
# Overflight Monitor → Home Assistant AppDaemon deployen
#
# Auf dem HA-Host ausführen (SSH/Terminal-Add-on), z. B.:
#   bash install.sh /config/appdaemon
#
# Oder vom Mac per SCP das appdaemon/-Verzeichnis kopieren und dort ausführen.

set -euo pipefail

DEST="${1:-/config/appdaemon}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

APP_DIR="${DEST}/apps/overflight_monitor"
POC_DIR="${APP_DIR}/poc"
LEGACY_DIR="${DEST}/apps/poingair"
SRC_APP="${SCRIPT_DIR}/apps/overflight_monitor"
SRC_POC="${SRC_APP}/poc"
EXAMPLE_CFG="${SRC_POC}/config.json.example"
if [[ ! -f "${EXAMPLE_CFG}" ]]; then
  EXAMPLE_CFG="${SCRIPT_DIR}/poc/config.json.example"
fi

echo "→ Ziel: ${APP_DIR}"

mkdir -p "${APP_DIR}" "${POC_DIR}" "${APP_DIR}/data" "${LEGACY_DIR}/poc" "${LEGACY_DIR}/data"

cp "${SRC_APP}/overflight_monitor.py" "${APP_DIR}/"
touch "${APP_DIR}/__init__.py"
cp "${SRC_POC}/overflight_monitor.py" "${POC_DIR}/"

if [[ -f "${POC_DIR}/config.json" ]]; then
  echo "→ config.json bleibt erhalten (${POC_DIR}/config.json)"
elif [[ -f "${EXAMPLE_CFG}" ]]; then
  cp "${EXAMPLE_CFG}" "${POC_DIR}/config.json"
  echo "→ config.json aus Example angelegt – bitte Standort + Secrets setzen"
else
  echo "⚠ Keine config.json.example gefunden"
fi

# Legacy PoingAir shim (optional – keeps sensor.poingair_* on existing installs)
cp "${SCRIPT_DIR}/apps/poingair/poingair.py" "${LEGACY_DIR}/"
cp "${SRC_APP}/overflight_monitor.py" "${LEGACY_DIR}/_base.py"
touch "${LEGACY_DIR}/__init__.py"
cp "${POC_DIR}/overflight_monitor.py" "${LEGACY_DIR}/poc/"
if [[ -f "${POC_DIR}/config.json" ]]; then
  cp "${POC_DIR}/config.json" "${LEGACY_DIR}/poc/"
fi

if [[ ! -f "${DEST}/apps.yaml" ]]; then
  cp "${SCRIPT_DIR}/apps.yaml.example" "${DEST}/apps.yaml"
  echo "→ apps.yaml angelegt – bitte OpenSky-Secrets, Standort und notify_service anpassen"
else
  echo "→ apps.yaml existiert bereits – Eintrag prüfen (siehe apps.yaml.example)"
fi

echo ""
echo "Fertig. Nächste Schritte:"
echo "  1. ${POC_DIR}/config.json → Standort + reference_airport + OpenSky-Credentials setzen"
echo "  2. ${DEST}/apps.yaml → notify_service anpassen"
echo "  3. AppDaemon Add-on neu starten"
echo "  4. Sensoren prüfen: sensor.overflight_monitor_active (oder sensor.poingair_* via Legacy-Shim)"
