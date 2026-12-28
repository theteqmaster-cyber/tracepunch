#!/bin/bash
set -e
cd "$(dirname "$0")"

echo "=========================================================="
echo " Starting TracePunch Sentinel v4 (Motion + GPS Telemetry)"
echo "=========================================================="

python3 app.py "$@"
