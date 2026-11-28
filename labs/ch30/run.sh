#!/usr/bin/env bash
# Chapter 30: Ask Fern end to end on the cloud gateway, every control on. After Chapters 26 and 28 (29 optional):
#   bash labs/ch30/run.sh 2>&1 | python scripts/scrub.py | tee labs/ch30/run.out.txt
# 1. the Model Armor template; 2. a revision with fern-armor on for every call; 3. the lab; 4. back to the
# revision before, and the template deleted. About USD 0.01 of tokens; Model Armor stays in its free tier.
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=${PY:-.venv/Scripts/python}; [ -x "$PY" ] || PY=.venv/bin/python
export PYTHONIOENCODING=utf-8
P=$(grep -E '^GOOGLE_CLOUD_PROJECT=' .env | cut -d= -f2-)
quiet() { grep -v -E 'FutureWarning|warnings.warn|^\s*$' | sed 's/\.\.\.\.*/.../g'; }
BEFORE=$(gcloud --quiet --project="$P" run services describe switchboard-gateway --region=europe-west2 \
  --format='value(status.traffic[0].revisionName)')
echo "=== 1. The Model Armor template ==="
$PY labs/ch16/armor.py create
echo "=== 2. A revision with fern-armor on for every call (ARMOR=on) ==="
ARMOR=on bash deploy/gcp/gw.sh deploy 2>&1 | quiet | grep -E 'built|deployed|revision|ERROR'
echo "=== 3. The lab ==="
$PY -u labs/ch30/lab.py
echo "=== 4. Back to $BEFORE, and the template deleted ==="
bash deploy/gcp/gw.sh rollback "$BEFORE" 2>&1 | quiet | tail -1
$PY labs/ch16/armor.py delete
