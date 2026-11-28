#!/usr/bin/env bash
# Chapter 26: from laptop to Google Cloud, start to finish. From the repository root, in Git Bash or a terminal:
#   bash labs/ch26/run.sh
# Needs: make env venv check done (Part 2), gcloud signed in, terraform 1.8+ (or TF_DOCKER=1 in .env).
# Each step's output is saved next to this file. Costs about USD 0.11 an hour while it runs (prices.out.txt);
# tear it all down with: bash deploy/gcp/teardown.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=${PY:-.venv/Scripts/python}; [ -x "$PY" ] || PY=.venv/bin/python
export PYTHONIOENCODING=utf-8
P=$(grep -E '^GOOGLE_CLOUD_PROJECT=' .env | cut -d= -f2-)
mkdir -p .run
gcloud projects describe "$P" --format='value(projectNumber)' | sed 's/^/PROJECT_NUMBER=/' > .run/project-number.env
scrub() { $PY scripts/scrub.py; }

bash deploy/gcp/tf.sh init >/dev/null
bash deploy/gcp/tf.sh apply 2>&1 | grep -E 'Creation complete|Apply complete|Error' | sed 's/ \[id=.*\]//' | scrub | tee labs/ch26/terraform-apply.out.txt
bash deploy/gcp/gw.sh deploy 2>&1 | grep -E 'built|deployed|revision|URL|ERROR' | scrub
$PY -u labs/ch26/setup.py 2>&1 | scrub | tee labs/ch26/setup.out.txt
CONFIG=labs/ch29/config-retired.yaml bash deploy/gcp/gw.sh canary 2>&1 | grep -E 'built|deployed|ERROR' | scrub
$PY -u labs/ch26/lab.py 2>&1 | scrub | tee labs/ch26/lab.out.txt
gcloud --quiet run services update-traffic switchboard-gateway --region=europe-west2 --project="$P" --remove-tags=candidate >/dev/null 2>&1
$PY -u labs/ch26/prices.py 2>&1 | scrub | tee labs/ch26/prices.out.txt
echo "Twenty minutes from now, with no calls in between: $PY labs/ch26/lab.py cold"
