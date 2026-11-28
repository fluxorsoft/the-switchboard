#!/usr/bin/env bash
# Chapter 29: day two on the cloud gateway, live. Run from the repository root after Chapter 26 (and 28):
#   bash labs/ch29/run.sh 2>&1 | python scripts/scrub.py | tee labs/ch29/run.out.txt
#
#   A. an upgrade: a new LiteLLM pin as a candidate revision, the smoke test, all the traffic, then a rollback
#   ONLY=B bash labs/ch29/run.sh   runs part B alone (GOOD=<revision> names the good revision; default: the serving one)
#   B. a model retirement: fern-fast pointed at a model Google has retired; the fallback carries the traffic;
#      the signals that show it; the fix
# About 60 small calls and two image builds: under USD 0.05 in all.
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=${PY:-.venv/Scripts/python}; [ -x "$PY" ] || PY=.venv/bin/python
export PYTHONIOENCODING=utf-8
P=${GOOGLE_CLOUD_PROJECT:-$(grep -E '^GOOGLE_CLOUD_PROJECT=' .env | cut -d= -f2-)}
NEW_PIN=${NEW_PIN:-ghcr.io/berriai/litellm:v1.112.0-rc.1}
step() { echo; echo "=== $* ($(date -u +%H:%M:%S) UTC) ==="; }
serving() { gcloud --quiet --project="$P" run services describe switchboard-gateway --region=europe-west2 \
  --format='value(status.traffic[0].revisionName)'; }
quiet() { grep -v -E 'FutureWarning|warnings.warn|^\s*$' | sed 's/\.\.\.\.*/.../g'; }

if [ "${ONLY:-}" != B ]; then
step "Before: the revisions, and what the live gateway reports"
bash deploy/gcp/gw.sh revisions 2>&1 | quiet
GOOD=$(serving)
echo "serving now: $GOOD"
$PY -u labs/ch29/probe.py 3

step "A1. Upgrade: build $NEW_PIN with the same config, deploy it as a candidate (no traffic)"
s=$(date +%s)
LITELLM_IMAGE=$NEW_PIN bash deploy/gcp/gw.sh canary 2>&1 | quiet | grep -E 'built|deployed|revision|ERROR'
echo "build and candidate deploy: $(( $(date +%s) - s )) s"

step "A2. The smoke test on the candidate"
$PY -u deploy/gcp/smoke.py candidate || echo "the candidate FAILED the smoke test: it would not get traffic"

step "A3. All the traffic to the candidate, then the smoke test on the live service"
s=$(date +%s)
bash deploy/gcp/gw.sh promote 2>&1 | quiet | tail -2
echo "traffic moved in $(( $(date +%s) - s )) s"
UPGRADED=$(serving)
$PY -u labs/ch29/probe.py 5
$PY -u deploy/gcp/smoke.py | tail -3

step "A4. Roll back: all the traffic to the old revision $GOOD (no build, no new image)"
s=$(date +%s)
bash deploy/gcp/gw.sh rollback "$GOOD" 2>&1 | quiet | tail -2
echo "rolled back in $(( $(date +%s) - s )) s"
$PY -u labs/ch29/probe.py 5
echo "what the old revision said about the database the new version had migrated:"
gcloud --quiet --project="$P" logging read "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"switchboard-gateway\" AND timestamp>=\"$(date -u -d '-15 min' +%Y-%m-%dT%H:%M:%SZ)\" AND (textPayload:\"migration\" OR jsonPayload.message:\"migration\")" \
  --limit 8 --format='value(resource.labels.revision_name,textPayload,jsonPayload.message)' 2>/dev/null | cut -c1-220 || true

fi
GOOD=${GOOD:-$(serving)}
step "B1. A model retirement: the config check stops it at the pull request"
$PY deploy/gcp/checks/validate_config.py labs/ch29/config-retired.yaml | grep -E 'FAIL|failed' || true

step "B2. The model retires under a running gateway (simulated: a revision whose fern-fast is the retired model)"
IMAGE=$(gcloud --quiet --project="$P" artifacts docker images list "europe-west2-docker.pkg.dev/$P/switchboard/litellm" \
  --include-tags --format='value(tags)' 2>/dev/null | tr ',' '\n' | grep -m1 'config-retired-v1.111.0' || true)
if [ -n "$IMAGE" ]; then
  bash deploy/gcp/gw.sh deploy "europe-west2-docker.pkg.dev/$P/switchboard/litellm:$IMAGE" 2>&1 | quiet | grep -E 'deployed|ERROR'
else
  CONFIG=labs/ch29/config-retired.yaml bash deploy/gcp/gw.sh deploy 2>&1 | quiet | grep -E 'built|deployed|ERROR'
fi
RETIRED=$(serving)
echo "serving now: $RETIRED"

step "B3. Customers still get answers: the fallback carries the traffic"
$PY -u labs/ch29/probe.py 10

step "B4. The signals: the smoke test, the 404s in Cloud Logging, the spend rows by model group"
$PY -u deploy/gcp/smoke.py | grep -E 'FAIL|checks passed' || true
sleep 20
echo "log lines about the 404s at LITELLM_LOG=WARNING in the last 10 minutes (LiteLLM logs no line for a fallback that worked):"
gcloud --quiet --project="$P" logging read "resource.type=\"cloud_run_revision\" AND resource.labels.revision_name=\"$RETIRED\" AND (textPayload:\"404\" OR jsonPayload.message:\"404\" OR jsonPayload.message:\"was not found\")" \
  --freshness=10m --limit 200 --format='value(timestamp)' 2>/dev/null | wc -l
$PY -u - <<'EOF'
import sys, time, collections
sys.path.insert(0, "labs/common")
import requests
from cloud import gateway
time.sleep(60)  # spend rows are written about once a minute
gw = gateway()
rows = requests.get(gw.base + "/spend/logs", headers=gw.auth("admin")[0], timeout=120).json()
rows = sorted(rows, key=lambda r: str(r.get("startTime")), reverse=True)
recent = [r for r in rows if r.get("model_group") in ("fern-fast", "fern-backup")][:10]
print("the last 10 chat rows by model group:", dict(collections.Counter(r.get("model_group") for r in recent)))
EOF

step "B5. The fix: roll back to the last good revision (a minute), then the smoke test"
s=$(date +%s)
bash deploy/gcp/gw.sh rollback "$GOOD" 2>&1 | quiet | tail -2
echo "fixed in $(( $(date +%s) - s )) s"
$PY -u labs/ch29/probe.py 5
$PY -u deploy/gcp/smoke.py | tail -2

step "After: the revisions (the upgraded ${UPGRADED:-} and the retired ${RETIRED:-} stay, with no traffic, until deleted)"
bash deploy/gcp/gw.sh revisions 2>&1 | quiet
