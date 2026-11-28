#!/usr/bin/env bash
# Tear down everything Part 7 made, then list what is left (it should be nothing):  bash deploy/gcp/teardown.sh
# The Cloud Run service first (Terraform does not own it), the Model Armor template, then terraform destroy:
# Cloud SQL, the secrets, Artifact Registry and its images, the build bucket, the service accounts, the identity
# pool (Google keeps a deleted pool's name for 30 days, so a new apply within 30 days needs another pool id).
set -uo pipefail
cd "$(dirname "$0")/../.."
PY=${PY:-.venv/Scripts/python}; [ -x "$PY" ] || PY=.venv/bin/python
P=$(grep -E '^GOOGLE_CLOUD_PROJECT=' .env | cut -d= -f2-)
G="gcloud --quiet --project=$P"
bash deploy/gcp/gw.sh delete 2>&1 | grep -v -E 'FutureWarning|warnings.warn' | tail -1
$PY labs/ch16/armor.py delete 2>/dev/null | tail -1
bash deploy/gcp/tf.sh destroy 2>&1 | grep -E 'Destroy complete|Error' | sed 's/ \[id=.*\]//'
echo "=== What is left (each list should be empty) ==="
echo "Cloud Run services:";   $G run services list --region=europe-west2 --format='value(metadata.name)' 2>/dev/null
echo "Cloud SQL instances:";  $G sql instances list --format='value(name)' 2>/dev/null | grep switchboard
echo "secrets:";              $G secrets list --format='value(name)' 2>/dev/null | grep switchboard
echo "image repositories:";   $G artifacts repositories list --location=europe-west2 --format='value(name)' 2>/dev/null | grep switchboard
echo "buckets:";              $G storage buckets list --format='value(name)' 2>/dev/null | grep switchboard
echo "service accounts:";     $G iam service-accounts list --format='value(email)' 2>/dev/null | grep switchboard
echo "identity pools (active):"; $G iam workload-identity-pools list --location=global --format='value(name)' 2>/dev/null | grep switchboard
$PY labs/ch16/armor.py list 2>/dev/null | tail -1
